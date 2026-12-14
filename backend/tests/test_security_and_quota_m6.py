import pytest
from app.core.config import settings


@pytest.mark.asyncio
async def test_login_throttle_lockout_and_clear(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_rate_max_attempts", 3)
    monkeypatch.setattr(settings, "auth_rate_window_sec", 60)

    r = await client.post("/api/users", json={"username": "lockuser", "password": "password123"})
    assert r.status_code == 201

    for _ in range(3):
        bad = await client.post(
            "/api/users/login",
            json={"username": "lockuser", "password": "wrongpass"},
        )
        assert bad.status_code == 401

    blocked = await client.post(
        "/api/users/login",
        json={"username": "lockuser", "password": "password123"},
    )
    assert blocked.status_code == 429


@pytest.mark.asyncio
async def test_change_password_invalidates_old_token_and_updates_profile(client):
    r = await client.post(
        "/api/users",
        json={"username": "secuser", "password": "password123", "nickname": "初始昵称"},
    )
    assert r.status_code == 201

    login_res = await client.post(
        "/api/users/login",
        json={"username": "secuser", "password": "password123"},
    )
    assert login_res.status_code == 200
    old_token = login_res.json()["access_token"]
    old_headers = {"Authorization": f"Bearer {old_token}"}

    patch_res = await client.patch(
        "/api/users/me",
        json={"nickname": "新昵称"},
        headers=old_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["nickname"] == "新昵称"

    chg_res = await client.post(
        "/api/users/password/change",
        json={"old_password": "password123", "new_password": "newpassword456"},
        headers=old_headers,
    )
    assert chg_res.status_code == 200
    new_token = chg_res.json()["access_token"]
    assert new_token != old_token

    # 旧 token 因 token_epoch 递增而立即失效
    stale_me = await client.get("/api/users/me", headers=old_headers)
    assert stale_me.status_code == 401

    # 新 token 可直接访问，无需重新登录
    fresh_me = await client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert fresh_me.status_code == 200
    assert fresh_me.json()["nickname"] == "新昵称"


@pytest.mark.asyncio
async def test_email_verification_and_password_reset_flow(client, monkeypatch):
    monkeypatch.setattr(settings, "require_email_verification", True)
    monkeypatch.setattr(settings, "email_code_resend_seconds", 0)
    monkeypatch.setattr(settings, "mail_host", "")

    # 开启邮箱验证后，未填邮箱禁止注册
    no_email = await client.post(
        "/api/users",
        json={"username": "mailuser", "password": "password123"},
    )
    assert no_email.status_code == 400

    reg = await client.post(
        "/api/users",
        json={
            "username": "mailuser",
            "password": "password123",
            "email": "MailUser@Example.COM",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["verification_required"] is True
    assert data["email_verified"] is False
    code = data["dev_code"]
    assert len(code) == 6

    # 未验证邮箱前登录返回 403
    unverified_login = await client.post(
        "/api/users/login",
        json={"username": "mailuser@example.com", "password": "password123"},
    )
    assert unverified_login.status_code == 403

    # 完成验证
    verify_res = await client.post(
        "/api/users/verify-email",
        json={"email": "mailuser@example.com", "code": code},
    )
    assert verify_res.status_code == 200
    assert verify_res.json()["verified"] is True

    # 同一验证码不可重复核销
    replay = await client.post(
        "/api/users/verify-email",
        json={"email": "mailuser@example.com", "code": code},
    )
    assert replay.status_code == 400

    # 邮箱登录成功
    ok_login = await client.post(
        "/api/users/login",
        json={"username": "mailuser@example.com", "password": "password123"},
    )
    assert ok_login.status_code == 200

    # 忘记密码 & 重置密码
    forgot = await client.post(
        "/api/users/password/forgot",
        json={"email": "mailuser@example.com"},
    )
    assert forgot.status_code == 200
    reset_code = forgot.json()["dev_code"]
    assert len(reset_code) == 6

    reset = await client.post(
        "/api/users/password/reset",
        json={
            "email": "mailuser@example.com",
            "code": reset_code,
            "new_password": "resetpass789",
        },
    )
    assert reset.status_code == 200

    new_login = await client.post(
        "/api/users/login",
        json={"username": "mailuser", "password": "resetpass789"},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_interview_quota_and_admin_whitelist(client, monkeypatch):
    monkeypatch.setattr(settings, "max_interviews_per_user", 1)
    monkeypatch.setattr(settings, "admin_usernames", "bossadmin")

    async def fake_generate_question(**kwargs):
        return "请做一个简短的自我介绍。"

    monkeypatch.setattr("app.services.interview_service.generate_question", fake_generate_question)

    await client.post("/api/users", json={"username": "normaluser", "password": "password123"})
    token = (
        await client.post("/api/users/login", json={"username": "normaluser", "password": "password123"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 非管理员访问 /api/admin/stats 被拒绝
    denied = await client.get("/api/admin/stats", headers=headers)
    assert denied.status_code == 403

    # 第一场面试可创建
    first = await client.post(
        "/api/interview",
        json={"topic": "后端基础"},
        headers=headers,
    )
    assert first.status_code == 201

    # 第二场触发配额上限 403
    second = await client.post(
        "/api/interview",
        json={"topic": "系统设计"},
        headers=headers,
    )
    assert second.status_code == 403

    # 白名单管理员可访问 /api/admin/stats
    await client.post("/api/users", json={"username": "bossadmin", "password": "password123"})
    admin_token = (
        await client.post("/api/users/login", json={"username": "bossadmin", "password": "password123"})
    ).json()["access_token"]
    stats = await client.get(
        "/api/admin/stats",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert stats.status_code == 200
    assert stats.json()["users"] == 2
    assert stats.json()["interviews"] == 1


@pytest.mark.asyncio
async def test_login_throttle_does_not_lock_other_ip(client, monkeypatch):
    from app.api import users as users_api

    monkeypatch.setattr(settings, "auth_rate_max_attempts", 3)
    monkeypatch.setattr(settings, "auth_rate_window_sec", 60)

    await client.post("/api/users", json={"username": "victim", "password": "password123"})

    current_ip = "10.0.0.1"
    monkeypatch.setattr(users_api, "get_client_ip", lambda _req: current_ip)

    # 攻击者 IP 连续输错 3 次密码
    for _ in range(3):
        bad = await client.post("/api/users/login", json={"username": "victim", "password": "wrong"})
        assert bad.status_code == 401

    # 攻击者 IP 即使输对也被 429 拦截
    blocked = await client.post("/api/users/login", json={"username": "victim", "password": "password123"})
    assert blocked.status_code == 429

    # 真实号主从另一个 IP 登录不受影响
    current_ip = "10.0.0.2"
    ok = await client.post("/api/users/login", json={"username": "victim", "password": "password123"})
    assert ok.status_code == 200
