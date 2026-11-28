"""The app must start and show the main screen with no secret keys (official Round 2 rule)."""
import io
import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.engine import MAX_SESSIONS
from app.providers import sarvam

SAFETY = ["haan", "haan", "haan", "haan"]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    return TestClient(main.app)


def diagnose(client):
    sid = client.post("/api/session").json()["session_id"]
    for line in ["48 volt scooter charge nahi ho raha", *SAFETY, "56.2 volt", "haan", "0.2 ohm", "haan", "OL", "haan"]:
        r = client.post("/api/turn", json={"session_id": sid, "text": line}).json()
    assert r["diagnosis"] == "port_thermistor_harness"
    return sid


def test_starts_keyless_with_no_keys(client):
    r = client.get("/")
    assert r.status_code == 200 and "Mecmax" in r.text
    assert client.get("/static/app.js").status_code == 200
    h = client.get("/api/health").json()
    assert h["speech_mode"] == "KEYLESS" and h["sarvam_key_set"] is False and h["asr"] == "browser"


def test_blank_key_still_counts_as_keyless(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "  ")  # docker-compose passes an empty value through
    assert client.get("/api/health").json()["speech_mode"] == "KEYLESS"


def test_full_flow_and_log_download(client):
    sid = diagnose(client)
    r = client.get(f"/api/session/{sid}/log?download=1")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.json()["diagnosis"] == "port_thermistor_harness"


def test_note_audio_says_key_not_set_in_keyless_mode(client):
    sid = diagnose(client)
    r = client.post(f"/api/session/{sid}/note-audio")
    assert r.status_code == 503 and r.json()["detail"] == "Sarvam key not set"


def test_unknown_session_is_404(client):
    assert client.post("/api/turn", json={"session_id": "nope", "text": "haan"}).status_code == 404
    assert client.get("/api/session/nope/log").status_code == 404


def test_note_audio_before_diagnosis_is_409(client):
    sid = client.post("/api/session").json()["session_id"]
    assert client.post(f"/api/session/{sid}/note-audio").status_code == 409


def test_duplicate_turn_does_not_confirm_twice(client):
    r = client.post("/api/session").json()
    sid, seq = r["session_id"], r["seq"]
    r = client.post("/api/turn", json={"session_id": sid, "text": "48 volt scooter charge nahi", "seq": seq}).json()
    seq = r["seq"]
    first = client.post("/api/turn", json={"session_id": sid, "text": "haan", "seq": seq}).json()
    dup = client.post("/api/turn", json={"session_id": sid, "text": "haan", "seq": seq}).json()  # double tap
    assert dup["stale"] and dup["seq"] == first["seq"]
    log = client.get(f"/api/session/{sid}/log").json()["log"]
    assert [x["kind"] for x in log].count("safety_confirmed") == 1


def test_overlong_utterance_rejected(client):
    sid = client.post("/api/session").json()["session_id"]
    assert client.post("/api/turn", json={"session_id": sid, "text": "a" * 501}).status_code == 422


def test_default_session_cap_evicts_through_api(client, monkeypatch):
    assert MAX_SESSIONS == 200
    monkeypatch.setattr(main.engine, "max_sessions", 3)
    first = client.post("/api/session").json()["session_id"]
    for _ in range(3):
        client.post("/api/session")
    assert client.post("/api/turn", json={"session_id": first, "text": "haan"}).status_code == 404


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_sarvam_tts_request_shape_and_decode(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    seen = {}

    def opener(req, timeout):
        seen["url"], seen["headers"], seen["body"] = req.full_url, dict(req.headers), json.loads(req.data)
        return _FakeResponse(json.dumps({"request_id": "x", "audios": ["UklGRg=="]}).encode())

    assert sarvam.synthesize("Namaste", opener=opener) == b"RIFF"
    assert seen["url"] == "https://api.sarvam.ai/text-to-speech"
    assert seen["headers"]["Api-subscription-key"] == "test-key"
    assert seen["body"]["language_code"] == "hi-IN" and seen["body"]["text"] == "Namaste"


def test_sarvam_failure_falls_back(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")

    def opener(req, timeout):
        raise TimeoutError()

    with pytest.raises(sarvam.ProviderUnavailable):
        sarvam.synthesize("Namaste", opener=opener)
    monkeypatch.delenv("SARVAM_API_KEY")
    with pytest.raises(sarvam.ProviderUnavailable, match="key not set"):
        sarvam.synthesize("Namaste")


def test_note_audio_with_key_uses_sarvam_and_falls_back(client, monkeypatch):
    sid = diagnose(client)
    monkeypatch.setattr(main, "_note_audio", {})
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(sarvam, "synthesize", lambda text: b"RIFF-fake-wav")
    r = client.post(f"/api/session/{sid}/note-audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == b"RIFF-fake-wav"

    def down(text):
        raise sarvam.ProviderUnavailable("HTTP 500")

    monkeypatch.setattr(sarvam, "synthesize", down)
    r = client.post(f"/api/session/{sid}/note-audio")
    assert r.status_code == 200  # cached: one paid call per diagnosis
    main._note_audio.clear()
    r = client.post(f"/api/session/{sid}/note-audio")
    assert r.status_code == 503 and "unavailable" in r.json()["detail"]


@pytest.mark.parametrize("payload", [b"{}", b'{"audios": []}', b"not json", b"[]"])
def test_sarvam_bad_payload_falls_back(monkeypatch, payload):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    with pytest.raises(sarvam.ProviderUnavailable):
        sarvam.synthesize("x", opener=lambda req, timeout: _FakeResponse(payload))
