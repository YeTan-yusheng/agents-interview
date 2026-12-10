import pytest
from app.agents.interview_graph import get_turn_graph
from app.core.config import settings


@pytest.mark.asyncio
async def test_admin_prune_permissions_and_validation(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_usernames", "opsadmin")

    await client.post("/api/users", json={"username": "regular", "password": "password123"})
    user_token = (
        await client.post("/api/users/login", json={"username": "regular", "password": "password123"})
    ).json()["access_token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    denied = await client.post("/api/admin/maintenance/prune", headers=user_headers)
    assert denied.status_code == 403

    await client.post("/api/users", json={"username": "opsadmin", "password": "password123"})
    admin_token = (
        await client.post("/api/users/login", json={"username": "opsadmin", "password": "password123"})
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    bad_ttl = await client.post("/api/admin/maintenance/prune?ttl_days=-1", headers=admin_headers)
    assert bad_ttl.status_code == 400

    bad_keep = await client.post("/api/admin/maintenance/prune?keep_last=-5", headers=admin_headers)
    assert bad_keep.status_code == 400


@pytest.mark.asyncio
async def test_checkpoint_prune_orphan_and_trim_steps(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_usernames", "opsadmin")

    async def fake_generate_question(**kwargs):
        return "请介绍一下你最有成就感的一个项目。"

    monkeypatch.setattr("app.services.interview_service.generate_question", fake_generate_question)

    await client.post("/api/users", json={"username": "opsadmin", "password": "password123"})
    admin_token = (
        await client.post("/api/users/login", json={"username": "opsadmin", "password": "password123"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. 创建一个真实存在的面试会话（写入初始 checkpoint）
    created = await client.post(
        "/api/interview",
        json={"topic": "后端架构"},
        headers=headers,
    )
    assert created.status_code == 201
    interview_id = created.json()["id"]

    # 2. 追加多步 checkpoint，并向不存在于 MySQL 的孤儿 thread_id 写入状态
    graph = get_turn_graph()
    cfg = {"configurable": {"thread_id": str(interview_id)}}
    for i in range(4):
        await graph.ainvoke(
            {"mode": "seed", "history": [{"role": "assistant", "content": f"问题 {i}"}]},
            config=cfg,
        )

    await graph.ainvoke(
        {"mode": "seed", "history": [{"role": "assistant", "content": "孤儿会话"}]},
        config={"configurable": {"thread_id": "999999"}},
    )

    # 3. 执行裁剪清理：每会话保留最近 2 步
    prune_res = await client.post(
        "/api/admin/maintenance/prune?keep_last=2&ttl_days=7",
        headers=headers,
    )
    assert prune_res.status_code == 200
    body = prune_res.json()
    assert body["enabled"] is True
    assert body["stale_threads"] >= 1
    assert body["trimmed_threads"] >= 1
    assert body["deleted_steps"] >= 2
    assert body["remaining"]["threads"] == 1
    assert body["remaining"]["steps"] <= 2

    # 4. 真实会话仍可无损读取最新 state
    state = await graph.aget_state(cfg)
    assert state.values["history"][-1]["content"] == "问题 3"

    # 5. /api/admin/stats 包含 checkpoint、policy 与 last_prune
    stats = await client.get("/api/admin/stats", headers=headers)
    assert stats.status_code == 200
    sdata = stats.json()
    assert sdata["interviews"] == 1
    assert sdata["checkpoint"]["threads"] == 1
    assert "policy" in sdata
    assert sdata["last_prune"]["deleted_steps"] == body["deleted_steps"]
