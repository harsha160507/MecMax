"""C5: the keyless customer note is TEXT (read aloud by browser TTS, shared as text via wa.me)."""
import json
from pathlib import Path

import pytest

from app.engine import DATA_DIR, Engine, Session

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
TREE = json.loads((DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))


def _note(engine: Engine, diagnosis: str) -> dict:
    s = Session(id="t")
    s.state, s.diagnosis = "DIAGNOSED", diagnosis
    return engine.customer_note(s)


@pytest.mark.parametrize("name", ["index.html", "app.js"])
def test_frontend_never_says_voice_note(name):
    assert "voice note" not in (FRONTEND / name).read_text(encoding="utf-8").lower()


def test_share_link_is_text_only():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND / "app.js").read_text(encoding="utf-8")
    assert "Share text on WhatsApp" in html
    assert "Text note." in html and "reads it aloud in this browser" in html
    assert 'wa.me/?text=" + encodeURIComponent(r.customer_note.text)' in js


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_customer_note_text_never_says_voice_note(diagnosis):
    note = _note(Engine(), diagnosis)
    assert note["text"] == TREE["diagnoses"][diagnosis]["customer"]
    assert "voice note" not in note["text"].lower()
