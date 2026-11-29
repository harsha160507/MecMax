"""Phase R2 fix 1: a question never confirms a pending reading, a vehicle-class read-back or an SOP checklist item.

Spec: any line with "?" or a question word (QUESTION_WORDS plus kya, kyun/kyon, kaise, kaun, kaunsa, kahan, kab,
क्या, क्यों, कैसे, कौन, कहाँ/कहां, कब) is a question, not a yes. Plain "haan", "haan sahi hai", "हाँ", "theek hai",
"haan key off hai" ... with no question still confirm exactly as before.

Echo guard note: some inputs are a contiguous run of the last prompt ("sahi hai?" after "...Sahi hai?",
"kya key off hai?" after "...ignition key off hai?") and are swallowed as an echo today. Swallowed is still
"not confirmed", so those cases (ECHOISH) assert only that nothing was confirmed, not the exact reply.
"""
import re

import pytest

from test_phase_r_b import S1, S2, SAF, SOP, drive

CR1 = S1 + ["56.2 volt"]
CR2 = S2 + ["0.2 ohm"]
RB = {"CR1": "Aapne 56.2 volt bola. Sahi hai?", "CR2": "Aapne 0.2 ohm bola. Sahi hai?"}
BASE = {"CR1": CR1, "CR2": CR2}
PENDING = {"CR1": 56.2, "CR2": 0.2}
STEP = {"CR1": "s1_charger", "CR2": "s2_fuse"}
CLASS_RB = "Aapne 48 volt scooter bola. Sahi hai?"
ECHOISH = {"sahi hai?", "सही है?", "kya key off hai?", "key off hai na?", "gloves pehne hain kya?"}

READBACK_QUESTIONS = ["kya sahi hai?", "thik hai na? fuse kitna", "sahi fuse value kitna hona chahiye", "sahi hai?",
                      "haan kya?", "theek hai kya", "क्या सही है?", "सही है?", "haan sahi hai na?",
                      "kyun sahi hai", "kaise sahi hai", "haan kab?", "हाँ क्या?"]


def kinds(e, s, kind):
    return [x for x in e.sessions[s.id].log if x["kind"] == kind]


def confirmed(e, s, step):
    """reading_confirmed entries for this step only (CR2 already has the charger step's confirmation)."""
    return [x for x in kinds(e, s, "reading_confirmed") if x["step"] == step]


def nums(text):
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def allowed_numbers(e, readback):
    out = nums(readback)
    for sp in e.corpus.specs.values():
        out |= nums(sp["text"])
    return out


# ---- 1. CONFIRM_READING ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("where", ["CR1", "CR2"])
@pytest.mark.parametrize("q", READBACK_QUESTIONS)
def test_question_at_readback_does_not_confirm(where, q):
    e, s = drive(BASE[where])
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_READING" and sess.pending_value == PENDING[where]
    r = e.turn(s.id, q)
    assert not confirmed(e, s, STEP[where]), f"question {q!r} CONFIRMED the reading: {r['say']!r}"
    assert sess.state == "CONFIRM_READING", f"{q!r} -> {sess.state}: {r['say']!r}"
    assert sess.pending_value == PENDING[where], f"{q!r} dropped the pending reading: {r['say']!r}"
    assert sess.step_id == STEP[where]
    assert r["say"].endswith(RB[where]), f"{q!r}: reply does not end with the read-back: {r['say']!r}"
    if q not in ECHOISH:
        extra = nums(r["say"]) - allowed_numbers(e, RB[where])
        assert not extra, f"{q!r}: uncited numbers {extra} in {r['say']!r}"
    # A following plain "haan" confirms the original reading.
    r = e.turn(s.id, "haan")
    conf = confirmed(e, s, STEP[where])
    assert len(conf) == 1 and conf[0]["step"] == STEP[where], r["say"]
    assert sess.trace[-1]["reading"].startswith(str(PENDING[where])), sess.trace


def test_spec_named_in_question_gets_only_its_cited_text():
    e, s = drive(CR1)
    r = e.turn(s.id, "thik hai na? fuse kitna")
    fuse = e.corpus.specs["port_fuse_ohm"]
    assert not kinds(e, s, "reading_confirmed"), r["say"]
    assert r["say"].endswith(RB["CR1"]), r["say"]
    if r["citation"]:
        assert r["citation"] == fuse["citation"] and fuse["text"] in r["say"], r["say"]
    assert nums(r["say"]) <= nums(fuse["text"]) | nums(RB["CR1"]), r["say"]


# ---- 2. SAFETY checklist --------------------------------------------------------------------------------------
SAFETY_CASES = [
    (SAF, 0, "kya key off hai?"),
    (SAF, 0, "haan key off hai?"),
    (SAF, 0, "key off hai na?"),
    (SAF, 0, "theek hai kya"),
    (SAF, 0, "क्या चाबी बंद है?"),
    (SAF, 0, "haan kya?"),
    (SAF + ["haan key off hai"], 1, "kya MCB nikal diya?"),
    (SAF + ["haan key off hai"], 1, "MCB nikal diya kya?"),
    (SAF + ["haan key off hai"], 1, "haan nikal diya?"),
    (SAF + ["haan key off hai", "haan MCB nikal diya"], 2, "gloves pehne hain kya?"),
    (SAF + ["haan key off hai", "haan MCB nikal diya"], 2, "kaunse gloves pehne?"),
]
SAFETY_YES = {0: "haan key off hai", 1: "haan MCB nikal diya", 2: "haan gloves pehne hain"}


@pytest.mark.parametrize("steps,idx,q", SAFETY_CASES)
def test_question_does_not_confirm_safety_item(steps, idx, q):
    e, s = drive(steps)
    sess = e.sessions[s.id]
    assert sess.state == "SAFETY" and sess.safety_index == idx
    before = len(kinds(e, s, "safety_confirmed"))
    r = e.turn(s.id, q)
    assert len(kinds(e, s, "safety_confirmed")) == before, f"question {q!r} CONFIRMED a checklist item: {r['say']!r}"
    assert sess.safety_index == idx and sess.state == "SAFETY", f"{q!r}: {r['say']!r}"
    if q not in ECHOISH:
        item = e.tree["safety_checklist"][idx]
        assert r["say"].endswith(item["say"]), f"{q!r}: item prompt not repeated: {r['say']!r}"
    r = e.turn(s.id, SAFETY_YES[idx])
    assert len(kinds(e, s, "safety_confirmed")) == before + 1 and sess.safety_index == idx + 1, r["say"]


# ---- 3. CONFIRM_CLASS -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("q", ["sahi hai?", "kya sahi hai", "haan kya?", "kya ye sahi hai?", "theek hai kya",
                               "क्या सही है?", "haan, kaunsa scooter?"])
def test_question_does_not_confirm_class(q):
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class
    cls = sess.vehicle_class
    r = e.turn(s.id, q)
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), \
        f"question {q!r} CONFIRMED the vehicle class: {r['say']!r}"
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == cls, f"{q!r} -> {sess.state}: {r['say']!r}"
    if q not in ECHOISH:
        assert r["say"].endswith(CLASS_RB), r["say"]
    r = e.turn(s.id, "haan")
    assert sess.class_confirmed and kinds(e, s, "vehicle_class_confirmed"), r["say"]
    assert sess.state == "AWAIT_READING" and sess.step_id == "s1_charger", r["say"]


# ---- 4. Regression guards (pass before and after) -------------------------------------------------------------
# Bare "sahi hai" is left out: it is a 2-token run of "...Sahi hai?" and the echo guard swallows it today.
@pytest.mark.parametrize("where", ["CR1", "CR2"])
@pytest.mark.parametrize("yes", ["haan", "haan sahi hai", "हाँ", "हाँ सही है", "theek hai", "ok", "sahi hai bhai",
                                 "haan ji bilkul"])
def test_plain_yes_confirms_reading(where, yes):
    e, s = drive(BASE[where])
    r = e.turn(s.id, yes)
    conf = confirmed(e, s, STEP[where])
    assert len(conf) == 1 and conf[0]["step"] == STEP[where], f"{yes!r} did not confirm: {r['say']!r}"
    assert e.sessions[s.id].state == "AWAIT_READING"


def test_nahi_drops_reading():
    e, s = drive(CR1)
    r = e.turn(s.id, "nahi")
    assert r["say"] == "Theek hai, reading dobara bolo.", r["say"]
    assert e.sessions[s.id].pending_value is None and e.sessions[s.id].state == "AWAIT_READING"
    assert not kinds(e, s, "reading_confirmed")


@pytest.mark.parametrize("steps,yes", [(SAF, "haan key off hai"), (SAF, "हाँ, चाबी बंद है"), (SAF, "theek hai"),
                                       (SAF + ["haan key off hai"], "haan MCB nikal diya")])
def test_plain_yes_confirms_safety_item(steps, yes):
    e, s = drive(steps)
    idx = e.sessions[s.id].safety_index
    e.turn(s.id, yes)
    assert e.sessions[s.id].safety_index == idx + 1 and len(kinds(e, s, "safety_confirmed")) == idx + 1


@pytest.mark.parametrize("yes", ["haan", "हाँ", "haan sahi hai", "theek hai"])
def test_plain_yes_confirms_class(yes):
    e, s = drive(SOP)
    r = e.turn(s.id, yes)
    assert e.sessions[s.id].class_confirmed and r["state"] == "AWAIT_READING", r["say"]


def test_spec_question_at_readback_still_answered_and_kept():
    e, s = drive(CR1)
    fuse = e.corpus.specs["port_fuse_ohm"]
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"] == f"{fuse['text']} {RB['CR1']}", r["say"]
    assert e.sessions[s.id].pending_value == 56.2 and r["state"] == "CONFIRM_READING"
    assert not kinds(e, s, "reading_confirmed")


# ---- 5. Review follow-up --------------------------------------------------------------------------------------
def test_question_naming_other_class_switches_class_readback():
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    r = e.turn(s.id, "60 volt hai kya?")
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), r["say"]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class != "48V" and "60 volt" in r["say"], r["say"]
    assert r["say"].endswith("Sahi hai?") and not r["say"].endswith(CLASS_RB), r["say"]


def test_question_naming_unsupported_class_refuses():
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    r = e.turn(s.id, "72 volt hai kya?")
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), r["say"]
    assert sess.state == "ASK_CLASS" and sess.vehicle_class is None and r["refused"], r["say"]


@pytest.mark.parametrize("q", ["haan range mein hai", "haan spec ke andar hai", "haan rating sahi hai"])
def test_yes_led_spec_noun_reasks_readback(q):
    e, s = drive(CR1)
    sess = e.sessions[s.id]
    r = e.turn(s.id, q)
    assert not kinds(e, s, "reading_confirmed"), r["say"]
    assert not r["refused"] and r["say"] == RB["CR1"], r["say"]
    assert sess.state == "CONFIRM_READING" and sess.pending_value == 56.2


def test_yes_led_real_spec_question_still_refused():
    e, s = drive(CR1)
    r = e.turn(s.id, "haan, aftermarket controller ka torque kitna?")
    assert r["refused"] and r["say"].endswith(RB["CR1"]), r["say"]
    assert not kinds(e, s, "reading_confirmed") and e.sessions[s.id].pending_value == 56.2


@pytest.mark.parametrize("q,switch", [("haan, 60 volt?", True), ("haan 60 volt hai kya?", True),
                                      ("haan kya 60 volt?", True), ("theek hai, 60 volt kya?", True),
                                      ("sahi hai, 60 volt?", True), ("haan 72 volt?", False),
                                      ("haan kya 72 volt?", False)])
def test_yes_led_question_naming_other_class_never_confirms(q, switch):
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    r = e.turn(s.id, q)
    assert not sess.class_confirmed and not kinds(e, s, "vehicle_class_confirmed"), r["say"]
    if switch:
        assert sess.state == "CONFIRM_CLASS" and r["say"] == "Aapne 60 volt scooter bola. Sahi hai?", r["say"]
    else:
        assert sess.state == "ASK_CLASS" and sess.vehicle_class is None and r["refused"], r["say"]


@pytest.mark.parametrize("yes", ["haan", "haan sahi hai"])
def test_plain_yes_still_confirms_class_after_guard(yes):
    e, s = drive(SOP)
    r = e.turn(s.id, yes)
    assert e.sessions[s.id].class_confirmed and r["state"] == "AWAIT_READING", r["say"]
