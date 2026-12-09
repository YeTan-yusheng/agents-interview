import json
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents import interview_graph
from app.core import llm as llm_mod
from app.core.config import settings
from app.core.middleware import BodySizeLimitMiddleware
from app.services import interview_service, material_extract, search


def _minimal_pdf(text: str = "Hello Resume") -> bytes:
    """构造带单个文字层的极简合法 PDF 字节流。"""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin1") + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin1"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin1"))
    buf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin1")
    )
    return bytes(buf)


def _parse_sse(raw: str) -> list[dict]:
    events = []
    for block in raw.split("\n\n"):
        line = block.strip()
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


async def test_body_size_limit_middleware_rejects_oversize():
    mini = FastAPI()

    @mini.post("/echo")
    async def echo():
        return {"ok": True}

    mini.add_middleware(BodySizeLimitMiddleware, max_bytes=32)

    async with AsyncClient(transport=ASGITransport(app=mini), base_url="http://test") as ac:
        ok = await ac.post("/echo", content=b"small")
        assert ok.status_code == 200

        big = await ac.post("/echo", content=b"x" * 100)
        assert big.status_code == 413
        assert "请求体过大" in big.json()["detail"]


async def test_material_extract_formats_and_errors(monkeypatch):
    # UTF-8 & GBK 文本
    assert await material_extract.extract_text("r.txt", "text/plain", "后端开发简历".encode("utf-8")) == "后端开发简历"
    assert await material_extract.extract_text("r.md", "text/markdown", "中文GBK内容".encode("gbk")) == "中文GBK内容"

    # 合法 PDF 与损坏 PDF
    pdf_bytes = _minimal_pdf("Backend Engineer")
    extracted = await material_extract.extract_text("cv.pdf", "application/pdf", pdf_bytes)
    assert "Backend Engineer" in extracted

    with pytest.raises(ValueError, match="PDF 文件损坏或无法解析"):
        await material_extract.extract_text("bad.pdf", "application/pdf", b"%PDF-1.4\nbroken")

    # 图片走 vision model OCR
    vision_fake = GenericFakeChatModel(messages=iter([AIMessage(content="图片简历OCR文本")]))
    monkeypatch.setattr(llm_mod, "get_vision_model", lambda: vision_fake)
    ocr = await material_extract.extract_text("cv.png", "image/png", b"\x89PNG\r\n")
    assert ocr == "图片简历OCR文本"


async def test_material_extract_api_auth_and_validation(client):
    # 未登录 401
    unauth = await client.post(
        "/api/material/extract",
        files={"file": ("cv.txt", b"hello", "text/plain")},
    )
    assert unauth.status_code == 401

    await client.post("/api/users", json={"username": "alice", "password": "password123"})
    login = await client.post("/api/users/login", json={"username": "alice", "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ok = await client.post(
        "/api/material/extract",
        files={"file": ("cv.txt", "熟悉 Python 与 FastAPI".encode("utf-8"), "text/plain")},
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["text"] == "熟悉 Python 与 FastAPI"
    assert ok.json()["chars"] == len("熟悉 Python 与 FastAPI")

    bad_pdf = await client.post(
        "/api/material/extract",
        files={"file": ("bad.pdf", b"%PDF-1.4\ncorrupt", "application/pdf")},
        headers=headers,
    )
    assert bad_pdf.status_code == 400


async def test_search_fallback_on_provider_error(monkeypatch):
    search.clear_search_cache()
    monkeypatch.setattr(settings, "search_provider", "bing")
    monkeypatch.setattr(settings, "bing_api_key", "fake-key")

    async def boom(*args, **kwargs):
        raise RuntimeError("network timeout")

    monkeypatch.setattr(search.httpx.AsyncClient, "get", boom)
    res = await search.cached_search("字节跳动 技术栈")
    assert len(res) == 1
    assert "占位结果" in res[0]["snippet"]


async def test_stream_start_prep_pipeline_and_continue_answer(client, monkeypatch):
    search.clear_search_cache()
    monkeypatch.setattr(settings, "bing_api_key", "")
    monkeypatch.setattr(settings, "max_rounds", 2)

    qbank_hr = json.dumps(
        [
            {
                "round": "hr",
                "question": "请结合简历说说你为什么想加入我们？",
                "intent": "考察动机",
                "suggested_followups": ["能具体说说看重团队什么吗？"],
            }
        ],
        ensure_ascii=False,
    )
    qbank_tech = json.dumps(
        [
            {
                "round": "tech",
                "question": "你在高并发项目里如何解决缓存击穿？",
                "intent": "考察技术深度",
                "suggested_followups": ["互斥锁会带来什么问题？"],
            }
        ],
        ensure_ascii=False,
    )
    resume_json = json.dumps({"highlights": ["主导过日均百万级接口重构"]}, ensure_ascii=False)
    jd_json = json.dumps({"title": "Python 后端工程师", "interview_focus": {"hr": ["动机"], "tech": ["高并发"]}}, ensure_ascii=False)
    intel_json = json.dumps({"company_overview": "一家快速成长的科技公司"}, ensure_ascii=False)

    class PrepAwareFakeModel(GenericFakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            txt = "\n".join(str(m.content) for m in messages)
            if "简历解析专家" in txt:
                reply = resume_json
            elif "岗位画像专家" in txt:
                reply = jd_json
            elif "商业情报分析师" in txt:
                reply = intel_json
            elif "「HR 面」" in txt:
                reply = qbank_hr
            elif "「技术面」" in txt:
                reply = qbank_tech
            elif "评估官" in txt and "150 字以内" in txt:
                reply = "总评：表达清晰，具备实战经验。"
            else:
                reply = "你好，欢迎参加本次面试。请先结合简历说说你为什么想加入我们？"
            from langchain_core.outputs import ChatGeneration, ChatResult
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            from langchain_core.messages import AIMessageChunk
            from langchain_core.outputs import ChatGenerationChunk
            res = self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            content = res.generations[0].message.content
            yield ChatGenerationChunk(message=AIMessageChunk(content=content))

    main_model = PrepAwareFakeModel(messages=iter([AIMessage(content="unused")]))
    fast_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content='{"summary": "回答具体", "dimensions": []}'),
                AIMessage(
                    content='{"has_practice": true, "has_data": true, "has_tradeoff": true, "action": "next_round", "reason": "切轮", "focus": "无", "angle": ""}'
                ),
            ]
        )
    )
    monkeypatch.setattr(interview_service, "get_model", lambda: main_model)
    monkeypatch.setattr(interview_graph, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast_model)

    await client.post("/api/users", json={"username": "alice", "password": "password123"})
    login = await client.post("/api/users/login", json={"username": "alice", "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = await client.post(
        "/api/interview/start",
        json={
            "scene": "job",
            "company": "字节跳动",
            "position": "Python 后端工程师",
            "jd_text": "熟悉 FastAPI 和 MySQL",
            "resume_text": "负责高并发后端服务",
            "difficulty": "standard",
            "rounds": ["hr", "tech"],
        },
        headers=headers,
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    types = [e["type"] for e in events]
    assert types[0] == "session"
    assert "progress" in types
    assert "token" in types
    assert types[-1] == "end"

    stages_done = {e["stage"] for e in events if e["type"] == "progress" and e["state"] == "done"}
    assert {"prep:resume_digger", "prep:jd_profiler", "prep:intel_researcher", "prep:qbank:hr", "prep:qbank:tech"} <= stages_done

    iv = events[-1]["interview"]
    iid = iv["id"]
    assert iv["current_round"] == "hr"
    assert len(iv["messages"]) == 1

    # 随后可继续提交回答并推进到 tech 轮
    ans = await client.post(
        f"/api/interview/{iid}/answer",
        json={"content": "我看重团队的技术沉淀和业务场景"},
        headers=headers,
    )
    assert ans.status_code == 200
    ans_events = _parse_sse(ans.text)
    assert ans_events[-1]["type"] == "end"
    assert ans_events[-1]["interview"]["current_round"] == "tech"
