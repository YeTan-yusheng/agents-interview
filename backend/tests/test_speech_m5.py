import base64
import struct

import httpx

from app.core import throttle
from app.core.config import settings
from app.services import speech


async def _auth_headers(client, username: str) -> dict[str, str]:
    await client.post("/api/users", json={"username": username, "password": "password123"})
    login = await client.post("/api/users/login", json={"username": username, "password": "password123"})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_normalize_wav_fixes_placeholder_lengths():
    # 构造一个 RIFF + data 占位 0x7fffffff 的假 WAV
    pcm = b"\x00\x01" * 20
    header = bytearray(44)
    header[0:4] = b"RIFF"
    struct.pack_into("<I", header, 4, 0x7FFFFFFF)
    header[8:12] = b"WAVE"
    header[12:16] = b"fmt "
    struct.pack_into("<I", header, 16, 16)
    header[36:40] = b"data"
    struct.pack_into("<I", header, 40, 0x7FFFFFFF)
    raw = bytes(header) + pcm

    fixed = speech._normalize_wav(raw)
    assert struct.unpack_from("<I", fixed, 4)[0] == len(raw) - 8
    assert struct.unpack_from("<I", fixed, 40)[0] == len(pcm)


def test_resolve_voice_and_language_by_scene():
    v1, l1 = speech.resolve_voice_and_language("kaoyan", "english")
    assert v1 == "Ethan"
    assert l1 == "English"

    v2, l2 = speech.resolve_voice_and_language("job", "hr")
    assert v2 == "Cherry"
    assert l2 == "Chinese"

    v3, _ = speech.resolve_voice_and_language("job", "hr", voice="CustomVoice")
    assert v3 == "CustomVoice"


async def test_speech_disabled_degrades_gracefully(client, monkeypatch):
    monkeypatch.setattr(settings, "speech_api_key", "")
    st = await client.get("/api/speech/status")
    assert st.status_code == 200
    assert st.json() == {"enabled": False}

    # 未登录 401
    assert (await client.post("/api/speech/synthesize", json={"text": "你好"})).status_code == 401
    assert (
        await client.post("/api/speech/transcribe", files={"file": ("a.wav", b"123", "audio/wav")})
    ).status_code == 401

    headers = await _auth_headers(client, "alice")
    r_tts = await client.post("/api/speech/synthesize", json={"text": "你好"}, headers=headers)
    assert r_tts.status_code == 501
    r_asr = await client.post(
        "/api/speech/transcribe",
        files={"file": ("a.wav", b"123", "audio/wav")},
        headers=headers,
    )
    assert r_asr.status_code == 501


async def test_speech_transcribe_synthesize_timeout_and_throttle(client, monkeypatch):
    monkeypatch.setattr(settings, "speech_api_key", "sk-test-speech")
    headers = await _auth_headers(client, "alice")

    # 1. Mock 上游正常 ASR + TTS（内嵌 data 与 URL 下载两种模式）
    class FakeResp:
        def __init__(self, status_code=200, json_data=None, content=b"", text=""):
            self.status_code = status_code
            self._json = json_data or {}
            self.content = content
            self.text = text

        def json(self):
            return self._json

    wav_sample = b"RIFF" + b"\x00" * 40 + b"abcd"

    class FakeClient:
        is_closed = False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/chat/completions"):
                # 验证 video/webm 已归一为 audio/webm
                data_uri = json["messages"][1]["content"][0]["input_audio"]["data"]
                assert data_uri.startswith("data:audio/webm;base64,")
                return FakeResp(200, {"choices": [{"message": {"content": "熟悉分布式锁"}}]})
            # TTS 内嵌音频
            if json["input"]["text"] == "inline":
                return FakeResp(
                    200,
                    {"output": {"audio": {"data": base64.b64encode(wav_sample).decode("ascii")}}},
                )
            # TTS URL 下载且校验英文轮次语种
            assert json["input"]["language_type"] == "English"
            return FakeResp(200, {"output": {"audio": {"url": "https://cdn.test/a.wav"}}})

        async def get(self, url):
            return FakeResp(200, content=wav_sample)

    monkeypatch.setattr(speech, "_get_http_client", lambda: FakeClient())

    asr = await client.post(
        "/api/speech/transcribe",
        files={"file": ("a.webm", b"webmdata", "video/webm")},
        headers=headers,
    )
    assert asr.status_code == 200
    assert asr.json()["text"] == "熟悉分布式锁"

    tts1 = await client.post(
        "/api/speech/synthesize",
        json={"text": "inline", "scene": "job", "round": "hr"},
        headers=headers,
    )
    assert tts1.status_code == 200
    assert tts1.content.startswith(b"RIFF")

    tts2 = await client.post(
        "/api/speech/synthesize",
        json={"text": "Introduce yourself", "scene": "kaoyan", "round": "english"},
        headers=headers,
    )
    assert tts2.status_code == 200
    assert tts2.content.startswith(b"RIFF")

    # 2. 上游超时统一转 502
    class TimeoutClient:
        is_closed = False

        async def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(speech, "_get_http_client", lambda: TimeoutClient())
    timeout_resp = await client.post(
        "/api/speech/synthesize",
        json={"text": "hello", "scene": "job", "round": "hr"},
        headers=headers,
    )
    assert timeout_resp.status_code == 502

    # 3. 限流测试
    throttle.reset_all()
    for _ in range(3):
        throttle.hit("test:key", limit=3, window_sec=60)
    try:
        throttle.hit("test:key", limit=3, window_sec=60)
        assert False, "expected 429"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 429
