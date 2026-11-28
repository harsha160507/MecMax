"""Speech providers.

Mode is chosen at startup:
  * KEYLESS (default): no server-side speech. The browser does ASR (Web Speech API, hi-IN) and TTS
    (speechSynthesis). This is what `docker-compose up` gives judges, with no keys needed.
  * SARVAM: enabled only when SARVAM_API_KEY is set. Server-side TTS via Sarvam (see sarvam.py,
    a stub today). Any error or a timeout falls back to browser speech (tts_or_fallback).
"""
import concurrent.futures

from . import sarvam

PROVIDER_TIMEOUT_S = 3.0  # a slow or hung provider never blocks a request for longer than this

# Module-level pool: a hung call keeps its worker busy, but the caller stops waiting at the timeout.
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="speech")


def speech_mode() -> str:
    return "SARVAM" if sarvam.has_key() else "KEYLESS"


def mode_label() -> str:
    """Honest status text for the UI badge. Sarvam TTS is not built yet (BUILD_PLAN C7)."""
    if speech_mode() == "SARVAM":
        return "Sarvam key set, TTS not built yet"
    return "KEYLESS mode, Sarvam key not set"


def _fallback(reason: str) -> dict:
    return {"audio": None, "provider": "KEYLESS", "fallback": "browser", "reason": reason}


def tts_or_fallback(text: str, lang: str = "hi-IN", timeout: float = PROVIDER_TIMEOUT_S) -> dict:
    """Server TTS if it works within `timeout` seconds, else a browser-speech fallback. Never raises."""
    if not sarvam.has_key():
        return _fallback("Sarvam key not set")  # don't even start the provider call
    try:
        future = _executor.submit(sarvam.synthesize, text, lang)  # looked up now, so tests can patch it
    except Exception as err:  # e.g. executor shut down
        return _fallback(f"provider error: {type(err).__name__}")
    try:
        audio = future.result(timeout=timeout)
    except concurrent.futures.TimeoutError as err:
        # On Python 3.11+ this is the builtin TimeoutError, so a provider that raises its own
        # TimeoutError lands here too. Only a future that is still running is a real timeout.
        if future.done() and not future.cancelled() and future.exception() is err:
            return _fallback(f"provider error: {type(err).__name__}")
        future.cancel()
        return _fallback(f"provider timeout after {timeout:g} s")
    except sarvam.ProviderUnavailable as err:
        return _fallback(str(err) or "provider unavailable")
    except Exception as err:
        return _fallback(f"provider error: {type(err).__name__}")
    if not isinstance(audio, (bytes, bytearray)) or not audio:
        return _fallback("provider returned no audio")
    return {"audio": bytes(audio), "provider": "SARVAM"}
