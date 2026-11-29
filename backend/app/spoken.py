"""Roman Hinglish -> Devanagari spoken text for Sarvam TTS (1G).

Sarvam's docs advise native script for Indic words, so every reply also carries `say_spoken`. The screen keeps the
Roman `say`. Data-driven from data/spoken_hi.json: phrases first (longest first), then single words. Digits are
never rewritten, so no number can be added, dropped or changed; allowlisted acronyms (MCB, BMS, ...) stay Latin.
"""
import json
import re
from pathlib import Path

_RAW = json.loads((Path(__file__).resolve().parent.parent / "data" / "spoken_hi.json").read_text(encoding="utf-8"))
LATIN_ALLOWLIST = frozenset(_RAW["latin_allowlist"])
_WORDS: dict[str, str] = _RAW["words"]
_PHRASES = [(re.compile(r"(?<![A-Za-z0-9])" + re.escape(k) + r"(?![A-Za-z0-9])", re.I), v)
            for k, v in sorted(_RAW["phrases"].items(), key=lambda kv: -len(kv[0]))]
_LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")
_SENTENCE_DOT = re.compile(r"(?<!\d)\.|\.(?!\d)")  # a full stop, not the point inside "56.2"


def _word(tok: str) -> str:
    if tok in LATIN_ALLOWLIST:
        return tok
    hit = _WORDS.get(tok) or _WORDS.get(tok.lower())
    if hit:
        return hit
    if "-" in tok:  # "Charging-port" -> each part on its own
        return "-".join(_word(p) for p in tok.split("-"))
    return tok


def to_spoken(roman: str) -> str:
    text = roman or ""
    for pattern, dev in _PHRASES:
        text = pattern.sub(dev, text)
    text = _LATIN_TOKEN.sub(lambda m: _word(m.group(0)), text)
    return _SENTENCE_DOT.sub("।", text).strip()
