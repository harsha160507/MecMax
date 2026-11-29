"""1G piece 2: /api/health, POST /api/tts with the real Sarvam provider (HTTP faked), keyless rule."""
import base64
import io
import json
import socket
import threading
import time
import urllib.error
import urllib.request
import wave

import pytest
from fastapi.testclient import TestClient

from app import providers
from app.main import app
from app.providers import sarvam

FAKE_KEY = "sk_test_FAKE_1g_9f3a"
FALLBACK_KEYS = {"fallback", "provider", "reason"}
SAFETY = ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya"]
FLOW = ["Yaar, ye 48 volt ka EV scooter charge nahi le raha", *SAFETY, "haan", "562 volt", "56.2 volt", "haan",
        "0.2 ohm", "haan", "aftermarket controller ka torque kitna hai?", "OL aa raha hai, open hai", "haan",
        "customer ke liye note bana do"]


def _no_network(*a, **k):
    pytest.fail("un-patched urlopen called: a 1G test tried to reach the network")


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _no_network)
    yield


@pytest.fixture
def client():
    return TestClient(app)


def make_wav(n_frames=160) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x01" * n_frames)
    return buf.getvalue()


WAV = make_wav()


class FakeResp:
    def __init__(self, body: bytes, status: int = 200):
        self._body, self.status = body, status

    def read(self, *a):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeUrlopen:
    def __init__(self, respond):
        self.respond, self.calls = respond, []

    def __call__(self, req, data=None, timeout=None, *a, **k):
        self.calls.append({"url": req.full_url, "body": json.loads(req.data.decode("utf-8")),
                           "headers": {n.lower(): v for n, v in req.header_items()}, "timeout": timeout})
        r = self.respond
        if isinstance(r, BaseException):
            raise r
        return r(req) if callable(r) else r


def ok_audio(audio=WAV):
    return FakeResp(json.dumps({"request_id": "r", "audios": [base64.b64encode(audio).decode()]}).encode())


def http_error(code):
    body = json.dumps({"error": {"message": f"x {FAKE_KEY}", "code": "rate_limit_exceeded_error"}}).encode()
    return urllib.error.HTTPError("https://api.sarvam.ai/text-to-speech", code, "msg", {}, io.BytesIO(body))


def install(monkeypatch, respond):
    fake = FakeUrlopen(respond)
    monkeypatch.setattr(sarvam.urllib.request, "urlopen", fake)
    return fake


def recorder(monkeypatch):
    """A urlopen that records and fails: for endpoints that must never call Sarvam."""
    calls = []

    def rec(*a, **k):
        calls.append(a)
        raise AssertionError("this endpoint must not call Sarvam")
    monkeypatch.setattr(sarvam.urllib.request, "urlopen", rec)
    return calls


def assert_json_fallback(r, reason=None):
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert set(body) == FALLBACK_KEYS
    assert body["fallback"] == "browser" and body["provider"] == "KEYLESS"
    assert isinstance(body["reason"], str) and body["reason"]
    if reason is not None:
        assert body["reason"] == reason
    assert FAKE_KEY not in r.text and FAKE_KEY[-8:] not in r.text
    assert "rate_limit_exceeded_error" not in r.text
    return body


# ---------- health ----------

@pytest.mark.parametrize("val", [None, "", "   "])
def test_health_keyless(monkeypatch, client, val):
    if val is not None:
        monkeypatch.setenv("SARVAM_API_KEY", val)
    calls = recorder(monkeypatch)
    body = client.get("/api/health").json()
    assert body["tts"] == "browser"
    assert body["speech_mode"] == "KEYLESS"
    assert body["mode_label"] == "KEYLESS mode, Sarvam key not set"
    assert calls == []


def test_health_with_key(monkeypatch, client):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    calls = recorder(monkeypatch)
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["tts"] == "sarvam"
    assert body["speech_mode"] == "SARVAM"
    assert body["mode_label"] == "Sarvam voice on (bulbul:v4-flash), browser fallback"
    assert FAKE_KEY not in r.text
    assert calls == []  # health never probes Sarvam


def test_mode_label_functions(monkeypatch):
    assert providers.mode_label() == "KEYLESS mode, Sarvam key not set"
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    assert providers.mode_label() == "Sarvam voice on (bulbul:v4-flash), browser fallback"
    assert sarvam.TTS_MODEL in providers.mode_label()
    assert providers.speech_mode() == "SARVAM"


# ---------- POST /api/tts ----------

def test_tts_no_key_falls_back_without_call(monkeypatch, client):
    calls = recorder(monkeypatch)
    assert_json_fallback(client.post("/api/tts", json={"text": "नमस्ते"}), "Sarvam key not set")
    assert calls == []


def test_tts_success_returns_wav(monkeypatch, client):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    fake = install(monkeypatch, ok_audio())
    r = client.post("/api/tts", json={"text": "आपने 56.2 वोल्ट बोला। सही है?"})
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0].strip() == "audio/wav"
    assert r.content == WAV
    assert len(fake.calls) == 1
    assert fake.calls[0]["body"]["text"] == "आपने 56.2 वोल्ट बोला। सही है?"
    assert fake.calls[0]["headers"]["api-subscription-key"] == FAKE_KEY
    assert FAKE_KEY.encode() not in r.content
    assert all(FAKE_KEY not in str(v) for v in r.headers.values())


def test_tts_route_still_cuts_long_text(monkeypatch, client):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    fake = install(monkeypatch, ok_audio())
    r = client.post("/api/tts", json={"text": "क" * 900})
    assert r.status_code == 200 and r.content == WAV
    assert len(fake.calls[0]["body"]["text"]) == 500


@pytest.mark.parametrize("respond, reason", [
    (http_error(402), "Sarvam HTTP 402"),
    (http_error(429), "Sarvam HTTP 429"),
    (http_error(403), "Sarvam HTTP 403"),
    (http_error(500), "Sarvam HTTP 500"),
    (TimeoutError("timed out"), "Sarvam timeout"),
    (urllib.error.URLError(socket.timeout("timed out")), "Sarvam timeout"),
    (urllib.error.URLError(f"dns {FAKE_KEY}"), "Sarvam network error"),
    (ConnectionRefusedError("no"), "Sarvam network error"),
    (FakeResp(b"not json"), "Sarvam bad response"),
    (FakeResp(b'{"audios": []}'), "Sarvam bad response"),
    (FakeResp(b'{"audios": ["abc"]}'), "Sarvam bad response"),
    (ok_audio(b"ID3\x04fake-mp3"), "Sarvam bad audio"),
], ids=["402", "429", "403", "500", "timeout", "urlerror_timeout", "dns", "refused", "not_json", "empty_audios",
        "bad_b64", "not_wav"])
def test_tts_provider_failure_is_200_json_fallback(monkeypatch, client, respond, reason):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    fake = install(monkeypatch, respond)
    assert_json_fallback(client.post("/api/tts", json={"text": "नमस्ते"}), reason)
    assert len(fake.calls) == 1


def test_tts_blank_text_with_key_no_call(monkeypatch, client):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    calls = recorder(monkeypatch)
    assert_json_fallback(client.post("/api/tts", json={"text": "   "}), "no text")
    assert calls == []


def test_tts_hung_provider_is_json_fallback(monkeypatch, client):
    monkeypatch.setenv("SARVAM_API_KEY", FAKE_KEY)
    release = threading.Event()

    def hang(req):
        release.wait(10)
        return ok_audio()
    install(monkeypatch, hang)
    monkeypatch.setattr(providers.tts_or_fallback, "__defaults__", ("hi-IN", 0.2))
    try:
        t0 = time.monotonic()
        r = client.post("/api/tts", json={"text": "नमस्ते"})
        assert time.monotonic() - t0 < 2.0
        body = assert_json_fallback(r)
        assert "timeout" in body["reason"]
    finally:
        release.set()
        providers._executor.submit(lambda: None).result(timeout=5)


# ---------- keyless rule and core endpoints ----------

def test_index_ok_without_key(monkeypatch, client):
    calls = recorder(monkeypatch)
    r = client.get("/")
    assert r.status_code == 200 and "Mecmax" in r.text
    assert calls == []


@pytest.mark.parametrize("key", [None, FAKE_KEY])
def test_core_endpoints_never_call_sarvam(monkeypatch, client, key):
    if key:
        monkeypatch.setenv("SARVAM_API_KEY", key)
    calls = recorder(monkeypatch)
    s = client.post("/api/session")
    assert s.status_code == 200
    sid = s.json()["session_id"]
    last = None
    for line in FLOW:
        last = client.post("/api/turn", json={"session_id": sid, "text": line})
        assert last.status_code == 200, line
        assert FAKE_KEY not in last.text
    assert last.json().get("customer_note")
    log = client.get(f"/api/session/{sid}/log")
    assert log.status_code == 200 and FAKE_KEY not in log.text
    assert client.get("/").status_code == 200
    assert calls == []
