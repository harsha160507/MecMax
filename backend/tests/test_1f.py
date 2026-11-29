"""1F: review fixes found after C7."""
import json
import re

import pytest

from app.engine import DATA_DIR, Engine

TREE = json.loads((DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def run(engine, sid, *lines):
    out = None
    for line in lines:
        out = engine.turn(sid, line)
    return out


# ---------------------------------------------------------------------------
# Item 7: customer notes must not overclaim. The flow only tests the charger
# output, the port fuse and the port thermistor, so a note may never call the
# battery, motor or controller "safe" or "theek". Where it names them, it must
# say they were not tested and/or don't need replacing.
# ---------------------------------------------------------------------------

UNTESTED_PARTS = re.compile(r"\b(battery|motor|controller)\b", re.IGNORECASE)
SAFE_WORD = re.compile(r"\b(safe|surakshit)\b", re.IGNORECASE)
THEEK_WORD = re.compile(r"\btheek\b", re.IGNORECASE)
HEDGES = ("test nahi", "badalne ki zaroorat nahi")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?;।]", text) if s.strip()]


def note_overclaims(text: str) -> list[str]:
    """Every rule the note breaks (empty list means the note is fine)."""
    problems = []
    if SAFE_WORD.search(text):
        problems.append(f"says 'safe': {text!r}")
    for sentence in _sentences(text):
        if not UNTESTED_PARTS.search(sentence):
            continue
        if THEEK_WORD.search(sentence):
            problems.append(f"calls an untested part 'theek': {sentence!r}")
        if not any(h in sentence.lower() for h in HEDGES):
            problems.append(f"names an untested part without 'test nahi'/'badalne ki zaroorat nahi': {sentence!r}")
    return problems


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_1f_customer_note_does_not_overclaim(diagnosis):
    text = TREE["diagnoses"][diagnosis]["customer"]
    assert note_overclaims(text) == []


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_1f_customer_note_never_says_safe(diagnosis):
    assert not re.search(r"\bsafe\b", TREE["diagnoses"][diagnosis]["customer"], re.IGNORECASE)


def test_1f_overclaim_checker_catches_the_old_wording():
    # Guards the checker itself: each pre-1F note must be flagged.
    for old in (
        "Namaste. Aapke scooter ki battery aur motor bilkul theek hain. Sirf charger kharab hai.",
        "Namaste. Aapke scooter ki battery aur controller safe hain.",
        "Namaste. Aapke scooter ki main battery aur controller bilkul safe hain.",
        "Battery aur controller SAFE hain.",
        "Battery theek hai.",
    ):
        assert note_overclaims(old), old


def test_1f_overclaim_checker_allows_tested_parts_and_hedged_untested_parts():
    # "theek" about parts that WERE tested (charger, charging point) is allowed, as in escalate_bms.
    assert note_overclaims(
        "Namaste. Humne aapke scooter ke charger aur charging point ki jaanch ki, woh theek hain."
    ) == []
    assert note_overclaims(
        "Battery aur controller humne test nahi kiye, unhe badalne ki zaroorat nahi. Problem theek ho jayegi."
    ) == []
    assert note_overclaims("Unsafe kuch nahi.") == []  # word-level: "unsafe" is not "safe"


def test_1f_thermistor_flow_end_to_end_note_does_not_overclaim():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # "haan" confirms the 48 V class
    run(e, sid, "56.2 volt", "haan")      # charger OK
    run(e, sid, "0.2 ohm", "haan")        # fuse OK
    r = run(e, sid, "open hai", "haan")   # thermistor open -> harness fault
    assert r["diagnosis"] == "port_thermistor_harness"
    r = e.turn(sid, "customer ke liye note bana do")
    text = r["customer_note"]["text"]
    assert text == TREE["diagnoses"]["port_thermistor_harness"]["customer"]
    assert note_overclaims(text) == []
    assert not re.search(r"\bsafe\b", text, re.IGNORECASE)
    assert "wiring" in text.lower()  # still names the actual fault
    assert len(r["customer_note"]["trace"]) == 3
