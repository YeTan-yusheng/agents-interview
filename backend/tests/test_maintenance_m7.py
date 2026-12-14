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


@pytest.mark.asyncio
async def test_checkpoint_prune_ttl_completed_only_and_skips_active(client, monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from app.services.interview_service import claim_interview_stream, release_interview_stream

    monkeypatch.setattr(settings, "admin_usernames", "opsadmin")

    async def fake_generate_question(**kwargs):
        return "请介绍一下你的项目经验。"

    monkeypatch.setattr("app.services.interview_service.generate_question", fake_generate_question)

    await client.post("/api/users", json={"username": "opsadmin", "password": "password123"})
    admin_token = (
        await client.post("/api/users/login", json={"username": "opsadmin", "password": "password123"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    r_done = await client.post("/api/interview", json={"topic": "已完成旧会话"}, headers=headers)
    r_live = await client.post("/api/interview", json={"topic": "进行中旧会话"}, headers=headers)
    assert r_done.status_code == 201 and r_live.status_code == 201
    done_id = r_done.json()["id"]
    live_id = r_live.json()["id"]

    # 直接在测试库将该两场回拨到 30 天前，并将 done_id 设为 completed
    eng = create_async_engine(settings.test_database_url)
    async with eng.begin() as conn:
        await conn.execute(
            text("UPDATE interviews SET created_at = DATE_SUB(NOW(), INTERVAL 30 DAY)")
        )
        await conn.execute(
            text("UPDATE interviews SET status = 'completed' WHERE id = :iid"),
            {"iid": done_id},
        )
    await eng.dispose()

    # 写入一个孤儿 thread_id 并标记为活跃流，验证清理会跳过它
    graph = get_turn_graph()
    await graph.ainvoke(
        {"mode": "seed", "history": [{"role": "assistant", "content": "活跃占位"}]},
        config={"configurable": {"thread_id": "888888"}},
    )
    claim_interview_stream(888888)
    try:
        res = await client.post(
            "/api/admin/maintenance/prune?ttl_days=7&keep_last=20",
            headers=headers,
        )
    finally:
        release_interview_stream(888888)

    assert res.status_code == 200
    body = res.json()
    assert body["stale_threads"] == 1
    assert body["remaining"]["threads"] == 2

    # 已完成的过期会话 checkpoint 被清除，进行中会话与活跃流仍保留
    done_state = await graph.aget_state({"configurable": {"thread_id": str(done_id)}})
    live_state = await graph.aget_state({"configurable": {"thread_id": str(live_id)}})
    active_state = await graph.aget_state({"configurable": {"thread_id": "888888"}})
    assert not done_state.values
    assert live_state.values["history"][-1]["content"] == "请介绍一下你的项目经验。"
    assert active_state.values["history"][-1]["content"] == "活跃占位"


@pytest.mark.asyncio
async def test_search_auto_fallback_to_tavily(monkeypatch):
    from app.services import search

    monkeypatch.setattr(settings, "search_provider", "bing")
    monkeypatch.setattr(settings, "bing_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key", "tv-test-key")

    called = {}

    async def fake_tavily(query: str, limit: int):
        called["query"] = query
        called["limit"] = limit
        return [{"title": "Tavily命中", "snippet": "ok", "url": "https://example.com"}]

    monkeypatch.setattr(search, "_tavily_search", fake_tavily)

    items = await search.web_search("字节跳动 面试", limit=3)
    assert called == {"query": "字节跳动 面试", "limit": 3}
    assert items[0]["title"] == "Tavily命中"


@pytest.mark.asyncio
async def test_prune_cleans_expired_and_old_used_email_codes(client, monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    monkeypatch.setattr(settings, "admin_usernames", "opsadmin")
    await client.post("/api/users", json={"username": "opsadmin", "password": "password123"})
    admin_token = (
        await client.post("/api/users/login", json={"username": "opsadmin", "password": "password123"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    eng = create_async_engine(settings.test_database_url)
    async with eng.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO email_codes (email, purpose, code_hash, expires_at, used_at, created_at) VALUES "
                "('exp@example.com', 'register', 'h1', DATE_SUB(NOW(), INTERVAL 5 MINUTE), NULL, DATE_SUB(NOW(), INTERVAL 15 MINUTE)), "
                "('used@example.com', 'reset', 'h2', DATE_ADD(NOW(), INTERVAL 5 MINUTE), DATE_SUB(NOW(), INTERVAL 9 MINUTE), DATE_SUB(NOW(), INTERVAL 10 MINUTE)), "
                "('keep@example.com', 'register', 'h3', DATE_ADD(NOW(), INTERVAL 10 MINUTE), NULL, NOW())"
            )
        )

    res = await client.post("/api/admin/maintenance/prune", headers=headers)
    assert res.status_code == 200
    assert res.json()["deleted_email_codes"] == 2

    async with eng.connect() as conn:
        emails = (await conn.execute(text("SELECT email FROM email_codes"))).scalars().all()
    await eng.dispose()
    assert emails == ["keep@example.com"]
