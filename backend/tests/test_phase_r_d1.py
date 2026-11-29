"""Phase R, cause d1: a repeat request ("phir se bolo", "kya bola?", "repeat karo") re-says the current prompt.

A repeat request is not an answer: it never confirms or rejects anything, never counts as a reading and never
logs a checklist item as not confirmed. State, checklist index, step and any pending reading stay as they were.
"""
import pytest

from app.engine import Engine

SAF = ["48 volt scooter charge nahi ho raha"]
SAF2 = SAF + ["haan key off hai"]                # checklist item 2 (MCB)
SOP = SAF + ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
S1 = SOP + ["haan"]                              # charger step
CR1 = S1 + ["56.2 volt"]                         # read-back of 56.2 volt pending

READBACK = "Aapne 56.2 volt bola. Sahi hai?"
CONFIRM_KINDS = {"safety_confirmed", "safety_not_confirmed", "reading_confirmed", "vehicle_class_confirmed",
                 "vehicle_class_rejected", "vehicle_class_cleared", "echo_ignored"}

VARIANTS = ["dobara bolo", "ek baar aur bolo", "samjha nahi, phir se", "फिर से बोलो", "क्या बोला?",
            "दोबारा बोलो", "phir se bolo", "repeat karo", "kya bola?"]


def drive(steps):
    e = Engine()
    s = e.new_session()
    for t in steps:
        e.turn(s.id, t)
    return e, s


def snapshot(e, s):
    x = e.sessions[s.id]
    return (x.state, x.safety_index, x.step_id, x.pending_value, x.vehicle_class, x.class_confirmed, len(x.trace))


def assert_repeated(e, s, before, r, prompt):
    sess = e.sessions[s.id]
    n_log = before[1]
    assert prompt in r["say"], f"prompt not re-said: {r['say']!r}"
    assert "Reading samajh nahi aayi" not in r["say"], r["say"]
    assert not r["say"].startswith("Jab tak ye confirm nahi hota"), r["say"]
    assert not r["say"].startswith("Ye meri apni awaaz"), f"treated as echo: {r['say']!r}"
    assert "possible nahi lagti" not in r["say"], r["say"]
    assert snapshot(e, s) == before[0], f"state changed: {before[0]} -> {snapshot(e, s)}"
    new_kinds = {x["kind"] for x in sess.log[n_log:]}
    assert not new_kinds & CONFIRM_KINDS, f"logged {new_kinds & CONFIRM_KINDS}"


def take(e, s):
    return snapshot(e, s), len(e.sessions[s.id].log)


def checklist_prompt(e, i):
    return e.tree["safety_checklist"][i]["say"]


# ---- Verifier inputs ---------------------------------------------------------
def test_s5_checklist_mcb_kya_bola_phir_se_bolo():
    e, s = drive(SAF2)
    before = take(e, s)
    r = e.turn(s.id, "kya bola? phir se bolo")
    assert_repeated(e, s, before, r, checklist_prompt(e, 1))
    assert r["state"] == "SAFETY" and e.sessions[s.id].safety_index == 1
    r = e.turn(s.id, "haan MCB nikal diya")  # the checklist carries on from item 2
    assert r["say"] == checklist_prompt(e, 2)


@pytest.mark.parametrize("text", ["repeat karo", "phir se bolo"])  # R5, X9
def test_r5_x9_charger_step_repeat(text):
    e, s = drive(S1)
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, e.steps["s1_charger"]["say"])
    assert r["state"] == "AWAIT_READING" and r["step_id"] == "s1_charger"
    r = e.turn(s.id, "56.2 volt")
    assert r["say"] == READBACK


def test_k1_readback_kya_bola_keeps_pending():
    e, s = drive(CR1)
    before = take(e, s)
    r = e.turn(s.id, "kya bola?")
    assert_repeated(e, s, before, r, READBACK)
    assert r["state"] == "CONFIRM_READING" and e.sessions[s.id].pending_value == 56.2
    r = e.turn(s.id, "haan")
    assert r["state"] == "AWAIT_READING" and r["step_id"] == "s2_fuse", r["say"]
    assert e.sessions[s.id].trace[-1]["reading"] == "56.2 volt"


# ---- natural variants at each prompt kind ------------------------------------
@pytest.mark.parametrize("text", VARIANTS)
def test_variant_at_checklist_item(text):
    e, s = drive(SAF2)
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, checklist_prompt(e, 1))


@pytest.mark.parametrize("text", VARIANTS)
def test_variant_at_reading_step(text):
    e, s = drive(S1)
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, e.steps["s1_charger"]["say"])


@pytest.mark.parametrize("text", VARIANTS)
def test_variant_at_class_readback(text):
    e, s = drive(SOP)
    assert e.sessions[s.id].state == "CONFIRM_CLASS"
    prompt = e._class_readback(e.sessions[s.id])
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, prompt)
    r = e.turn(s.id, "haan")
    assert r["step_id"] == "s1_charger" and r["state"] == "AWAIT_READING", r["say"]


@pytest.mark.parametrize("text", VARIANTS)
def test_variant_at_reading_readback(text):
    e, s = drive(CR1)
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, READBACK)
    r = e.turn(s.id, "haan")
    assert r["step_id"] == "s2_fuse", r["say"]


# ---- guards (pass before and after the fix) ----------------------------------
@pytest.mark.parametrize("text", VARIANTS + ["kya bola? phir se bolo"])
@pytest.mark.parametrize("flow", ["SAF2", "SOP", "CR1"])
def test_guard_repeat_never_confirms(flow, text):
    e, s = drive({"SAF2": SAF2, "SOP": SOP, "CR1": CR1}[flow])
    sess = e.sessions[s.id]
    n = len(sess.log)
    e.turn(s.id, text)
    sess = e.sessions[s.id]
    kinds = {x["kind"] for x in sess.log[n:]}
    assert not kinds & {"safety_confirmed", "reading_confirmed", "vehicle_class_confirmed"}, kinds
    assert sess.safety_index <= 4 and (flow != "SAF2" or sess.safety_index == 1)
    assert not sess.trace
    assert flow != "SOP" or not sess.class_confirmed


def test_guard_nahi_at_readback_drops_reading():
    e, s = drive(CR1)
    r = e.turn(s.id, "nahi")
    assert r["say"] == "Theek hai, reading dobara bolo." and e.sessions[s.id].pending_value is None
    assert r["state"] == "AWAIT_READING"


def test_guard_number_wins_over_repeat_word():
    e, s = drive(S1)
    r = e.turn(s.id, "reading dobara leta hoon, 56.2 volt")
    assert r["say"] == READBACK and e.sessions[s.id].pending_value == 56.2


def test_guard_out_of_scope_at_intake_refused():
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, "petrol bike ka engine oil kaunsa daalu?")
    assert r["state"] == "INTAKE" and "sirf EV scooter charging" in r["say"], r["say"]


def test_guard_aftermarket_torque_refused():
    e, s = drive(S1)
    r = e.turn(s.id, "aftermarket controller ka torque kitna hai?")
    assert r["refused"] and r["citation"] is None and r["state"] == "AWAIT_READING"


def test_guard_naya_job_resets():
    e, s = drive(CR1)
    r = e.turn(s.id, "naya job")
    assert r["say"] == "Theek hai, naya job shuru. Problem batao." and r["state"] == "INTAKE"
