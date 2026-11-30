"""Phase R, cause d2: an out-of-scope topic change mid-flow gets a scope reply, not "Reading samajh nahi aayi".

Mecmax only covers EV scooter charging. A petrol bike, engine oil, a car AC or the weather mid-job gets a short
reply that says so (same meaning as the INTAKE out-of-scope sentence, so it contains "sirf EV scooter"), then the
current prompt again. Nothing changes: state, step, SOP checklist position and pending reading stay as they are,
nothing is recorded as a reading, and the turn is logged as "out_of_scope". A motorcycle / petrol bike is out of
scope, so "motorcycle ka voltage kitna" must never get the §3.1 scooter charger spec.
During the SOP checklist the checklist reply still wins (out-of-scope never skips or answers around safety).
"""
import re

import pytest

from app.engine import Engine

SAF = ["48 volt scooter charge nahi ho raha"]
SOP = SAF + ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
S1 = SOP + ["haan"]                      # charger step
CR1 = S1 + ["56.2 volt"]                 # read-back of 56.2 V
S2 = CR1 + ["haan"]                      # fuse step
S3 = S2 + ["0.2 ohm", "haan"]            # thermistor step
STEPS = {"s1_charger": S1, "s2_fuse": S2, "s3_thermistor": S3}

INTAKE_OOS = ("Abhi main sirf EV scooter charging problem ke liye trained hoon. "
              "Batao, kya scooter charge nahi ho raha?")
SCOPE_KEY = "sirf ev scooter"  # stable phrase: the scope reply reuses the INTAKE sentence's meaning
READBACK = "Aapne 56.2 volt bola. Sahi hai?"

X8 = "accha bhai, petrol bike ka engine oil kaunsa daalu?"
VARIANTS = [
    X8,
    "aaj mausam kaisa hai",
    "petrol bike start nahi ho rahi",
    "car ka AC kharab hai",
    "engine oil kaunsa daalna hai",
    "पेट्रोल बाइक का इंजन ऑयल कौनसा डालूँ",
    "motorcycle ka voltage kitna",
]


def drive(steps):
    e = Engine()
    s = e.new_session()
    for t in steps:
        e.turn(s.id, t)
    return e, s


def corpus_numbers(e):
    nums = set()
    for spec in e.corpus.specs.values():
        for n in re.findall(r"\d+(?:\.\d+)?", spec["text"]):
            nums.add(n)
            if n.endswith(".0"):
                nums.add(n[:-2])
    return nums


def assert_scope_reply(e, s, r, prompt, n_log_before):
    say = r["say"]
    assert not say.startswith("Reading samajh nahi aayi"), say
    assert not say.startswith("Theek hai, reading dobara bolo"), say
    assert SCOPE_KEY in say.lower(), f"no scope sentence: {say!r}"
    assert say.endswith(prompt), f"current prompt not repeated at the end: {say!r}"
    head = say[: -len(prompt)]
    assert head.strip(), "no scope sentence before the prompt"
    assert r["citation"] is None, f"cited {r['citation']!r}"
    for spec in e.corpus.specs.values():
        assert spec["text"] not in say, f"spoke {spec['id']}: {say!r}"
    assert not set(re.findall(r"\d+(?:\.\d+)?", head)) & corpus_numbers(e), f"spec digits: {say!r}"
    assert r["notice"] not in ("rejected",)
    new = e.sessions[s.id].log[n_log_before:]
    assert any(x["kind"] == "out_of_scope" for x in new), [x["kind"] for x in new]
    assert not any(x["kind"] in ("reading_confirmed", "reading_rejected") for x in new)


# ---- X8 and variants at the reading steps ------------------------------------
@pytest.mark.parametrize("step_id", list(STEPS))
@pytest.mark.parametrize("q", VARIANTS)
def test_out_of_scope_at_step(step_id, q):
    e, s = drive(STEPS[step_id])
    sess = e.sessions[s.id]
    n = len(sess.log)
    r = e.turn(s.id, q)
    assert_scope_reply(e, s, r, e.steps[step_id]["say"], n)
    sess = e.sessions[s.id]
    assert r["state"] == sess.state == "AWAIT_READING"
    assert sess.step_id == r["step_id"] == step_id
    assert sess.pending_value is None
    assert r["awaiting"] == "reading"


def test_x8_at_charger_step_then_reading_still_works():
    e, s = drive(S1)
    e.turn(s.id, X8)
    r = e.turn(s.id, "56.2 volt")
    assert r["say"] == READBACK


@pytest.mark.parametrize("step_id", list(STEPS))
def test_motorcycle_voltage_never_gets_charger_spec(step_id):
    e, s = drive(STEPS[step_id])
    r = e.turn(s.id, "motorcycle ka voltage kitna")
    assert r["citation"] is None, r["say"]
    assert "54.0 to 58.8 V DC" not in r["say"] and "58.8" not in r["say"], r["say"]


# ---- at a reading read-back: the pending reading is kept --------------------
@pytest.mark.parametrize("q", VARIANTS)
def test_out_of_scope_at_readback_keeps_pending(q):
    e, s = drive(CR1)
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, q)
    assert_scope_reply(e, s, r, READBACK, n)
    sess = e.sessions[s.id]
    assert r["state"] == sess.state == "CONFIRM_READING"
    assert sess.step_id == "s1_charger" and sess.pending_value == 56.2
    assert r["awaiting"] == "yes_no"
    r = e.turn(s.id, "haan")  # the kept read-back can still be confirmed
    assert r["say"].startswith("56.2 volt spec ke andar hai."), r["say"]
    assert e.sessions[s.id].step_id == "s2_fuse"


# ---- guards: INTAKE and the SOP checklist are unchanged ----------------------
@pytest.mark.parametrize("q", VARIANTS[:-1])
def test_guard_intake_out_of_scope_unchanged(q):
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, q)
    assert r["say"] == INTAKE_OOS and r["state"] == "INTAKE"


def test_guard_intake_motorcycle_question_speaks_no_spec():
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, "motorcycle ka voltage kitna")
    assert r["state"] == "INTAKE" and r["citation"] is None
    assert not set(re.findall(r"\d+(?:\.\d+)?", r["say"])) & corpus_numbers(e) - {"48", "60"}, r["say"]


@pytest.mark.parametrize("pre", [SAF, SAF + ["haan"], SAF + ["haan", "haan"]])
@pytest.mark.parametrize("q", VARIANTS)
def test_guard_checklist_wins_during_sop(pre, q):
    e, s = drive(pre)
    idx = e.sessions[s.id].safety_index
    item = e.tree["safety_checklist"][idx]["say"]
    r = e.turn(s.id, q)
    sess = e.sessions[s.id]
    assert r["state"] == sess.state == "SAFETY" and sess.safety_index == idx
    assert r["locked"] is True and r["citation"] is None and r["awaiting"] == "yes_no"
    if_no = e.tree["safety_checklist"][idx]["if_no"]
    if q == "motorcycle ka voltage kitna":  # a question while locked gets the lock reply
        assert r["say"] == "Diagnostic steps abhi locked hain. Pehle safety. " + item
    # changed by Phase T3 (user request): was the one "Jab tak ye confirm nahi hota, ..." line for every reply.
    # A no gets the item's safety instruction, a question the instruction after a checklist lead, anything else
    # a "haan ya nahi" re-ask; each ends with the same checklist item.
    elif q == "petrol bike start nahi ho rahi":
        assert r["say"] == f"{if_no} Tab tak aage ke steps nahi bataunga. {item}"
    elif q in ("aaj mausam kaisa hai", "car ka AC kharab hai"):
        assert r["say"] == "Main samjha nahi. Sirf haan ya nahi bolo. " + item
    else:
        assert r["say"] == f"Ye SOP safety checklist ka step hai. {if_no} {item}"
    r = e.turn(s.id, "haan")  # checklist carries on from the same item
    assert e.sessions[s.id].safety_index == idx + 1


# ---- guards: the rest of the flow --------------------------------------------
def test_guard_real_readings():
    e, s = drive(S1)
    assert e.turn(s.id, "56.2 volt")["say"] == READBACK
    e, s = drive(S2)
    r = e.turn(s.id, "OL")
    assert r["state"] == "CONFIRM_READING" and r["say"].endswith("Sahi hai?"), r["say"]


def test_guard_scooter_charger_question_gets_31():
    e, s = drive(S1)
    r = e.turn(s.id, "scooter ka charger output kitna")
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check" and "54.0 to 58.8 V DC" in r["say"]


def test_guard_part_question_refused():
    e, s = drive(S1)
    r = e.turn(s.id, "controller ka voltage kitna hona chahiye?")
    assert r["say"].startswith("Controller ka koi cited number mere manual mein nahi hai.")
    assert r["refused"] and r["citation"] is None


def test_guard_aftermarket_torque_refused():
    e, s = drive(S1)
    r = e.turn(s.id, "aftermarket controller ka torque kitna hai?")
    assert r["refused"] and r["citation"] is None and r["state"] == "AWAIT_READING"


@pytest.mark.parametrize("steps,q", [(S1, "phir se bolo"), (CR1, "kya bola?")])
def test_guard_repeat_still_repeats(steps, q):
    e, s = drive(steps)
    r = e.turn(s.id, q)
    assert r["say"].startswith("Main phir se bolta hoon: ")
    if steps is CR1:
        assert r["say"].endswith(READBACK) and e.sessions[s.id].pending_value == 56.2


def test_guard_naya_job_resets():
    e, s = drive(S2)
    r = e.turn(s.id, "naya job")
    assert r["say"] == "Theek hai, naya job shuru. Problem batao." and r["state"] == "INTAKE"


# ---- Reviewer regressions after c1fb8e9: expected behaviour is the pre-d2 one (dde8904) ----
STEP1 = Engine().steps["s1_charger"]["say"]
NOT_READ = "Reading samajh nahi aayi. Sirf number aur unit bolo. " + STEP1


def kinds_after(e, s, n):
    return [x["kind"] for x in e.sessions[s.id].log[n:]]


def test_r1_class_readback_no_answer_is_a_rejection():
    e, s = drive(SOP)  # CONFIRM_CLASS, 48 V read back
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, "nahi, ye car nahi scooter hai")
    sess = e.sessions[s.id]
    assert r["say"] == "Theek hai. Scooter kitne volt ka hai: 48 volt ya 60 volt?", r["say"]
    assert sess.state == "ASK_CLASS" and sess.vehicle_class is None
    k = kinds_after(e, s, n)
    assert "vehicle_class_rejected" in k and "out_of_scope" not in k


@pytest.mark.parametrize("q", ["nahi, petrol nahi", "nahi, ye petrol gaadi nahi", "haan, petrol nahi EV hai",
                               "हाँ, पेट्रोल नहीं"])
def test_r1_reading_readback_answer_starting_yes_no_is_a_no(q):
    e, s = drive(CR1)
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, q)
    sess = e.sessions[s.id]
    assert r["say"] == "Theek hai, reading dobara bolo.", r["say"]
    assert sess.state == "AWAIT_READING" and sess.pending_value is None
    assert "out_of_scope" not in kinds_after(e, s, n)


def test_r2_in_scope_spec_question_naming_car_gets_31():
    e, s = drive(S1)
    r = e.turn(s.id, "charger ka output kitna hai, car wala nahi")
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check", r["say"]
    assert "54.0 to 58.8 V DC" in r["say"]


@pytest.mark.parametrize("q", ["scooter ka motor engine jaisa garam ho raha hai", "charger ka oil jaisa smell",
                               "car charger se charge kiya tha", "charger car battery se lagaya"])
def test_r3_in_scope_ev_line_is_not_out_of_scope(q):
    e, s = drive(S1)
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, q)
    assert r["say"] == NOT_READ, r["say"]
    assert "out_of_scope" not in kinds_after(e, s, n)


def test_r4_ask_class_electric_not_petrol():
    e, s = drive(["scooter charge nahi ho raha"] + SOP[1:])  # ASK_CLASS
    assert e.sessions[s.id].state == "ASK_CLASS"
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, "electric hai, petrol nahi")
    assert r["say"] == "Samajh nahi aaya. Scooter kitne volt ka hai: 48 volt ya 60 volt?", r["say"]
    assert r["state"] == "ASK_CLASS" and "out_of_scope" not in kinds_after(e, s, n)


def test_guard_roman_tel_is_out_of_scope():
    e, s = drive(S1)
    n = len(e.sessions[s.id].log)
    r = e.turn(s.id, "engine ka tel kaunsa")
    assert_scope_reply(e, s, r, STEP1, n)
