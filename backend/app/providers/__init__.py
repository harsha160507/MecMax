"""Speech providers.

Mode is chosen at startup:
  * KEYLESS (default): no server-side speech. The browser does ASR (Web Speech API, hi-IN) and TTS
    (speechSynthesis). This is what `docker-compose up` gives judges, with no keys needed.
  * SARVAM: enabled only when SARVAM_API_KEY is set. Server-side ASR/TTS via Sarvam (see sarvam.py).
"""
import os


def speech_mode() -> str:
    return "SARVAM" if os.getenv("SARVAM_API_KEY") else "KEYLESS"


def mode_label() -> str:
    """Honest status text for the UI badge. Sarvam TTS is not built yet (BUILD_PLAN C7)."""
    if speech_mode() == "SARVAM":
        return "Sarvam key set, TTS not built yet"
    return "KEYLESS mode, Sarvam key not set"
