"""C7: Sarvam provider stub and the browser-speech fallback (minimal; the Tester adds more)."""
import time

import pytest

from app import providers
from app.providers import sarvam


@pytest.mark.parametrize("val", [None, "", "   "])
def test_no_key_falls_back_without_calling_provider(monkeypatch, val):
    if val is None:
        monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    else:
        monkeypatch.setenv("SARVAM_API_KEY", val)
    called = []
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: called.append(1) or b"x")
    r = providers.tts_or_fallback("namaste")
    assert r == {"audio": None, "provider": "KEYLESS", "fallback": "browser", "reason": "Sarvam key not set"}
    assert not called
    with pytest.raises(sarvam.ProviderUnavailable, match="key not set"):
        sarvam.transcribe(b"")


def test_key_set_stub_says_not_built(monkeypatch):
    # 1G: TTS is built now, so a key-set provider failure (network faked, never real) falls back; ASR stays a stub.
    import urllib.error

    def down(*a, **k):
        raise urllib.error.URLError("unreachable")
    monkeypatch.setattr(sarvam.urllib.request, "urlopen", down)
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    r = providers.tts_or_fallback("namaste")
    assert r["audio"] is None and r["fallback"] == "browser"
    assert r["reason"] == "Sarvam network error"
    with pytest.raises(sarvam.ProviderUnavailable, match="ASR not built yet"):
        sarvam.transcribe(b"")


def test_any_error_and_timeout_fall_back(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")

    def boom(*a, **k):
        raise ValueError("bad")
    monkeypatch.setattr(sarvam, "synthesize", boom)
    assert providers.tts_or_fallback("x")["fallback"] == "browser"

    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: time.sleep(2) or b"late")
    t0 = time.monotonic()
    r = providers.tts_or_fallback("x", timeout=0.2)
    assert time.monotonic() - t0 < 1.0
    assert r["fallback"] == "browser" and "timeout" in r["reason"]


def test_success_returns_audio(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: b"ID3audio")
    assert providers.tts_or_fallback("x") == {"audio": b"ID3audio", "provider": "SARVAM"}


def test_api_tts_and_health(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)

    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert client.get("/api/health").json()["tts"] == "browser"
    r = client.post("/api/tts", json={"text": "namaste"})
    assert r.status_code == 200
    assert r.json() == {"fallback": "browser", "provider": "KEYLESS", "reason": "Sarvam key not set"}

    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    assert client.get("/api/health").json()["tts"] == "sarvam"  # 1G: health reports server TTS with a key

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(sarvam, "synthesize", boom)
    r = client.post("/api/tts", json={"text": "namaste"})
    assert r.status_code == 200 and r.json()["fallback"] == "browser"

    seen = []
    monkeypatch.setattr(sarvam, "synthesize", lambda text, lang="hi-IN": seen.append(text) or b"ID3audio")
    r = client.post("/api/tts", json={"text": "a" * 900})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == b"ID3audio"
    assert len(seen[0]) == 500


def test_provider_own_timeouterror_is_an_error_not_a_timeout(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")

    def slow(*a, **k):
        raise TimeoutError("slow")
    monkeypatch.setattr(sarvam, "synthesize", slow)
    r = providers.tts_or_fallback("x", timeout=1.0)
    assert "timeout after" not in r["reason"]
    assert r["reason"] == "provider error: TimeoutError"
