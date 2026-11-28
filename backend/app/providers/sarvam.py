"""Sarvam provider (optional, used only when SARVAM_API_KEY is set).

Built: Bulbul text-to-speech for the customer note, so the mechanic can send real audio.
Not built: Saaras ASR. Server-side ASR needs MediaRecorder upload and format handling, so listening stays
in the browser (the project notes §5a item 6). `transcribe` reports "key not set" / not implemented.

API (docs.sarvam.ai, "Text to Speech > Convert", read 28 Nov 2026):
    POST https://api.sarvam.ai/text-to-speech, header `api-subscription-key`
    body {"text": <=2500 chars, "language_code": "hi-IN", "model": "bulbul:v3", ...}
    response {"request_id": ..., "audios": [<base64 WAV>]}

Plain stdlib (urllib), so the keyless image needs no extra dependency. Any error or timeout raises
ProviderUnavailable, and the app falls back to the keyless text + browser read-aloud path. That fallback is
the "what if Sarvam gets costly or goes down" story in the pitch.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

TTS_URL = "https://api.sarvam.ai/text-to-speech"
TTS_MODEL = "bulbul:v3"  # the API default; its default voice is used (no speaker field)
TIMEOUT_S = 8.0
MAX_CHARS = 2500


class ProviderUnavailable(RuntimeError):
    pass


def _key() -> str:
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if not key:
        raise ProviderUnavailable("Sarvam key not set")
    return key


def transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str:
    _key()
    raise ProviderUnavailable("Sarvam ASR not built in this prototype; browser ASR is used")


def synthesize(text: str, lang: str = "hi-IN", opener=urllib.request.urlopen) -> bytes:
    """Return WAV bytes for `text`. `opener` is injectable for tests (no network in CI)."""
    key = _key()
    body = {"text": text[:MAX_CHARS], "language_code": lang, "model": TTS_MODEL}
    req = urllib.request.Request(TTS_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"api-subscription-key": key, "Content-Type": "application/json"})
    try:
        with opener(req, timeout=TIMEOUT_S) as res:
            payload = json.loads(res.read().decode("utf-8"))
        return base64.b64decode(payload["audios"][0])
    except urllib.error.HTTPError as exc:
        raise ProviderUnavailable(f"HTTP {exc.code}") from exc
    except Exception as exc:  # network, truncated body, bad JSON or shape: all mean "fall back to keyless"
        raise ProviderUnavailable(type(exc).__name__) from exc
