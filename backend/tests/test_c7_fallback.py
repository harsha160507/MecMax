"""C7 Tester: Sarvam stub, tts_or_fallback and POST /api/tts fallback paths, health, frontend guard."""
import re
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import providers
from app.main import app
from app.providers import sarvam

ROOT = Path(__file__).resolve().parents[2]
SARVAM_SRC = ROOT / "backend" / "app" / "providers" / "sarvam.py"
APP_JS = ROOT / "frontend" / "app.js"

FALLBACK_KEYS = {"fallback", "provider", "reason"}


@pytest.fixture
def client():
    return TestClient(app)


def _set_key(monkeypatch, val):
    if val is None:
        monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    else:
        monkeypatch.setenv("SARVAM_API_KEY", val)


def _assert_json_fallback(r, reason_part=None):
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert set(body) == FALLBACK_KEYS
    assert body["fallback"] == "browser" and body["provider"] == "KEYLESS"
    assert isinstance(body["reason"], str) and body["reason"]
    if reason_part:
        assert reason_part in body["reason"]
    return body


def _assert_fallback(r, reason_part=None):
    assert r["audio"] is None
    assert r["provider"] == "KEYLESS" and r["fallback"] == "browser"
    if reason_part:
        assert reason_part in r["reason"]


# ---------- no key: provider never called ----------

@pytest.mark.parametrize("val", [None, "", "   ", "\t\n"])
def test_no_key_never_calls_synthesize(monkeypatch, client, val):
    _set_key(monkeypatch, val)
    calls = []

    def spy(*a, **k):
        calls.append((a, k))
        raise AssertionError("synthesize must not be called without a key")
    monkeypatch.setattr(sarvam, "synthesize", spy)

    assert sarvam.has_key() is False
    _assert_fallback(providers.tts_or_fallback("namaste"), "Sarvam key not set")
    assert providers.tts_or_fallback("namaste")["reason"] == "Sarvam key not set"
    body = _assert_json_fallback(client.post("/api/tts", json={"text": "namaste"}))
    assert body["reason"] == "Sarvam key not set"
    assert calls == []


@pytest.mark.parametrize("val", [None, "", "   "])
def test_real_stub_without_key_raises_key_not_set(monkeypatch, val):
    _set_key(monkeypatch, val)
    with pytest.raises(sarvam.ProviderUnavailable, match="key not set"):
        sarvam.synthesize("namaste")
    with pytest.raises(sarvam.ProviderUnavailable, match="key not set"):
        sarvam.transcribe(b"\x00\x01")


@pytest.mark.parametrize("val", ["dummy", "  padded-key  "])
def test_has_key_true_for_non_blank(monkeypatch, val):
    _set_key(monkeypatch, val)
    assert sarvam.has_key() is True
    assert providers.speech_mode() == "SARVAM"


def test_provider_unavailable_is_runtime_error():
    assert issubclass(sarvam.ProviderUnavailable, RuntimeError)


# ---------- key set, stub as built ----------

def test_key_set_stub_not_built_never_500(monkeypatch, client):
    # 1G: TTS is built; with a key and Sarvam failing (HTTP faked, never real) it still never 500s. ASR stays a stub.
    import io
    import urllib.error

    def fail(*a, **k):
        raise urllib.error.HTTPError(sarvam.TTS_URL, 500, "err", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(sarvam.urllib.request, "urlopen", fail)
    _set_key(monkeypatch, "dummy")
    _assert_fallback(providers.tts_or_fallback("namaste"), "Sarvam HTTP 500")
    body = _assert_json_fallback(client.post("/api/tts", json={"text": "namaste"}), "Sarvam HTTP 500")
    assert body["reason"] == "Sarvam HTTP 500"
    with pytest.raises(sarvam.ProviderUnavailable, match="Sarvam HTTP 500"):
        sarvam.synthesize("namaste")
    with pytest.raises(sarvam.ProviderUnavailable, match="not built yet"):
        sarvam.transcribe(b"")


def test_api_tts_empty_text_with_stub(monkeypatch, client):
    _set_key(monkeypatch, "dummy")
    _assert_json_fallback(client.post("/api/tts", json={"text": ""}))


# ---------- key set, provider errors and bad returns ----------

class CustomProviderError(Exception):
    pass


class DeeperError(LookupError):
    pass


def _raiser(exc):
    def fake(*a, **k):
        raise exc
    return fake


@pytest.mark.parametrize("exc, reason_part", [
    (sarvam.ProviderUnavailable("Sarvam 503"), "Sarvam 503"),
    (sarvam.ProviderUnavailable(""), "provider unavailable"),
    (RuntimeError("down"), "RuntimeError"),
    (ValueError("bad"), "ValueError"),
    (CustomProviderError("x"), "CustomProviderError"),
    (DeeperError("x"), "DeeperError"),
    (ConnectionError("refused"), "ConnectionError"),
    # On Python 3.11+ futures.TimeoutError is the builtin; a provider's own TimeoutError is still an error.
    (TimeoutError("slow"), "provider error: TimeoutError"),
    (OSError("io"), "OSError"),
])
def test_synthesize_errors_fall_back(monkeypatch, client, exc, reason_part):
    _set_key(monkeypatch, "dummy")
    monkeypatch.setattr(sarvam, "synthesize", _raiser(exc))
    _assert_fallback(providers.tts_or_fallback("x", timeout=1.0), reason_part)
    _assert_json_fallback(client.post("/api/tts", json={"text": "x"}))


@pytest.mark.parametrize("ret", [None, b"", bytearray(), "ID3 not bytes", 123, ["b"]])
def test_synthesize_bad_return_falls_back(monkeypatch, client, ret):
    _set_key(monkeypatch, "dummy")
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: ret)
    _assert_fallback(providers.tts_or_fallback("x", timeout=1.0), "no audio")
    _assert_json_fallback(client.post("/api/tts", json={"text": "x"}), "no audio")


def test_bytearray_return_becomes_bytes(monkeypatch):
    _set_key(monkeypatch, "dummy")
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: bytearray(b"ID3"))
    r = providers.tts_or_fallback("x", timeout=1.0)
    assert r == {"audio": b"ID3", "provider": "SARVAM"} and type(r["audio"]) is bytes


def test_tts_or_fallback_passes_text_and_lang(monkeypatch):
    _set_key(monkeypatch, "dummy")
    seen = []
    monkeypatch.setattr(sarvam, "synthesize", lambda text, lang="hi-IN": seen.append((text, lang)) or b"A")
    providers.tts_or_fallback("namaste", timeout=1.0)
    providers.tts_or_fallback("vanakkam", "ta-IN", timeout=1.0)
    assert seen == [("namaste", "hi-IN"), ("vanakkam", "ta-IN")]


# ---------- key set, hung provider ----------

def _drain_pool():
    # After the sleepers are released, wait until a worker is free again so no busy thread leaks on.
    providers._executor.submit(lambda: None).result(timeout=5)


def test_hung_provider_times_out(monkeypatch, client):
    _set_key(monkeypatch, "dummy")
    release = threading.Event()

    def hang(*a, **k):
        release.wait(10)
        return b"late"
    monkeypatch.setattr(sarvam, "synthesize", hang)
    try:
        t0 = time.monotonic()
        r = providers.tts_or_fallback("x", timeout=0.1)
        elapsed = time.monotonic() - t0
        _assert_fallback(r, "timeout")
        assert "0.1" in r["reason"]
        assert elapsed < 1.0
    finally:
        release.set()
        _drain_pool()


def test_many_hung_calls_beyond_pool_each_time_out(monkeypatch):
    _set_key(monkeypatch, "dummy")
    release = threading.Event()
    started = []

    def hang(*a, **k):
        started.append(1)
        release.wait(10)
        return b"late"
    monkeypatch.setattr(sarvam, "synthesize", hang)
    try:
        for _ in range(7):  # pool has 4 workers
            t0 = time.monotonic()
            r = providers.tts_or_fallback("x", timeout=0.05)
            assert time.monotonic() - t0 < 0.8
            _assert_fallback(r, "timeout")
        assert len(started) <= 4  # queued calls are cancelled, not run later
    finally:
        release.set()
        _drain_pool()
    # After release the provider works again.
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: b"ID3ok")
    assert providers.tts_or_fallback("x", timeout=1.0) == {"audio": b"ID3ok", "provider": "SARVAM"}


def test_api_tts_hung_provider_returns_json_200(monkeypatch, client):
    _set_key(monkeypatch, "dummy")
    release = threading.Event()
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: release.wait(10) and b"late")
    # The default timeout is bound at def time, so patch the function default for the route.
    monkeypatch.setattr(providers.tts_or_fallback, "__defaults__", ("hi-IN", 0.1))
    try:
        t0 = time.monotonic()
        r = client.post("/api/tts", json={"text": "x"})
        assert time.monotonic() - t0 < 1.5
        _assert_json_fallback(r, "timeout")
    finally:
        release.set()
        _drain_pool()


# ---------- key set, success ----------

def test_api_tts_success_returns_audio(monkeypatch, client):
    _set_key(monkeypatch, "dummy")
    audio = b"ID3\x04\x00\x00fake-mp3-bytes\xff\xfb"
    monkeypatch.setattr(sarvam, "synthesize", lambda *a, **k: audio)
    r = client.post("/api/tts", json={"text": "namaste"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"  # 1G: Sarvam returns WAV
    assert r.content == audio


@pytest.mark.parametrize("n, expected", [(1, 1), (499, 499), (500, 500), (501, 500), (5000, 500)])
def test_api_tts_text_cut_to_500(monkeypatch, client, n, expected):
    _set_key(monkeypatch, "dummy")
    seen = []
    monkeypatch.setattr(sarvam, "synthesize", lambda text, lang="hi-IN": seen.append(text) or b"A")
    text = ("गाड़ी" * 2000)[:n]
    r = client.post("/api/tts", json={"text": text})
    assert r.status_code == 200
    assert seen == [text[:expected]] and len(seen[0]) == expected


def test_api_tts_rejects_missing_text(client):
    assert client.post("/api/tts", json={}).status_code == 422


# ---------- constants, health, index ----------

def test_provider_timeout_is_small_positive():
    t = providers.PROVIDER_TIMEOUT_S
    assert isinstance(t, (int, float)) and 0 < t <= 5
    assert providers.tts_or_fallback.__defaults__[-1] == t


@pytest.mark.parametrize("val", [None, "", "   "])
def test_health_keyless(monkeypatch, client, val):
    _set_key(monkeypatch, val)
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["speech_mode"] == "KEYLESS"
    assert body["tts"] == "browser"
    assert "key not set" in body["mode_label"]
    assert client.get("/").status_code == 200


def test_health_sarvam(monkeypatch, client):
    _set_key(monkeypatch, "dummy")
    body = client.get("/api/health").json()
    assert body["speech_mode"] == "SARVAM"
    assert body["tts"] == "sarvam"  # 1G: server TTS is built
    assert body["mode_label"] == "Sarvam voice on (bulbul:v4-flash), browser fallback"
    assert client.get("/").status_code == 200


# ---------- static checks: no network in the stub ----------

def test_sarvam_module_makes_no_network_call():
    # 1G: the only network URL in sarvam.py is TTS_URL, and the only network call is urllib.request.urlopen.
    src = SARVAM_SRC.read_text(encoding="utf-8")
    doc = sarvam.__doc__ or ""
    code = src.replace(doc, "") if doc else src
    urls = re.findall(r"https?://[^\s)\"']+", code)
    assert urls == [sarvam.TTS_URL] == ["https://api.sarvam.ai/text-to-speech"]
    assert set(re.findall(r"https?://[^\s)\"']+", doc)) <= {"https://docs.sarvam.ai"}
    assert "http://" not in code
    for mod in ("httpx", "requests", "aiohttp", "http.client", "socket"):
        assert not re.search(rf"^\s*(import|from)\s+{re.escape(mod)}\b", src, re.M), mod
    assert re.findall(r"\burlopen\(", code) == ["urlopen("]
    assert "urllib.request.urlopen(" in code
    for other in ("build_opener", "urlretrieve", "OpenerDirector", ".open("):
        assert other not in code, other


# ---------- static checks: frontend server audio (1G: speakReply, shared by every reply and the note's Play) ----------

def _play_note_body():
    js = APP_JS.read_text(encoding="utf-8")
    m = re.search(r"async function speakReply\(text\)\s*\{(.*?)\n\}", js, re.S)
    assert m, "speakReply not found"
    return js, m.group(1)


def test_frontend_tts_only_in_sarvam_branch():
    js, body = _play_note_body()
    # /api/tts appears only inside the shared server-audio function.
    assert js.count("/api/tts") == body.count("/api/tts") == 1
    guard = re.search(r'if\s*\(\s*ttsMode\s*!==\s*"sarvam"[^\n]*?\)\s*return\s+speak\(text\);', body)
    assert guard, "missing early SARVAM guard"
    assert guard.start() < body.index("/api/tts")
    # ttsMode only becomes "sarvam" from the health response.
    assert re.search(r'ttsMode\s*=\s*h\.tts\s*===\s*"sarvam"\s*\?\s*"sarvam"\s*:\s*"browser"', js)
    assert re.search(r'let\s+ttsMode\s*=\s*"browser"', js)
    # The note's Play goes through the same guarded function.
    play = re.search(r"async function playNote\(\)\s*\{(.*?)\n\}", js, re.S)
    assert play and "speakReply(" in play.group(1) and "/api/tts" not in play.group(1)


def test_frontend_every_failure_path_speaks():
    _, body = _play_note_body()
    # Non-ok status or non-audio content type falls back to speak().
    assert re.search(r'if\s*\(\s*!res\.ok\s*\|\|\s*!\(res\.headers\.get\("content-type"\).*?startsWith\("audio/"\)\s*\)\s*'
                     r'return\s+speak\(text\);', body)
    # The fetch and play sit in a try whose catch speaks.
    t = body.index("try {")
    assert t < body.index("fetch(") < body.rindex("catch {")
    assert body.index("audio.play()") < body.rindex("catch {")
    assert re.search(r"catch\s*(\(\w*\))?\s*\{\s*return\s+speak\(text\);\s*\}", body)
    # A rejected play() (e.g. autoplay blocked) also speaks.
    assert re.search(r"audio\.play\(\)\.catch\(", body) and re.search(r"if\s*\(\s*failed\s*\)\s*return\s+speak\(text\);", body)
    # Every return in the function returns speak(text).
    returns = re.findall(r"return\b([^;]*);", body)
    assert returns and all(r.strip() == "speak(text)" for r in returns)
