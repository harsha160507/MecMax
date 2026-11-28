"""Speech providers.

Mode is chosen at startup:
  * KEYLESS (default): no server-side speech. The browser does ASR (Web Speech API, hi-IN) and TTS
    (speechSynthesis). This is what `docker-compose up` gives judges, with no keys needed.
  * SARVAM: enabled only when SARVAM_API_KEY is set. Server-side ASR/TTS via Sarvam (see sarvam.py).
"""
import os


def speech_mode() -> str:
    return "SARVAM" if os.getenv("SARVAM_API_KEY") else "KEYLESS"
