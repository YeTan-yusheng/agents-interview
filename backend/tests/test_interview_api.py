import json
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents import interview_graph
from app.core import llm as llm_mod
from app.core.config import settings
from app.services import interview_service


def _install_fake_llm(monkeypatch, replies: list[str]) -> None:
    model = GenericFakeChatModel(messages=iter([AIMessage(content=r) for r in replies]))
    fast_replies = []
    for _ in range(10):
        fast_replies.append(AIMessage(content='{"summary": "表现良好", "dimensions": []}'))
        fast_replies.append(
            AIMessage(
                content='{"has_practice": false, "has_data": false, "has_tradeoff": false, "action": "next_question", "reason": "下一题", "focus": "无", "angle": ""}'
            )
        )
    fast_model = GenericFakeChatModel(messages=iter(fast_replies))
    monkeypatch.setattr(interview_service, "get_model", lambda: model)
    monkeypatch.setattr(interview_graph, "get_model", lambda: model)
    monkeypatch.setattr(llm_mod, "get_model", lambda: model)
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast_model)


async def _auth_headers(client, username: str, password: str = "password123") -> dict[str, str]:
    reg = await client.post("/api/users", json={"username": username, "password": password})
    assert reg.status_code == 201
    login = await client.post("/api/users/login", json={"username": username, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _parse_sse(raw: str) -> list[dict]:
    events = []
    for block in raw.split("\n\n"):
        line = block.strip()
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


async def test_interview_requires_auth(client):
    assert (await client.post("/api/interview", json={"topic": "Python 后端"})).status_code == 401
    assert (await client.get("/api/interview")).status_code == 401
    assert (await client.get("/api/interview/1")).status_code == 401


async def test_start_list_summary_and_detail(client, monkeypatch):
    _install_fake_llm(monkeypatch, ["第一场首题", "第二场首题"])
    headers = await _auth_headers(client, "alice")

    r1 = await client.post("/api/interview", json={"topic": "Python 后端"}, headers=headers)
    assert r1.status_code == 201
    iv1 = r1.json()
    assert len(iv1["messages"]) == 1
    assert iv1["messages"][0]["content"] == "第一场首题"

    r2 = await client.post("/api/interview", json={"topic": "Go 后端"}, headers=headers)
    assert r2.status_code == 201
    iv2 = r2.json()

    listed = await client.get("/api/interview", headers=headers)
    assert listed.status_code == 200
    items = listed.json()
    assert [it["id"] for it in items] == [iv2["id"], iv1["id"]]
    # 列表返回轻量摘要，不携带全量历史消息
    assert "messages" not in items[0]

    detail = await client.get(f"/api/interview/{iv1['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["messages"][0]["content"] == "第一场首题"


async def test_cross_user_isolation(client, monkeypatch):
    _install_fake_llm(monkeypatch, ["请介绍你的项目"])
    alice = await _auth_headers(client, "alice")
    bob = await _auth_headers(client, "bob")

    created = await client.post("/api/interview", json={"topic": "后端开发"}, headers=alice)
    assert created.status_code == 201
    iid = created.json()["id"]

    assert (await client.get(f"/api/interview/{iid}", headers=bob)).status_code == 404
    assert (
        await client.post(f"/api/interview/{iid}/answer", json={"content": "偷答"}, headers=bob)
    ).status_code == 404
    assert (await client.post(f"/api/interview/{iid}/finish", headers=bob)).status_code == 404


async def test_stream_answer_and_auto_finish(client, monkeypatch):
    monkeypatch.setattr(settings, "max_rounds", 2)
    _install_fake_llm(monkeypatch, ["第一题：讲讲索引", "追问：回表是什么", "总评：基础扎实"])
    headers = await _auth_headers(client, "alice")

    created = await client.post("/api/interview", json={"topic": "MySQL"}, headers=headers)
    iid = created.json()["id"]

    # 第 1 轮：触发追问并流式产出 token + end
    r1 = await client.post(
        f"/api/interview/{iid}/answer",
        json={"content": "B+ 树索引能减少磁盘 IO"},
        headers=headers,
    )
    assert r1.status_code == 200
    ev1 = _parse_sse(r1.text)
    assert any(e["type"] == "token" for e in ev1)
    end1 = [e for e in ev1 if e["type"] == "end"]
    assert len(end1) == 1
    assert end1[0]["interview"]["status"] == "ongoing"
    assert len(end1[0]["interview"]["messages"]) == 3

    # 第 2 轮：达到 max_rounds 自动结束并产出总评
    r2 = await client.post(
        f"/api/interview/{iid}/answer",
        json={"content": "二级索引需要按主键再查聚簇索引"},
        headers=headers,
    )
    assert r2.status_code == 200
    ev2 = _parse_sse(r2.text)
    end2 = [e for e in ev2 if e["type"] == "end"]
    assert len(end2) == 1
    assert end2[0]["interview"]["status"] == "completed"
    assert "共答 2 题" in end2[0]["interview"]["evaluation"]
    assert end2[0]["interview"]["report"] is not None

    # 已结束后再次作答返回 409
    r3 = await client.post(
        f"/api/interview/{iid}/answer",
        json={"content": "还想补充"},
        headers=headers,
    )
    assert r3.status_code == 409


async def test_manual_finish_updates_checkpoint_and_blocks_followup(client, monkeypatch):
    _install_fake_llm(monkeypatch, ["请介绍缓存穿透", "总评：回答简洁"])
    headers = await _auth_headers(client, "alice")

    created = await client.post("/api/interview", json={"topic": "Redis"}, headers=headers)
    iid = created.json()["id"]

    fin = await client.post(f"/api/interview/{iid}/finish", headers=headers)
    assert fin.status_code == 200
    body = fin.json()
    assert body["status"] == "completed"
    assert "尚无有效作答" in body["evaluation"]

    # 验证 checkpoint 事实源也同步标记完成
    snap = await interview_graph.get_turn_graph().aget_state({"configurable": {"thread_id": str(iid)}})
    assert snap.values["finished"] is True
    assert "尚无有效作答" in snap.values["evaluation"]

    # 重复结束或继续作答一律 409
    assert (await client.post(f"/api/interview/{iid}/finish", headers=headers)).status_code == 409
    assert (
        await client.post(f"/api/interview/{iid}/answer", json={"content": "继续"}, headers=headers)
    ).status_code == 409


async def test_concurrent_stream_lock_returns_429(client, monkeypatch):
    _install_fake_llm(monkeypatch, ["请讲讲协程"])
    headers = await _auth_headers(client, "alice")

    created = await client.post("/api/interview", json={"topic": "Python"}, headers=headers)
    iid = created.json()["id"]

    # 模拟该会话已有一条流在跑
    assert interview_service.claim_interview_stream(iid) is True
    try:
        r_ans = await client.post(
            f"/api/interview/{iid}/answer", json={"content": "回答"}, headers=headers
        )
        assert r_ans.status_code == 429

        r_fin = await client.post(f"/api/interview/{iid}/finish", headers=headers)
        assert r_fin.status_code == 429
    finally:
        interview_service.release_interview_stream(iid)
