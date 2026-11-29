"""1F items 9 and 10: capitalised verdict, tidy header at 375 px."""
import re
from pathlib import Path

from app.engine import Engine

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
FLOW = ["Yaar, ye 48 volt ka EV scooter charge nahi le raha", *SAFETY, "haan",
        "56.2 volt", "haan", "0.2 ohm", "haan", "OL aa raha hai, open hai", "haan"]
CSS = (Path(__file__).resolve().parents[2] / "frontend" / "style.css").read_text(encoding="utf-8")


def _says():
    e = Engine()
    sid = e.new_session().id
    return [(line, e.turn(sid, line)["say"]) for line in FLOW]


# Item 9
def test_open_circuit_verdict_starts_capitalised():
    assert _says()[-1][1].startswith("Open circuit")


def test_every_reply_starts_with_uppercase_or_digit():
    bad = [(l, s[:40]) for l, s in _says() if not (s[:1].isupper() or s[:1].isdigit())]
    assert bad == []


# Item 10
def _rule(selector: str) -> str:
    m = re.search(r"(?m)^\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert m, f"no {selector} rule"
    return m.group(1)


def test_header_wraps():
    assert re.search(r"flex-wrap\s*:\s*wrap", _rule("header"))


def test_pill_does_not_break():
    assert re.search(r"white-space\s*:\s*nowrap", _rule(".pill"))
