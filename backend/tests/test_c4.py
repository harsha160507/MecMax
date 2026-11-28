"""C4: the BharatSkills/NIMI licence is not confirmed (docs/LICENCE_CHECK_C4.md), so nothing is attributed to it."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORPUS = json.loads((ROOT / "backend/data/corpus_demo_ds1.json").read_text(encoding="utf-8"))
TREE_TEXT = (ROOT / "backend/data/tree_ev_not_charging.json").read_text(encoding="utf-8").lower()
OUTSIDE = ["bharatskills", "nimi", "dgt"]


def test_corpus_says_licence_not_yet_confirmed():
    assert "licence not yet confirmed" in CORPUS["content_licence"].lower()
    assert "fictional" in CORPUS["document"].lower()


def test_no_citation_or_sop_step_is_attributed_to_unlicensed_material():
    for spec in CORPUS["specs"]:
        assert not any(w in spec["citation"].lower() for w in OUTSIDE), spec["id"]
    assert not any(w in TREE_TEXT for w in OUTSIDE)


def test_readme_and_check_record_say_licence_not_yet_confirmed():
    assert "licence not yet confirmed" in (ROOT / "README.md").read_text(encoding="utf-8").lower()
    assert "licence not yet confirmed" in (ROOT / "docs/LICENCE_CHECK_C4.md").read_text(encoding="utf-8").lower()
