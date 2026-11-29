"""Sarvam speech provider (optional, used only when SARVAM_API_KEY is set).

TTS: Bulbul v4-flash over the Sarvam REST API (checked against https://docs.sarvam.ai on 29 Nov 2026):
POST text-to-speech with an `api-subscription-key` header; the 200 reply is JSON whose `audios[0]` is
base64 WAV. ASR (Saaras) is still a stub: the browser does speech recognition.

Without a key nothing is sent and both functions raise ProviderUnavailable("Sarvam key not set").
Any HTTP error, timeout, network error or malformed reply raises ProviderUnavailable with a short fixed
message, so the API tells the frontend to fall back to browser speech. Error messages never carry the
key, the request headers or the response body.

    transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str     # stub
    synthesize(text: str, lang: str = "hi-IN") -> bytes            # WAV bytes
"""
import base64
import binascii
import json
import os
import urllib.error
import urllib.request

TTS_URL = "https://api.sarvam.ai/text-to-speech"
TTS_MODEL = "bulbul:v4-flash"
TTS_LANGUAGE = "hi-IN"
DEFAULT_SPEAKER = "simran_hi_conversation"
MAX_TTS_CHARS = 2500  # the API accepts at most this many characters per request
REQUEST_TIMEOUT_S = 3.0


class ProviderUnavailable(RuntimeError):
    pass


def has_key() -> bool:
    """True only for a non-empty SARVAM_API_KEY (unset, empty or blank means no key)."""
    return bool((os.getenv("SARVAM_API_KEY") or "").strip())


def speaker() -> str:
    """The Bulbul voice: SARVAM_SPEAKER if set, so voices switch without code changes."""
    return os.getenv("SARVAM_SPEAKER", "").strip() or DEFAULT_SPEAKER


def transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str:
    if not has_key():
        raise ProviderUnavailable("Sarvam key not set")
    raise ProviderUnavailable("Sarvam ASR not built yet")


def _is_timeout(err: BaseException) -> bool:
    if isinstance(err, TimeoutError):  # socket.timeout is an alias of TimeoutError
        return True
    return isinstance(err, urllib.error.URLError) and isinstance(err.reason, TimeoutError)


def synthesize(text: str, lang: str = TTS_LANGUAGE) -> bytes:
    if not has_key():
        raise ProviderUnavailable("Sarvam key not set")
    text = (text or "").strip()
    if not text:
        raise ProviderUnavailable("no text")
    body = {"text": text[:MAX_TTS_CHARS], "language_code": lang or TTS_LANGUAGE, "model": TTS_MODEL,
            "speaker": speaker(), "output_audio_codec": "wav"}
    req = urllib.request.Request(
        TTS_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"api-subscription-key": os.getenv("SARVAM_API_KEY", "").strip(),
                 "Content-Type": "application/json"})
    # Each failure raises a fixed message `from None`, so no chained exception (with its body or URL) travels on.
    failure = None
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        failure = f"Sarvam HTTP {err.code}"
        err.close()
    except (urllib.error.URLError, OSError) as err:
        failure = "Sarvam timeout" if _is_timeout(err) else "Sarvam network error"
    if failure:
        raise ProviderUnavailable(failure) from None

    try:
        audios = json.loads(raw.decode("utf-8")).get("audios")
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise ValueError
        audio = base64.b64decode(audios[0], validate=True)
    except (ValueError, AttributeError, binascii.Error):
        raise ProviderUnavailable("Sarvam bad response") from None
    if len(audio) < 12 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ProviderUnavailable("Sarvam bad audio")
    return audio
