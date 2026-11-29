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


