"""1F items #5 (note scrolls into view) and #6 (job log shows details)."""
import re
from pathlib import Path

from app.engine import Engine

APP_JS = (Path(__file__).resolve().parents[2] / "frontend" / "app.js").read_text(encoding="utf-8")
SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def _function_body(name: str) -> str:
    m = re.search(r"function\s+" + name + r"\s*\([^)]*\)\s*\{", APP_JS)
    assert m, f"{name}() not found in app.js"
    depth, i = 1, m.end()
    while depth and i < len(APP_JS):
        depth += {"{": 1, "}": -1}.get(APP_JS[i], 0)
        i += 1
    return APP_JS[m.end():i - 1]


def _block_after(body: str, pattern: str) -> str:
    m = re.search(pattern, body)
    assert m, f"{pattern!r} not found"
    depth, i = 1, m.end()
    while depth and i < len(body):
        depth += {"{": 1, "}": -1}.get(body[i], 0)
        i += 1
    return body[m.end():i - 1]


# Item 5
def test_1f_render_scrolls_customer_note_into_view():
    branch = _block_after(_function_body("render"), r"if\s*\(\s*r\.customer_note\s*\)\s*\{")
    assert re.search(r'\$\(\s*["\']note["\']\s*\)\.scrollIntoView\(', branch), branch


# Item 6a
def test_1f_reading_confirmed_log_carries_spec_range_citation():
    e = Engine()
    sid = e.new_session().id
    lines = ["Yaar, ye 48 volt ka EV scooter charge nahi le raha", *SAFETY, "haan", "56.2 volt", "haan"]
    for line in lines:
        e.turn(sid, line)
    log = e.sessions[sid].log
    entries = [x for x in log if x.get("kind") == "reading_confirmed"]
    assert entries, log
    for x in entries:
        for key in ("spec", "range", "citation"):
            assert x.get(key), f"reading_confirmed missing {key}: {x}"


# Item 6b
def test_1f_refresh_log_uses_textcontent_and_shows_details():
    body = _function_body("refreshLog")
    assert "innerHTML" not in body
    assert "textContent" in body
    assert "citation" in body
    assert "bound" in body
