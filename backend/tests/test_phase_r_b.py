"""Phase R, cause b: a question about another component must never get the charger (or fuse/thermistor) spec.

The DS-1 corpus has no cited entry for the controller, motor, BMS or battery, so each such question is a
refusal (notice "refused") that says there is no cited number, then repeats the current step. State, step
and pending reading are unchanged and nothing is recorded as a reading.
"""
import re

import pytest

from app.engine import SPEC_BEFORE_SOP, Engine

SAF = ["48 volt scooter charge nahi ho raha"]
SOP = SAF + ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
S1 = SOP + ["haan"]                      # charger step
S2 = S1 + ["56.2 volt", "haan"]          # fuse step
S3 = S2 + ["0.2 ohm", "haan"]            # thermistor step
S1_60 = ["60 volt scooter charge nahi ho raha"] + SOP[1:] + ["haan"]
STEPS = {"s1_charger": S1, "s2_fuse": S2, "s3_thermistor": S3}

QUESTIONS = [
    "controller ka voltage kitna hona chahiye?",  # R7
    "motor ka resistance kitna hona chahiye",
    "BMS ka voltage kitna hai",
    "battery ka voltage kitna hona chahiye",
    "battery pack ka volt kitna hona chahiye",
]  # the Devanagari variant is in test_phase_r_a3.py (needs Devanagari question words, cause a3)


def drive(steps):
    e = Engine()
    s = e.new_session()
    for t in steps:
        e.turn(s.id, t)
    return e, s


def corpus_numbers(e):
    """Every number written in a corpus spec text (54.0, 58.8, 1.0, 9.0, 11.0, 12.0, 14.4, 10, 25 ...)."""
    nums = set()
    for spec in e.corpus.specs.values():
        for n in re.findall(r"\d+(?:\.\d+)?", spec["text"]):
            nums.add(n)
            if n.endswith(".0"):
                nums.add(n[:-2])
    return nums


def assert_no_cited_number(e, s, r, step_id):
    sess = e.sessions[s.id]
    prompt = e.steps[step_id]["say"]
    assert r["refused"] is True and r["notice"] == "refused", r["say"]
    assert r["citation"] is None, f"cited a wrong entry: {r['citation']!r}"
    for spec in e.corpus.specs.values():
        assert spec["text"] not in r["say"], f"spoke {spec['id']}: {r['say']!r}"
    head = r["say"][: -len(prompt)] if r["say"].endswith(prompt) else r["say"]
    spoken_nums = set(re.findall(r"\d+(?:\.\d+)?", head))
    assert not spoken_nums & corpus_numbers(e), f"spec digits in reply: {r['say']!r}"
    assert r["say"].endswith(prompt), f"current step not repeated: {r['say']!r}"
    assert head.strip(), "no refusal sentence before the step"
    assert r["state"] == "AWAIT_READING" and sess.step_id == step_id and r["step_id"] == step_id
    assert sess.pending_value is None
    assert not any(x["kind"] == "reading_confirmed" and x["step"] == step_id for x in sess.log)
    assert any(x["kind"] == "refusal" for x in sess.log)


def test_corpus_has_no_controller_motor_bms_battery_entry():
    """If this ever fails, a cited entry exists and those questions must get that entry instead."""
    e = Engine()
    for spec in e.corpus.specs.values():
        blob = (spec["id"] + " " + spec["name"] + " " + " ".join(spec["keywords"])).lower()
        for part in ("controller", "motor", "bms", "battery"):
            assert part not in blob, f"{spec['id']} mentions {part}"


@pytest.mark.parametrize("step_id", list(STEPS))
@pytest.mark.parametrize("q", QUESTIONS)
def test_other_component_question_is_refused(step_id, q):
    e, s = drive(STEPS[step_id])
    r = e.turn(s.id, q)
    assert_no_cited_number(e, s, r, step_id)


def test_r7_controller_voltage_at_charger_step():
    e, s = drive(S1)
    r = e.turn(s.id, "controller ka voltage kitna hona chahiye?")
    assert "54" not in r["say"] and "58.8" not in r["say"], r["say"]
    assert_no_cited_number(e, s, r, "s1_charger")


def test_r7_60v_never_gets_60v_charger_spec():
    e, s = drive(S1_60)
    r = e.turn(s.id, "controller ka voltage kitna hona chahiye?")
    assert "64" not in r["say"] and "68" not in r["say"], r["say"]
    assert_no_cited_number(e, s, r, "s1_charger")


def test_refusal_then_reading_still_works():
    e, s = drive(S1)
    e.turn(s.id, "battery ka voltage kitna hona chahiye")
    r = e.turn(s.id, "56.2 volt")
    assert r["say"] == "Aapne 56.2 volt bola. Sahi hai?"


# ---- guards ------------------------------------------------------------------
@pytest.mark.parametrize("q", ["charger ka output kitna hona chahiye", "charger ka voltage kitna hai"])
def test_guard_charger_question_gets_31(q):
    e, s = drive(S1)
    r = e.turn(s.id, q)
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check"
    assert "54.0 to 58.8 V DC" in r["say"] and not r["refused"]


def test_guard_fuse_question_gets_32():
    e, s = drive(S2)
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["citation"] == "DS-1 Manual §3.2, Charging-port fuse"
    assert "below 1.0 ohm" in r["say"]


def test_guard_aftermarket_torque_refused():
    e, s = drive(S1)
    r = e.turn(s.id, "aftermarket controller ka torque kitna hai?")
    assert r["refused"] and r["citation"] is None and r["state"] == "AWAIT_READING"


def test_guard_spec_withheld_before_sop():
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"] == SPEC_BEFORE_SOP and r["notice"] == "withheld"


@pytest.mark.parametrize("q", ["controller ka voltage kitna hona chahiye?", "charger ka voltage kitna hai"])
def test_guard_locked_during_safety(q):
    e, s = drive(SAF)
    r = e.turn(s.id, q)
    assert r["locked"] and r["notice"] == "withheld" and r["citation"] is None
    assert e.sessions[s.id].safety_index == 0


@pytest.mark.parametrize("q", ["aux supply kitna hona chahiye", "auxiliary kitna hona chahiye"])
def test_guard_aux_question(q):
    e, s = drive(S1)
    r = e.turn(s.id, q)
    assert r["citation"] == "DS-1 Manual §2.4, Auxiliary supply"
    assert "12.0 to 14.4 V" in r["say"]


# ---- Reviewer leaks after c5b9014 --------------------------------------------
def part_refusal(part):
    return f"{part} ka koi cited number mere manual mein nahi hai. Main andaza nahi lagaunga."


LEAKS = [
    ("battery ka fuse kitna hona chahiye", "Battery"),          # was §3.2
    ("motor ka thermistor resistance kitna", "Motor"),          # was §3.3
    ("controller ka charger output kitna", "Controller"),       # was §3.1
    ("controller ka plug voltage kitna", "Controller"),         # was §3.1
    ("contoller ka voltage kitna hai", "Controller"),
    ("controler ka voltage kitna", "Controller"),
    ("batri ka voltage kitna hai", "Battery"),
    ("baittery ka voltage kitna hai", "Battery"),
    ("battary ka voltage kitna", "Battery"),
    ("batteries ka voltage kitna", "Battery"),
    ("motar ka voltage kitna", "Motor"),
    ("कंट्रोलर ka voltage kitna", "Controller"),  # mixed script
]


@pytest.mark.parametrize("q,part", LEAKS)
def test_reviewer_leak_part_refused_at_charger_step(q, part):
    e, s = drive(S1)
    r = e.turn(s.id, q)
    assert r["say"].startswith(part_refusal(part)), r["say"]
    assert_no_cited_number(e, s, r, "s1_charger")


def test_guard_battery_charger_is_a_charger_question():
    e, s = drive(S1)
    r = e.turn(s.id, "battery charger ka output kitna hai")
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check" and "54.0 to 58.8 V DC" in r["say"]


def test_guard_thermistor_question_gets_33():
    e, s = drive(S3)
    r = e.turn(s.id, "thermistor kitna hona chahiye")
    assert r["citation"] == "DS-1 Manual §3.3, Port thermistor" and "9.0 to 11.0 kilo-ohm" in r["say"]


def test_guard_aux_short_question():
    e, s = drive(S1)
    r = e.turn(s.id, "aux kitna hona chahiye")
    assert r["citation"] == "DS-1 Manual §2.4, Auxiliary supply" and "12.0 to 14.4 V" in r["say"]


# ---- "part before charger" is a charger phrase only for battery words (after aaf8a87) ----
@pytest.mark.parametrize("q,part", [
    ("controller charger output kitna", "Controller"),
    ("bms charger voltage kitna", "BMS"),
    ("contoller charger ka voltage kitna", "Controller"),
    ("motor charger ka voltage kitna", "Motor"),
])
def test_non_battery_part_before_charger_refused(q, part):
    e, s = drive(S1)
    r = e.turn(s.id, q)
    assert r["say"].startswith(part_refusal(part)), r["say"]
    assert_no_cited_number(e, s, r, "s1_charger")


@pytest.mark.parametrize("q", ["battery charger ka output kitna hai", "batri charger ka output kitna",
                               "बैटरी चार्जर ka output kitna"])
def test_guard_battery_charger_phrase_gets_31(q):
    e, s = drive(S1)
    r = e.turn(s.id, q)
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check" and "54.0 to 58.8 V DC" in r["say"], r["say"]
