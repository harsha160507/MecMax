"""C1 vehicle class (48 V / 60 V only): flows, refusal, safety-first, and break attempts.

Real bugs are xfail(strict=True) so the suite stays green and flips red once fixed.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.engine import CLASS_QUESTION, CLASS_REFUSAL, Engine
from app.main import app
from app.main import engine as app_engine

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
INTAKE = "scooter charge nahi ho raha"
INTAKE_48 = "48 volt scooter charge nahi ho raha"
INTAKE_60 = "60 volt scooter charge nahi ho raha"
SPEC_Q = "charger output kitna hona chahiye?"
CONFIRM = "haan"  # confirms the class read-back ("Aapne 48 volt scooter bola. Sahi hai?")
TEXT_48 = "54.0 to 58.8"
TEXT_60 = "64.0 to 68.0"


def start(*lines):
    e = Engine()
    sid = e.new_session().id
    r = None
    for line in lines:
        r = e.turn(sid, line)
    return e, sid, r


def kinds(e, sid):
    return [x["kind"] for x in e.sessions[sid].log]


def at_ask_class():
    e, sid, r = start(INTAKE, *SAFETY)
    assert r["state"] == "ASK_CLASS"
    return e, sid


# ---- core flows ---------------------------------------------------------------------------------

def test_full_48v_flow_to_diagnosis():
    e, sid, r = start(INTAKE_48, *SAFETY, CONFIRM)
    assert r["state"] == "AWAIT_READING" and r["step_id"] == "s1_charger"
    assert r["citation"] == "DS-1 Manual §3.1, Charger output check"
    r = start_more(e, sid, "56.2 volt", "haan", "0.2 ohm", "haan", "15 kilo ohm", "haan")
    assert r["state"] == "DIAGNOSED" and r["diagnosis"] == "port_thermistor_harness"
    tr = e.sessions[sid].trace
    assert tr[0]["spec"] == "charger_output_v_48" and tr[0]["vehicle_class"] == "48V" and tr[0]["pass"]
    assert "vehicle_class" not in tr[1]  # class-agnostic specs carry no class


def test_full_60v_flow_ends_in_diagnosis():
    e, sid, r = start(INTAKE_60, *SAFETY, CONFIRM)
    assert r["citation"] == "DS-1 Manual §3.1b, Charger output check (60 V variant)"
    r = start_more(e, sid, "66 volt", "haan", "OL", "haan")
    assert r["state"] == "DIAGNOSED" and r["diagnosis"] == "port_fuse_blown"
    tr = e.sessions[sid].trace
    assert tr[0]["spec"] == "charger_output_v_60" and tr[0]["vehicle_class"] == "60V"
    assert TEXT_60 in tr[0]["range"] and TEXT_48 not in json.dumps(tr)
    note = e.turn(sid, "customer note bana do")
    assert note["customer_note"]["trace"][0]["vehicle_class"] == "60V"


def start_more(e, sid, *lines):
    r = None
    for line in lines:
        r = e.turn(sid, line)
    return r


@pytest.mark.parametrize("intake,passed,diag", [(INTAKE_60, True, None), (INTAKE_48, False, "charger_faulty")])
def test_same_66v_reading_passes_on_60v_fails_on_48v(intake, passed, diag):
    e, sid, _ = start(intake, *SAFETY, CONFIRM)
    r = start_more(e, sid, "66 volt", "haan")
    assert e.sessions[sid].trace[0]["pass"] is passed
    if diag:
        assert r["diagnosis"] == diag
    else:
        assert r["state"] == "AWAIT_READING" and r["step_id"] == "s2_fuse"


def test_class_given_at_intake_skips_question_but_is_read_back():
    e, sid, r = start(INTAKE_60, *SAFETY)
    assert r["state"] == "CONFIRM_CLASS" and CLASS_QUESTION not in r["say"]
    assert r["say"].endswith("Aapne 60 volt scooter bola. Sahi hai?") and not r["locked"]
    r = e.turn(sid, CONFIRM)
    assert r["state"] == "AWAIT_READING" and r["say"].startswith("Theek hai, 60 volt scooter.")
    assert "vehicle_class_confirmed" in kinds(e, sid)
    set_ev = [x for x in e.sessions[sid].log if x["kind"] == "vehicle_class_set"]
    assert set_ev == [{**set_ev[0], "vehicle_class": "60V", "source": "intake"}]


def test_class_asked_after_safety_when_not_given():
    e, sid = at_ask_class()
    r = e.turn(sid, "60")
    assert r["state"] == "CONFIRM_CLASS" and r["say"] == "Aapne 60 volt scooter bola. Sahi hai?"
    r = e.turn(sid, CONFIRM)
    assert r["state"] == "AWAIT_READING" and r["say"].startswith("Theek hai, 60 volt scooter.")
    ev = [x for x in e.sessions[sid].log if x["kind"] == "vehicle_class_set"][0]
    assert ev["source"] == "ask_class" and ev["vehicle_class"] == "60V"


@pytest.mark.parametrize("answer,cls", [("48", "48V"), ("60", "60V"), ("48 volt", "48V"), ("60 V", "60V"),
                                        ("48V", "48V"), ("48 volts", "48V"), ("saath", "60V"), ("sath", "60V"),
                                        ("साठ", "60V"), ("अड़तालीस", "48V"), ("adtaalees", "48V"),
                                        ("60 volt ka hai", "60V"), ("48v battery", "48V")])
def test_ask_class_accepts_supported_forms(answer, cls):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["state"] == "CONFIRM_CLASS" and e.sessions[sid].vehicle_class == cls


@pytest.mark.parametrize("intake,cls", [("saath volt scooter charge nahi ho raha", "60V"),
                                        ("साठ वोल्ट स्कूटर charge nahi", "60V"),
                                        ("अड़तालीस वोल्ट scooter charge nahi", "48V"),
                                        ("48v battery charge nahi", "48V"),
                                        ("mera scooter 60 volt hai charge nahi", "60V")])
def test_intake_class_forms(intake, cls):
    e, sid, r = start(intake)
    assert r["state"] == "SAFETY" and e.sessions[sid].vehicle_class == cls


# ---- refusal + recovery -------------------------------------------------------------------------

@pytest.mark.parametrize("answer", ["72", "72 volt", "e-rickshaw", "E-Rickshaw", "e rickshaw", "rickshaw",
                                    "auto", "toto", "pata nahi", "nahi pata", "48.5", "-48", "5", "4 8 volt",
                                    "99999999999999999999999", "char aath"])
def test_unsupported_class_refused_and_stays_ask_class(answer):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["state"] == "ASK_CLASS" and r["refused"] and r["say"] == CLASS_REFUSAL
    assert r["citation"] is None and e.sessions[sid].vehicle_class is None
    assert kinds(e, sid).count("class_refused") == 1


def test_refusal_then_recovery():
    e, sid = at_ask_class()
    for bad in ["toto", "pata nahi", "72"]:
        assert e.turn(sid, bad)["refused"]
    r = e.turn(sid, "48")
    assert r["state"] == "CONFIRM_CLASS" and e.sessions[sid].vehicle_class == "48V"
    log = e.sessions[sid].log
    assert [x["heard"] for x in log if x["kind"] == "class_refused"] == ["toto", "pata nahi", "72"]


def test_unsupported_class_at_intake_refused_only_after_safety():
    e, sid, r = start("72 volt scooter charge nahi ho raha")
    assert r["state"] == "SAFETY" and not r["refused"] and "class_refused" not in kinds(e, sid)
    r = start_more(e, sid, *SAFETY)
    assert r["state"] == "ASK_CLASS" and r["refused"] and CLASS_REFUSAL in r["say"]
    ev = [x for x in e.sessions[sid].log if x["kind"] == "class_refused"][0]
    assert ev["at"] == "intake"
    assert e.turn(sid, "60")["state"] == "CONFIRM_CLASS"


@pytest.mark.parametrize("intake", ["e-rickshaw charge nahi ho raha", "erickshaw charge nahi ho raha",
                                    "E-RICKSHAW charge nahi ho raha", "toto charge nahi ho raha",
                                    "72v scooter charge nahi ho raha", "72 वोल्ट scooter charge nahi ho raha"])
def test_unsupported_intake_variants_refused_after_safety(intake):
    _, _, r = start(intake, *SAFETY)
    assert r["state"] == "ASK_CLASS" and r["refused"]


@pytest.mark.parametrize("answer", ["", "   ", "haan", "sixty", "48-volt", "1e400"])
def test_unclear_answer_reasks_without_refusing_or_guessing(answer):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["state"] == "ASK_CLASS" and not r["refused"] and CLASS_QUESTION in r["say"]
    assert e.sessions[sid].vehicle_class is None

# Phase R a1: these were unrecognised before; e-rickshaws are refused (locked scope).
@pytest.mark.parametrize("answer", ["erikshaw", "ई-रिक्शा", "e rikshaw", "रिक्शा"])
def test_erickshaw_spelling_variants_refused_at_ask_class(answer):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["state"] == "ASK_CLASS" and r["refused"] and r["say"] == CLASS_REFUSAL
    assert e.sessions[sid].vehicle_class is None


def test_naya_job_from_ask_class_resets():
    e, sid = at_ask_class()
    r = e.turn(sid, "naya job")
    s = e.sessions[sid]
    assert r["state"] == "INTAKE" and s.vehicle_class is None and s.safety_index == 0
    r = e.turn(sid, INTAKE)
    assert r["state"] == "SAFETY" and r["locked"]  # safety is required again


# ---- safety first -------------------------------------------------------------------------------

@pytest.mark.parametrize("first", ["72 volt", "72 volt scooter", "48", "60 volt scooter", "e-rickshaw",
                                   SPEC_Q])
def test_class_words_before_safety_never_reach_ask_class(first):
    e, sid, r = start(first)
    assert r["state"] == "INTAKE"
    r = e.turn(sid, INTAKE)
    assert r["state"] == "SAFETY"
    for line in SAFETY[:3]:
        assert e.turn(sid, line)["state"] == "SAFETY"
    assert "ASK_CLASS" != e.sessions[sid].state and "vehicle_class_set" not in kinds(e, sid)[-3:]


@pytest.mark.parametrize("line", ["72 volt scooter", "e-rickshaw hai", "48 volt", "60", "pata nahi", "toto",
                                  "haan 60 volt scooter"])
def test_class_talk_during_safety_does_not_skip_or_refuse(line):
    e, sid, _ = start(INTAKE)
    r = e.turn(sid, line)
    assert r["state"] == "SAFETY" and r["locked"] and not r["refused"]
    assert "class_refused" not in kinds(e, sid)


def test_ask_class_only_after_all_four_confirmations():
    for n in range(4):
        e, sid, r = start(INTAKE, *SAFETY[:n])
        assert e.sessions[sid].state == "SAFETY"
    e, sid, r = start(INTAKE, *SAFETY)
    k = kinds(e, sid)
    assert r["state"] == "ASK_CLASS" and k.count("safety_confirmed") == 4
    assert k.index("safety_checklist_complete") < len(k) - 1


# ---- spec questions: never another class's number -----------------------------------------------

def test_spec_question_intake_without_class_asks_class():
    _, _, r = start(SPEC_Q)
    assert CLASS_QUESTION in r["say"] and r["citation"] is None
    assert TEXT_48 not in r["say"] and TEXT_60 not in r["say"]


@pytest.mark.parametrize("intake", [INTAKE, INTAKE_48, INTAKE_60])
def test_spec_question_during_safety_locked(intake):
    _, _, r = start(intake, SPEC_Q)
    assert r["locked"] and r["citation"] is None and "locked" in r["say"]


def test_spec_question_in_ask_class_asks_class_no_number():
    e, sid = at_ask_class()
    r = e.turn(sid, SPEC_Q)
    assert r["state"] == "ASK_CLASS" and CLASS_QUESTION in r["say"] and r["citation"] is None
    assert TEXT_48 not in r["say"] and TEXT_60 not in r["say"]


@pytest.mark.parametrize("intake,want,never", [(INTAKE_48, TEXT_48, TEXT_60), (INTAKE_60, TEXT_60, TEXT_48)])
def test_spec_question_await_reading_answers_own_class_only(intake, want, never):
    _, _, r = start(intake, *SAFETY, CONFIRM, SPEC_Q)
    assert want in r["say"] and never not in r["say"] and r["citation"]


def test_class_agnostic_spec_withheld_in_ask_class():
    """CR-3 (docs/REVIEW_1B.md): every DS-1 number is for a supported scooter, so even the fuse value
    waits for a confirmed class."""
    e, sid = at_ask_class()
    r = e.turn(sid, "fuse kitna hona chahiye")
    assert r["state"] == "ASK_CLASS" and "1.0 ohm" not in r["say"] and r["citation"] is None
    assert CLASS_QUESTION in r["say"]


@pytest.mark.parametrize("q", ["72 volt scooter ka charger output kitna hai?", "60 volt charger ka output kitna?"])
def test_digit_spec_question_becomes_readback_not_other_class_number(q):
    """RISK (known limit): a question with digits is parsed as a reading. It is read back, and no other
    class's spec text is spoken."""
    _, _, r = start(INTAKE_48, *SAFETY, CONFIRM, q)
    assert r["state"] == "CONFIRM_READING" and r["say"].startswith("Aapne")
    assert TEXT_60 not in r["say"]


# ---- log + API ----------------------------------------------------------------------------------

def test_log_json_safe_with_open_circuit_and_refusals():
    e, sid = at_ask_class()
    start_more(e, sid, "72", "60", CONFIRM, "99999999999999999999999 volt", "66 volt", "haan", "OL", "haan",
               "customer note bana do")
    s = e.sessions[sid]
    json.dumps(s.log, allow_nan=False)
    json.dumps(s.trace, allow_nan=False)
    assert s.diagnosis == "port_fuse_blown"


def test_api_log_contains_vehicle_class():
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    for line in [INTAKE, *SAFETY]:
        c.post("/api/turn", json={"session_id": sid, "text": line})
    assert c.get(f"/api/session/{sid}/log").json()["vehicle_class"] is None
    assert c.post("/api/turn", json={"session_id": sid, "text": "72"}).json()["refused"]
    r = c.post("/api/turn", json={"session_id": sid, "text": "60"}).json()
    assert r["state"] == "CONFIRM_CLASS"
    r = c.post("/api/turn", json={"session_id": sid, "text": CONFIRM}).json()
    assert r["state"] == "AWAIT_READING"
    for line in ["66 volt", "haan"]:
        c.post("/api/turn", json={"session_id": sid, "text": line})
    body = c.get(f"/api/session/{sid}/log").json()
    assert body["vehicle_class"] == "60V" and body["trace"][0]["vehicle_class"] == "60V"
    k = [x["kind"] for x in body["log"]]
    assert "class_refused" in k and "vehicle_class_set" in k
    app_engine.sessions.pop(sid, None)


# ---- documented behaviour (RISK, not asserted as wrong) -----------------------------------------

def test_risk_mid_job_class_change_is_read_as_a_reading():
    """RISK: 'actually 60 volt hai' in AWAIT_READING is read back as a 60 V reading; class stays 48V."""
    e, sid, _ = start(INTAKE_48, *SAFETY, CONFIRM)
    r = e.turn(sid, "actually 60 volt hai")
    assert r["state"] == "CONFIRM_READING" and e.sessions[sid].vehicle_class == "48V"


def test_risk_class_question_in_intake_but_bare_answer_not_accepted():
    """RISK (UX): a spec question at INTAKE asks the class, but a bare '48' at INTAKE is not taken."""
    e, sid, _ = start(SPEC_Q)
    r = e.turn(sid, "48")
    assert e.sessions[sid].vehicle_class is None and r["state"] == "INTAKE"


def test_spec_question_with_unconfirmed_class_gives_no_number():
    """A class named at INTAKE is not read back yet, so a class-specific spec question gets the class
    question, never a number."""
    _, _, r = start("48 volt bike", SPEC_Q)
    assert r["state"] == "INTAKE" and TEXT_48 not in r["say"] and CLASS_QUESTION in r["say"]


def test_spec_question_in_confirm_class_asks_for_confirmation_first():
    e, sid, r = start(INTAKE_48, *SAFETY, SPEC_Q)
    assert r["state"] == "CONFIRM_CLASS" and TEXT_48 not in r["say"] and "Sahi hai?" in r["say"]


@pytest.mark.parametrize("answer,state,cls", [("nahi", "ASK_CLASS", None), ("nahi, 60 volt hai", "CONFIRM_CLASS", "60V"),
                                              ("nahi, e-rickshaw hai", "ASK_CLASS", None)])
def test_class_readback_rejected(answer, state, cls):
    e, sid, _ = start(INTAKE_48, *SAFETY)
    r = e.turn(sid, answer)
    s = e.sessions[sid]
    assert r["state"] == state and s.vehicle_class == cls and not s.class_confirmed
    assert "vehicle_class_rejected" in kinds(e, sid) and s.trace == []


def test_class_readback_rejected_then_confirmed_runs_new_class():
    e, sid, _ = start(INTAKE_48, *SAFETY, "nahi", "60", CONFIRM)
    r = e.turn(sid, SPEC_Q)
    assert TEXT_60 in r["say"] and TEXT_48 not in r["say"]


def test_risk_aux_question_with_digits_in_ask_class_is_refused_as_class():
    """RISK: 'aux 12 volt kitna' in ASK_CLASS hits the bare-number class path and logs class_refused."""
    e, sid = at_ask_class()
    r = e.turn(sid, "aux 12 volt kitna hona chahiye")
    assert r["refused"] and r["say"] == CLASS_REFUSAL


def test_risk_auto_cut_charger_false_refusal():
    """RISK: 'auto' in 'auto cut charger' marks the class unsupported; refused after safety (recoverable)."""
    _, _, r = start("auto cut charger hai, scooter charge nahi ho raha", *SAFETY)
    assert r["state"] == "ASK_CLASS" and r["refused"]


# ---- BUGS (xfail strict) ------------------------------------------------------------------------

@pytest.mark.parametrize("intake", ["charger 60 volt de raha hai, phir bhi charge nahi ho raha",
                                    "battery 48 volt dikha rahi, charge nahi ho raha",
                                    "60v aa raha charger se, charge nahi ho raha"])
def test_reading_at_intake_does_not_set_class(intake):
    e, sid, _ = start(intake)
    assert e.sessions[sid].vehicle_class is None and "vehicle_class_set" not in kinds(e, sid)


@pytest.mark.parametrize("intake,cls", [("48 volt wala scooter charge nahi", "48V"),
                                        ("ye 60 volt ka scooter charge nahi le raha", "60V"),
                                        ("gaadi 48 volt ki hai, charge nahi", "48V")])
def test_intake_class_with_vehicle_word(intake, cls):
    e, sid, _ = start(intake)
    assert e.sessions[sid].vehicle_class == cls


@pytest.mark.parametrize("answer", ["60 volt e-rickshaw", "e-rickshaw 48 volt", "48v toto"])
def test_erickshaw_with_supported_volts_refused_ask_class(answer):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["refused"] and r["say"] == CLASS_REFUSAL and e.sessions[sid].vehicle_class is None


def test_erickshaw_with_supported_volts_refused_intake():
    e, sid, _ = start("60 volt e-rickshaw charge nahi ho raha")
    assert e.sessions[sid].vehicle_class is None
    r = start_more(e, sid, *SAFETY)
    assert r["state"] == "ASK_CLASS" and r["refused"]


@pytest.mark.parametrize("answer", ["48 ya 60?", "48 or 60", "60 ya 48 volt"])
def test_ambiguous_class_asks_again(answer):
    e, sid = at_ask_class()
    r = e.turn(sid, answer)
    assert r["state"] == "ASK_CLASS" and not r["refused"] and CLASS_QUESTION in r["say"]
    assert e.sessions[sid].vehicle_class is None


@pytest.mark.parametrize("answer,want", [("60 nahi 48", "48V"), ("48 volt nahi, 60 volt hai", "60V"),
                                         ("48 volt nahi 60", "60V"), ("48 nahin, 60", "60V")])
def test_negated_class_is_dropped(answer, want):
    e, sid = at_ask_class()
    e.turn(sid, answer)
    assert e.sessions[sid].vehicle_class == want


def test_negated_class_intake():
    e, sid, _ = start("48 volt nahi, 60 volt scooter hai, charge nahi ho raha")
    assert e.sessions[sid].vehicle_class == "60V"


def test_negated_unsupported_vehicle_is_dropped():
    e, sid = at_ask_class()
    e.turn(sid, "e-rickshaw nahi, 48 volt scooter")
    assert e.sessions[sid].vehicle_class == "48V"


def test_later_unsupported_class_clears_old_class():
    e, sid, r = start("48 volt bike", "nahi, 72 volt scooter charge nahi ho raha", *SAFETY)
    assert e.sessions[sid].vehicle_class is None and r["state"] == "ASK_CLASS" and r["refused"]


@pytest.mark.parametrize("q", ["bahattar volt scooter ka charger output kitna hai",
                               "e-rickshaw charger output kitna?", "toto ka fuse kitna hona chahiye"])
def test_unsupported_class_spec_question_refused(q):
    e, sid, r = start(INTAKE_48, *SAFETY, CONFIRM, q)
    assert r["refused"] and TEXT_48 not in r["say"] and r["citation"] is None
    # 1F #8: the refusal, then the step the mechanic is on, so they know what to do next.
    assert r["say"].startswith(CLASS_REFUSAL) and r["say"].rstrip().endswith(e.steps["s1_charger"]["say"])
    assert [x["at"] for x in e.sessions[sid].log if x["kind"] == "class_refused"] == ["question"]
    assert r["state"] == "AWAIT_READING"  # the job carries on


def test_dont_know_inside_a_question_is_not_a_class_refusal():
    _, _, r = start(INTAKE_48, *SAFETY, CONFIRM, "pata nahi, charger output kitna hona chahiye?")
    assert not r["refused"] and TEXT_48 in r["say"]


def test_dont_know_at_intake_is_not_a_class_refusal():
    _, _, r = start("pata nahi kyun scooter charge nahi ho raha", *SAFETY)
    assert r["state"] == "ASK_CLASS" and not r["refused"] and CLASS_QUESTION in r["say"]


def test_other_supported_class_spec_question_refused():
    """'saath volt scooter ka charger output' (no digits) in a 48 V job names 60 V: neither class's number."""
    _, _, r = start(INTAKE_48, *SAFETY, CONFIRM, "saath volt scooter ka charger output kitna hai")
    assert r["refused"] and r["say"].startswith("Is job mein 48 volt scooter hai")
    assert TEXT_60 not in r["say"] and TEXT_48 not in r["say"]


def test_same_class_named_in_spec_question_is_answered():
    _, _, r = start(INTAKE_60, *SAFETY, CONFIRM, "saath volt scooter ka charger output kitna hai")
    assert not r["refused"] and TEXT_60 in r["say"]
