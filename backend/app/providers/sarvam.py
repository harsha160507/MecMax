"""Sarvam ASR/TTS provider (optional, used only when SARVAM_API_KEY is set).

TODO(build): implement against the current Sarvam API docs (https://docs.sarvam.ai).
Check the endpoint paths, model names (Saaras/Saarika ASR, Bulbul TTS) and request fields
against the docs rather than from memory. Keep this interface so the keyless path never changes:

    transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str
    synthesize(text: str, lang: str = "hi-IN") -> bytes   # wav/mp3 for the customer-note audio

On any error or timeout, raise ProviderUnavailable so the API can tell the frontend to fall back
to browser speech. That fallback is the "what if Sarvam is down" story in the pitch.
"""


class ProviderUnavailable(RuntimeError):
    pass


def transcribe(audio_bytes: bytes, lang: str = "hi-IN") -> str:
    raise ProviderUnavailable("Sarvam ASR not implemented yet")


def synthesize(text: str, lang: str = "hi-IN") -> bytes:
    raise ProviderUnavailable("Sarvam TTS not implemented yet")
