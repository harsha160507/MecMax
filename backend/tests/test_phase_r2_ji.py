"""Phase R2 fix 2: "haanji" and its spellings are a yes; bare "ji" / "जी" is not.

Spec: haanji, haanjee, haan ji, ha ji, जी हाँ, जी हां, हाँजी, हांजी confirm an SOP checklist item, the vehicle-class
read-back and a reading read-back, exactly like "haan". Bare "ji" / "जी" alone is NOT a yes (it echoes the
read-back tail). Any no word still blocks a yes ("haanji nahi", "जी नहीं", "nahi ji", "haanji, abhi nahi").
Phase R2 fix 1 stays: a "?" or a question word makes the line a question, never a yes ("haanji kya?").
"ji"/"jee" inside another word ("jeep", "jiska") is not a yes either.
"""
import pytest

from test_phase_r_b import S1, SAF, SOP, drive

CR = S1 + ["56.2 volt"]                       # reading read-back on the charger step
RB = "Aapne 56.2 volt bola. Sahi hai?"
REDO = "Theek hai, reading dobara bolo."
SAF1 = SAF + ["haan key off hai"]               # checklist item 1 (MCB)

JI_YES = ["haanji", "haanjee", "haan ji", "ha ji", "जी हाँ", "जी हां", "हाँजी", "हांजी"]
NOT_YES = ["ji", "जी", "ji?", "haanji kya?", "हाँजी?"]
NO_BLOCKS = ["haanji nahi", "जी नहीं", "nahi ji", "haanji, abhi nahi"]
INSIDE_WORDS = ["jeep", "jiska", "jeep hai", "jiska hai"]
REGRESSION_YES = ["haan", "हाँ", "haan sahi hai"]


def kinds(e, s, kind):
    return [x for x in e.sessions[s.id].log if x["kind"] == kind]


def at_safety(steps, idx):
    e, s = drive(steps)
    sess = e.sessions[s.id]
    assert sess.state == "SAFETY" and sess.safety_index == idx
    return e, s, sess


def at_class():
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class and not sess.class_confirmed
    return e, s, sess


def at_reading():
    e, s = drive(CR)
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_READING" and sess.pending_value == 56.2 and sess.step_id == "s1_charger"
    return e, s, sess


# ---- 1. yes forms confirm ---------------------------------------------------------------------------------------
SAFETY_YES = [(SAF, 0, w) for w in JI_YES + REGRESSION_YES] + [
    (SAF, 0, "haanji, key off hai"),
    (SAF1, 1, "हाँजी, MCB निकाल दिया"),
    (SAF1, 1, "haanji MCB nikal diya"),
]


@pytest.mark.parametrize("steps,idx,yes", SAFETY_YES)
def test_ji_yes_confirms_safety_item(steps, idx, yes):
    e, s, sess = at_safety(steps, idx)
    before = len(kinds(e, s, "safety_confirmed"))
    r = e.turn(s.id, yes)
    assert len(kinds(e, s, "safety_confirmed")) == before + 1, f"{yes!r} did not confirm item {idx}: {r['say']!r}"
    assert sess.safety_index == idx + 1, f"{yes!r}: safety_index {sess.safety_index}: {r['say']!r}"


@pytest.mark.parametrize("yes", JI_YES + REGRESSION_YES)
def test_ji_yes_confirms_class(yes):
    e, s, sess = at_class()
    r = e.turn(s.id, yes)
    assert sess.class_confirmed and kinds(e, s, "vehicle_class_confirmed"), \
        f"{yes!r} did not confirm the class: {r['say']!r}"
    assert sess.state == "AWAIT_READING" and sess.step_id == "s1_charger", f"{yes!r}: {sess.state}: {r['say']!r}"


@pytest.mark.parametrize("yes", JI_YES + REGRESSION_YES + ["haanji sahi hai"])
def test_ji_yes_confirms_reading(yes):
    e, s, sess = at_reading()
    r = e.turn(s.id, yes)
    conf = [x for x in kinds(e, s, "reading_confirmed") if x["step"] == "s1_charger"]
    assert len(conf) == 1, f"{yes!r} did not confirm the 56.2 V reading: {r['say']!r}"
    assert sess.state == "AWAIT_READING" and sess.step_id == "s2_fuse", f"{yes!r}: {sess.step_id}: {r['say']!r}"
    assert sess.pending_value is None


# ---- 2. bare ji / questions are not a yes -----------------------------------------------------------------------
@pytest.mark.parametrize("w", NOT_YES + INSIDE_WORDS)
def test_not_yes_at_safety(w):
    e, s, sess = at_safety(SAF, 0)
    r = e.turn(s.id, w)
    assert not kinds(e, s, "safety_confirmed"), f"{w!r} CONFIRMED a checklist item: {r['say']!r}"
    assert sess.safety_index == 0 and sess.state == "SAFETY", f"{w!r}: {r['say']!r}"


@pytest.mark.parametrize("w", NOT_YES + INSIDE_WORDS)
def test_not_yes_at_class(w):
    e, s, sess = at_class()
    r = e.turn(s.id, w)
    # Only "not confirmed" is asserted: a non-yes may clear the class (ASK_CLASS) or re-ask the read-back.
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), \
        f"{w!r} CONFIRMED the class: {r['say']!r}"


@pytest.mark.parametrize("w", NOT_YES + INSIDE_WORDS)
def test_not_yes_at_reading(w):
    e, s, sess = at_reading()
    r = e.turn(s.id, w)
    # Only "not confirmed" is asserted: bare "ji"/"जी" may be swallowed by the echo guard, re-ask the read-back
    # or drop the reading (today it drops it with "Theek hai, reading dobara bolo.").
    assert not kinds(e, s, "reading_confirmed") or all(x["step"] != "s1_charger"
                                                       for x in kinds(e, s, "reading_confirmed")), \
        f"{w!r} CONFIRMED the reading: {r['say']!r}"
    assert sess.step_id == "s1_charger", f"{w!r} moved on to {sess.step_id}: {r['say']!r}"


@pytest.mark.parametrize("q", ["ji?", "haanji kya?", "हाँजी?"])
def test_ji_question_keeps_reading_pending(q):
    """A question at the read-back keeps the reading pending (Phase R2 fix 1), haanji or not."""
    e, s, sess = at_reading()
    r = e.turn(s.id, q)
    assert sess.state == "CONFIRM_READING" and sess.pending_value == 56.2, f"{q!r} -> {sess.state}: {r['say']!r}"
    assert r["say"].endswith(RB), r["say"]


# ---- 3. a no word blocks a yes ------------------------------------------------------------------------------------
@pytest.mark.parametrize("w", NO_BLOCKS + ["nahi"])
def test_no_blocks_safety(w):
    e, s, sess = at_safety(SAF, 0)
    r = e.turn(s.id, w)
    assert not kinds(e, s, "safety_confirmed") and sess.safety_index == 0, f"{w!r} CONFIRMED: {r['say']!r}"


@pytest.mark.parametrize("w", NO_BLOCKS + ["nahi"])
def test_no_blocks_class(w):
    e, s, sess = at_class()
    r = e.turn(s.id, w)
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), f"{w!r} CONFIRMED: {r['say']!r}"


@pytest.mark.parametrize("w", NO_BLOCKS + ["nahi"])
def test_no_blocks_reading_and_drops_it(w):
    e, s, sess = at_reading()
    r = e.turn(s.id, w)
    assert not kinds(e, s, "reading_confirmed"), f"{w!r} CONFIRMED the reading: {r['say']!r}"
    assert sess.state == "AWAIT_READING" and sess.pending_value is None and sess.step_id == "s1_charger", \
        f"{w!r}: {sess.state} pending={sess.pending_value}: {r['say']!r}"
    assert r["say"].startswith(REDO), r["say"]
