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
    monkeypatch.setenv("SARVAM_API_KEY", "dummy")
    r = providers.tts_or_fallback("namaste")
    assert r["audio"] is None and r["fallback"] == "browser"
    assert r["reason"] == "Sarvam TTS not built yet"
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
