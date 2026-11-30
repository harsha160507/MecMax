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


# ---- Reviewer false positives after 38c28b8: a repeat word next to an answer is the answer ----
S2 = S1 + ["56.2 volt", "haan"]                  # fuse step
FLOWS = {"SAF2": SAF2, "S1": S1, "S2": S2, "CR1": CR1, "SOP": SOP}


def outcome(flow, text):
    e, s = drive(FLOWS[flow])
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, text)
    x = e.sessions[s.id]
    kinds = [k["kind"] for k in x.log[n:] if k["kind"] not in ("heard", "said", "repeat_requested")]
    return (r["say"], r["state"], r["step_id"], r["citation"], x.pending_value, x.vehicle_class, x.safety_index,
            kinds), e, s


def assert_same_as(flow, text, plain):
    got, _, _ = outcome(flow, text)
    want, _, _ = outcome(flow, plain)
    assert got == want, f"{text!r} -> {got[0]!r}, expected as {plain!r} -> {want[0]!r}"


@pytest.mark.parametrize("text", ["phir se OL aa raha hai", "phir se open aa raha", "fir se open",
                                  "phir se beep nahi", "kya kaha? open hai"])
def test_p1_open_reading_after_repeat_word(text):  # P1, fuse step
    got, _, _ = outcome("S2", text)
    assert got[0] == "Aapne open circuit bola. Sahi hai?", got[0]
    assert got[1] == "CONFIRM_READING" and got[4] == float("inf")


@pytest.mark.parametrize("text,plain", [("phir se chhappan dashamlav do volt", "chhappan dashamlav do volt"),
                                        ("phir se das point do volt", "das point do volt")])
def test_p2_number_words_after_repeat_word(text, plain):  # P2, charger step
    want = {"chhappan dashamlav do volt": READBACK, "das point do volt": "Aapne 10.2 volt bola. Sahi hai?"}[plain]
    got, _, _ = outcome("S1", text)
    assert got[0] == want, got[0]
    assert_same_as("S1", text, plain)


@pytest.mark.parametrize("text", ["nahi, dobara bolo", "galat, phir se leta hoon"])
def test_p3_no_at_reading_readback_rejects(text):  # P3, most important: a "nahi" must never keep the reading
    got, e, s = outcome("CR1", text)
    assert got[0] == "Theek hai, reading dobara bolo." and got[4] is None, got[0]
    r = e.turn(s.id, "haan")
    assert not e.sessions[s.id].trace and r["step_id"] == "s1_charger", r["say"]
    assert not any(x["kind"] == "reading_confirmed" for x in e.sessions[s.id].log)


@pytest.mark.parametrize("text,plain", [("nahi, phir se", "nahi"),
                                        ("phir se nahi, saath volt hai", "nahi, saath volt hai")])
def test_p3_no_at_class_readback(text, plain):
    assert_same_as("SOP", text, plain)


def test_p3_class_saath_volt_reads_back_60():
    got, _, _ = outcome("SOP", "phir se nahi, saath volt hai")
    assert got[0] == "Aapne 60 volt scooter bola. Sahi hai?", got[0]


def test_p4_phir_se_nahi_at_checklist():
    got, e, _ = outcome("SAF2", "phir se nahi")
    # changed by Phase T3 (user request): a no now gets the item's safety instruction, not the "Jab tak" line.
    item = e.tree["safety_checklist"][1]
    assert got[0] == f"{item['if_no']} Tab tak aage ke steps nahi bataunga. {item['say']}", got[0]
    assert "safety_not_confirmed" in got[7], got
    assert_same_as("SAF2", "phir se nahi", "nahi")


def test_p5_question_after_repeat_word():
    got, _, _ = outcome("S1", "kya bola? charger ka output kitna")
    assert got[3] == "DS-1 Manual §3.1, Charger output check" and "54.0 to 58.8 V DC" in got[0], got[0]
    assert_same_as("S1", "kya bola? charger ka output kitna", "charger ka output kitna")


# guard: "samjha nahi" is not a no answer, it asks for a repeat
@pytest.mark.parametrize("text", ["samjha nahi, phir se", "nahi samjha, phir se bolo"])
@pytest.mark.parametrize("flow", ["SAF2", "S1", "SOP", "CR1"])
def test_guard_samjha_nahi_still_repeats(flow, text):
    e, s = drive(FLOWS[flow])
    prompt = {"SAF2": checklist_prompt(e, 1), "S1": e.steps["s1_charger"]["say"],
              "SOP": e._class_readback(e.sessions[s.id]), "CR1": READBACK}[flow]
    before = take(e, s)
    r = e.turn(s.id, text)
    assert_repeated(e, s, before, r, prompt)
