"""Sarvam ASR/TTS provider STUB (optional, used only when SARVAM_API_KEY is set).

Today this module never calls Sarvam: there is no endpoint, no model name and no HTTP client here.
Without a key both functions raise ProviderUnavailable("Sarvam key not set"). With a key they raise
"... not built yet", so the API always falls back to keyless browser speech.

TODO(build): implement against the current Sarvam API docs (https://docs.sarvam.ai).
Check the endpoint paths, model names (Saaras/Saarika ASR, Bulbul TTS) and request fields
against the docs rather than from memory. Keep this interface so the keyless path never changes:

    transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str
    synthesize(text: str, lang: str = "hi-IN") -> bytes   # wav/mp3 for the customer-note audio

On any error or timeout, raise ProviderUnavailable so the API can tell the frontend to fall back
to browser speech. That fallback is the "what if Sarvam is down" story in the pitch.
"""
import os


class ProviderUnavailable(RuntimeError):
    pass


def has_key() -> bool:
    """True only for a non-empty SARVAM_API_KEY (unset, empty or blank means no key)."""
    return bool((os.getenv("SARVAM_API_KEY") or "").strip())


def transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str:
    if not has_key():
        raise ProviderUnavailable("Sarvam key not set")
    raise ProviderUnavailable("Sarvam ASR not built yet")


def synthesize(text: str, lang: str = "hi-IN") -> bytes:
    if not has_key():
        raise ProviderUnavailable("Sarvam key not set")
    raise ProviderUnavailable("Sarvam TTS not built yet")
