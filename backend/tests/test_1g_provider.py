"""1G piece 1: Sarvam Bulbul TTS provider (app/providers/sarvam.py).

No real network: every HTTP call goes to a fake `urlopen` patched on `sarvam.urllib.request`, and an autouse
fixture fails the test if any un-patched urlopen is reached. The key is a unique fake string, never a real one.
"""
import base64
import inspect
import io
import json
import logging
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import pytest

from app import providers
from app.providers import sarvam

FAKE_KEY = "sk_test_FAKE_1g_9f3a"
SARVAM_SRC = Path(__file__).resolve().parents[1] / "app" / "providers" / "sarvam.py"


# ---------- guards and fakes ----------

def _no_network(*a, **k):
    pytest.fail("un-patched urlopen called: a 1G test tried to reach the network")


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _no_network)
    yield


def make_wav(n_frames=160, rate=22050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x01" * n_frames)
    return buf.getvalue()


WAV = make_wav()


class FakeResp:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self, *a):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        pass


_MISSING = object()


class FakeUrlopen:
    """Records every call (the Request, its headers, JSON body and timeout) and answers with `respond`."""

    def __init__(self, respond):
        self.respond = respond
        self.calls = []

    def __call__(self, req, data=None, timeout=_MISSING, *a, **k):
        headers = {name.lower(): value for name, value in req.header_items()}
        try:
            body = json.loads((req.data or b"").decode("utf-8"))
        except ValueError:
            body = None
        self.calls.append({"req": req, "url": req.full_url, "method": req.get_method(), "headers": headers,
                           "body": body, "timeout": timeout, "data_arg": data})
        r = self.respond
        if isinstance(r, BaseException):
            raise r
        if callable(r):
            return r(req)
        return r


def ok_json(obj) -> FakeResp:
    return FakeResp(json.dumps(obj).encode("utf-8"))


def ok_audio(audio: bytes = WAV) -> FakeResp:
    return ok_json({"request_id": "req_1g", "audios": [base64.b64encode(audio).decode("ascii")]})


def http_error(code: int) -> urllib.error.HTTPError:
    # The error body echoes the key and a provider code: neither may reach any message.
    body = json.dumps({"error": {"message": f"x {FAKE_KEY}", "code": "rate_limit_exceeded_error",
                                 "request_id": "req_err"}}).encode()
    return urllib.error.HTTPError("https://api.sarvam.ai/text-to-speech", code, "msg", {"Content-Type": "application/json"},
                                  io.BytesIO(body))


def install(monkeypatch, respond) -> FakeUrlopen:
    fake = FakeUrlopen(respond)
    monkeypatch.setattr(sarvam.urllib.request, "urlopen", fake)
    return fake


def with_key(monkeypatch, key=FAKE_KEY):
    monkeypatch.setenv("SARVAM_API_KEY", key)


def assert_no_leak(*texts):
    for t in texts:
        assert FAKE_KEY not in str(t), "the API key leaked"
        assert FAKE_KEY[-8:] not in str(t), "part of the API key leaked"


# ---------- constants ----------

def test_constants_are_the_contract():
    assert sarvam.TTS_URL == "https://api.sarvam.ai/text-to-speech"
    assert sarvam.TTS_MODEL == "bulbul:v4-flash"
    assert sarvam.TTS_LANGUAGE == "hi-IN"
    assert sarvam.DEFAULT_SPEAKER == "simran_hi_conversation"
    assert sarvam.MAX_TTS_CHARS == 2500
    assert sarvam.REQUEST_TIMEOUT_S == 3.0
    assert providers.PROVIDER_TIMEOUT_S == 3.0


def test_synthesize_signature_defaults_to_hindi():
    sig = inspect.signature(sarvam.synthesize)
    assert sig.parameters["lang"].default == "hi-IN"


def test_only_stdlib_http():
    src = SARVAM_SRC.read_text(encoding="utf-8")
    assert re.search(r"^\s*import\s+urllib\.request\b", src, re.M), "sarvam.py must use stdlib urllib.request"
    for mod in ("httpx", "requests", "aiohttp", "sarvamai"):
        assert not re.search(rf"^\s*(import|from)\s+{mod}\b", src, re.M), mod
    assert sarvam.urllib.request is urllib.request


# ---------- no key / no text: no call ----------

@pytest.mark.parametrize("val", [None, "", "   ", "\t\n"])
def test_no_key_raises_and_never_calls(monkeypatch, val):
    if val is not None:
        monkeypatch.setenv("SARVAM_API_KEY", val)
    fake = install(monkeypatch, ok_audio())
    assert sarvam.has_key() is False
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.synthesize("namaste")
    assert str(ei.value) == "Sarvam key not set"
    r = providers.tts_or_fallback("namaste")
    assert r == {"audio": None, "provider": "KEYLESS", "fallback": "browser", "reason": "Sarvam key not set"}
    assert fake.calls == []


@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
def test_blank_text_raises_no_text_and_never_calls(monkeypatch, text):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.synthesize(text)
    assert str(ei.value) == "no text"
    assert fake.calls == []


def test_has_key_unchanged(monkeypatch):
    with_key(monkeypatch, "  padded  ")
    assert sarvam.has_key() is True
    monkeypatch.setenv("SARVAM_API_KEY", " ")
    assert sarvam.has_key() is False


# ---------- request shape ----------

def test_request_url_method_headers_body(monkeypatch):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    out = sarvam.synthesize("आपने 56.2 वोल्ट बोला। सही है?")
    assert out == WAV
    assert len(fake.calls) == 1
    c = fake.calls[0]
    assert c["url"] == "https://api.sarvam.ai/text-to-speech"
    assert c["method"] == "POST"
    assert c["data_arg"] is None  # the body travels on the Request, not as a second urlopen argument
    assert c["headers"].get("api-subscription-key") == FAKE_KEY
    assert c["headers"].get("content-type") == "application/json"
    assert "authorization" not in c["headers"]  # no Bearer header
    assert not any("bearer" in str(v).lower() for v in c["headers"].values())
    b = c["body"]
    assert isinstance(b, dict)
    assert b["text"] == "आपने 56.2 वोल्ट बोला। सही है?"
    assert b["language_code"] == "hi-IN"
    assert b["model"] == "bulbul:v4-flash"
    assert b["speaker"] == "simran_hi_conversation"
    assert b["output_audio_codec"] == "wav"
    assert FAKE_KEY not in json.dumps(b, ensure_ascii=False)  # the key goes in the header only
    assert FAKE_KEY not in c["url"]


def test_body_is_utf8_json(monkeypatch):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    sarvam.synthesize("गाड़ी")
    raw = fake.calls[0]["req"].data
    assert isinstance(raw, bytes)
    assert json.loads(raw.decode("utf-8"))["text"] == "गाड़ी"


def test_lang_argument_is_sent(monkeypatch):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    sarvam.synthesize("namaste", "bn-IN")
    assert fake.calls[0]["body"]["language_code"] == "bn-IN"


def test_timeout_passed_to_urlopen_is_3s(monkeypatch):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    sarvam.synthesize("namaste")
    assert fake.calls[0]["timeout"] == 3.0 == sarvam.REQUEST_TIMEOUT_S


@pytest.mark.parametrize("n, expected", [(1, 1), (2500, 2500), (2501, 2500), (6000, 2500)])
def test_text_cut_to_max_chars(monkeypatch, n, expected):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    text = "क" * n
    sarvam.synthesize(text)
    sent = fake.calls[0]["body"]["text"]
    assert sent == text[:expected] and len(sent) == expected


# ---------- speaker setting ----------

def test_speaker_default(monkeypatch):
    assert sarvam.speaker() == "simran_hi_conversation"
    monkeypatch.setenv("SARVAM_SPEAKER", "   ")
    assert sarvam.speaker() == "simran_hi_conversation"
    monkeypatch.setenv("SARVAM_SPEAKER", "")
    assert sarvam.speaker() == "simran_hi_conversation"


def test_speaker_override_is_sent(monkeypatch):
    with_key(monkeypatch)
    monkeypatch.setenv("SARVAM_SPEAKER", "  aditya  ")
    assert sarvam.speaker() == "aditya"
    fake = install(monkeypatch, ok_audio())
    sarvam.synthesize("namaste")
    assert fake.calls[0]["body"]["speaker"] == "aditya"


def test_speaker_read_at_call_time(monkeypatch):
    with_key(monkeypatch)
    fake = install(monkeypatch, ok_audio())
    sarvam.synthesize("ek")
    monkeypatch.setenv("SARVAM_SPEAKER", "ritu")
    sarvam.synthesize("do")
    assert [c["body"]["speaker"] for c in fake.calls] == ["simran_hi_conversation", "ritu"]


# ---------- success ----------

def test_success_returns_wav_bytes(monkeypatch):
    with_key(monkeypatch)
    install(monkeypatch, ok_audio())
    out = sarvam.synthesize("namaste")
    assert isinstance(out, bytes) and out == WAV
    assert out[:4] == b"RIFF" and out[8:12] == b"WAVE"


def test_success_via_tts_or_fallback(monkeypatch):
    with_key(monkeypatch)
    install(monkeypatch, ok_audio())
    r = providers.tts_or_fallback("namaste", timeout=2.0)
    assert r == {"audio": WAV, "provider": "SARVAM"}
    assert_no_leak(r, repr(r))


# ---------- failures: exact messages, fallback, no leak ----------

def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


FAILURES = [
    # (id, respond, expected message)
    ("http402", http_error(402), "Sarvam HTTP 402"),
    ("http429", http_error(429), "Sarvam HTTP 429"),
    ("http403", http_error(403), "Sarvam HTTP 403"),
    ("http500", http_error(500), "Sarvam HTTP 500"),
    ("http400", http_error(400), "Sarvam HTTP 400"),
    ("http422", http_error(422), "Sarvam HTTP 422"),
    ("timeout_builtin", TimeoutError("timed out"), "Sarvam timeout"),
    ("socket_timeout", socket.timeout("timed out"), "Sarvam timeout"),
    ("urlerror_timeout", urllib.error.URLError(socket.timeout("timed out")), "Sarvam timeout"),
    ("urlerror_timeouterror", urllib.error.URLError(TimeoutError("timed out")), "Sarvam timeout"),
    ("urlerror_dns", urllib.error.URLError(f"getaddrinfo failed {FAKE_KEY}"), "Sarvam network error"),
    ("conn_refused", ConnectionRefusedError("refused"), "Sarvam network error"),
    ("conn_reset", ConnectionResetError("reset"), "Sarvam network error"),
    ("oserror", OSError("io"), "Sarvam network error"),
    ("not_json", FakeResp(b"<html>oops</html>"), "Sarvam bad response"),
    ("json_list", ok_json([]), "Sarvam bad response"),
    ("no_audios", ok_json({"request_id": "r"}), "Sarvam bad response"),
    ("audios_null", ok_json({"audios": None}), "Sarvam bad response"),
    ("audios_empty", ok_json({"audios": []}), "Sarvam bad response"),
    ("audios_int", ok_json({"audios": [123]}), "Sarvam bad response"),
    ("audios_none_item", ok_json({"audios": [None]}), "Sarvam bad response"),
    ("bad_b64_padding", ok_json({"audios": ["abc"]}), "Sarvam bad response"),
    ("bad_b64_single", ok_json({"audios": ["A"]}), "Sarvam bad response"),
    ("mp3_not_wav", ok_json({"audios": [_b64(b"ID3\x04\x00\x00fake-mp3\xff\xfb")]}), "Sarvam bad audio"),
    ("riff_not_wave", ok_json({"audios": [_b64(b"RIFF\x24\x00\x00\x00AVI LIST")]}), "Sarvam bad audio"),
    ("riff_short", ok_json({"audios": [_b64(b"RIFF")]}), "Sarvam bad audio"),
    ("wave_wrong_place", ok_json({"audios": [_b64(b"WAVERIFF" + b"\x00" * 8)]}), "Sarvam bad audio"),
]


@pytest.mark.parametrize("respond, message", [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES])
def test_failure_raises_exact_message_and_never_leaks(monkeypatch, caplog, capsys, respond, message):
    caplog.set_level(logging.DEBUG)
    with_key(monkeypatch)
    fake = install(monkeypatch, respond)
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.synthesize("namaste")
    exc = ei.value
    assert str(exc) == message
    assert len(fake.calls) == 1
    # Never the response body, the request headers or the key in the error.
    for bad in ("rate_limit_exceeded_error", "req_err", "api-subscription-key", "<html>"):
        assert bad not in str(exc) and bad not in repr(exc)
    assert_no_leak(str(exc), repr(exc), exc.args)
    r = providers.tts_or_fallback("namaste", timeout=2.0)
    assert r == {"audio": None, "provider": "KEYLESS", "fallback": "browser", "reason": message}
    out = capsys.readouterr()
    assert_no_leak(r, repr(r), caplog.text, out.out, out.err)
    for rec in caplog.records:
        assert_no_leak(rec.getMessage(), rec.args, rec.exc_text or "")


def test_empty_audio_string_is_rejected(monkeypatch):
    with_key(monkeypatch)
    install(monkeypatch, ok_json({"audios": [""]}))
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.synthesize("namaste")
    # "" decodes to empty bytes: the spec says bad audio; a stricter bad-response check is also acceptable.
    assert str(ei.value) in {"Sarvam bad audio", "Sarvam bad response"}


def test_http_error_cause_does_not_leak_through_chain(monkeypatch):
    """Even the chained exception (raise ... from) must not carry the key in its own message."""
    with_key(monkeypatch)
    install(monkeypatch, http_error(429))
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.synthesize("namaste")
    import traceback
    tb = "".join(traceback.format_exception(ei.value))
    assert "Sarvam HTTP 429" in tb
    # The fake HTTPError's body holds the key; the formatted traceback must not read and print it.
    assert FAKE_KEY not in tb


def test_key_not_in_success_return(monkeypatch):
    with_key(monkeypatch)
    install(monkeypatch, ok_audio())
    out = sarvam.synthesize("namaste")
    assert FAKE_KEY.encode() not in out


# ---------- hung provider ----------

def _drain_pool():
    providers._executor.submit(lambda: None).result(timeout=5)


def test_hung_urlopen_falls_back_fast(monkeypatch):
    with_key(monkeypatch)
    release = threading.Event()

    def hang(req):
        release.wait(10)
        return ok_audio()
    fake = install(monkeypatch, hang)
    try:
        t0 = time.monotonic()
        r = providers.tts_or_fallback("namaste", timeout=0.2)
        elapsed = time.monotonic() - t0
        assert elapsed < 1.5
        assert r["audio"] is None and r["fallback"] == "browser" and r["provider"] == "KEYLESS"
        assert "timeout" in r["reason"]
        assert_no_leak(r, repr(r))
    finally:
        release.set()
        _drain_pool()
    assert len(fake.calls) == 1
    assert fake.calls[0]["timeout"] == 3.0


def test_default_provider_timeout_matches_request_timeout():
    assert providers.tts_or_fallback.__defaults__[-1] == providers.PROVIDER_TIMEOUT_S == 3.0
    assert sarvam.REQUEST_TIMEOUT_S <= providers.PROVIDER_TIMEOUT_S


# ---------- ASR stays a stub ----------

def test_transcribe_stays_stub(monkeypatch):
    fake = install(monkeypatch, ok_audio())
    with pytest.raises(sarvam.ProviderUnavailable, match="^Sarvam key not set$"):
        sarvam.transcribe(b"\x00")
    with_key(monkeypatch)
    with pytest.raises(sarvam.ProviderUnavailable) as ei:
        sarvam.transcribe(b"\x00")
    assert str(ei.value) == "Sarvam ASR not built yet"
    assert fake.calls == []
