"""Speech providers.

Mode is chosen at startup:
  * KEYLESS (default): no server-side speech. The browser does ASR (Web Speech API, hi-IN) and TTS
    (speechSynthesis). This is what `docker compose up` gives judges, with no keys needed.
  * SARVAM: enabled only when SARVAM_API_KEY is set. Adds Bulbul TTS for the customer note (see sarvam.py).
    ASR stays in the browser; Saaras ASR is a "key not set" stub in this prototype.
"""
import os


def sarvam_key_set() -> bool:
    return bool(os.getenv("SARVAM_API_KEY", "").strip())


def speech_mode() -> str:
    return "SARVAM" if sarvam_key_set() else "KEYLESS"
