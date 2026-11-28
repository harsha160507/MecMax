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


DEMO = "port_thermistor_harness"


def test_no_sample_file_means_no_player(monkeypatch, tmp_path):
    import app.engine as eng
    monkeypatch.setattr(eng, "SAMPLES_DIR", tmp_path)
    note = _note(Engine(), DEMO)
    assert note["sample_audio"] is None and note["sample_label"] is None


def test_repo_has_no_fake_sample_audio():
    # The slot is documented, but the recording must come from a team member, never be faked.
    import app.engine as eng
    assert (eng.SAMPLES_DIR / "README.md").is_file()
    if not (eng.SAMPLES_DIR / f"customer_note_{DEMO}.mp3").is_file():
        assert _note(Engine(), DEMO)["sample_audio"] is None


def test_sample_file_present_gives_labelled_static_url(monkeypatch, tmp_path):
    import app.engine as eng
    (tmp_path / f"customer_note_{DEMO}.mp3").write_bytes(b"not real audio, test only")
    monkeypatch.setattr(eng, "SAMPLES_DIR", tmp_path)
    e = Engine()
    note = _note(e, DEMO)
    assert note["sample_audio"] == f"/static/samples/customer_note_{DEMO}.mp3"
    assert "Sample" in note["sample_label"] and "voice note" not in note["sample_label"].lower()
    other = next(d for d in TREE["diagnoses"] if d != DEMO)
    assert _note(e, other)["sample_audio"] is None  # only the diagnosis whose file exists


def test_sample_label_never_says_voice_note():
    import app.engine as eng
    assert "voice note" not in eng.SAMPLE_LABEL.lower() and "Sample" in eng.SAMPLE_LABEL


def test_frontend_shows_player_only_when_sample_set():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND / "app.js").read_text(encoding="utf-8")
    assert '<figure id="sample" class="sample" hidden>' in html and "<audio" in html
    assert '$("sample").hidden = !sample;' in js


def test_samples_folder_not_ignored_and_shipped_in_docker():
    for name in (".gitignore", ".dockerignore"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "samples" not in text and "frontend" not in text and ".mp3" not in text
    assert "COPY frontend frontend" in (ROOT / "Dockerfile").read_text(encoding="utf-8")
