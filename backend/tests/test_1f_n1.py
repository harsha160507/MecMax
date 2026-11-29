"""REVIEW_1F N1: a question naming another class in CONFIRM_CLASS must clear the class and re-ask it.

Before the fix, "bahattar volt scooter ka charger kitna hai?" after a 48 V intake ended with
"Aapne 48 volt scooter bola. Sahi hai?", so the next "haan" confirmed 48 V for a 72 V question.
"""
import pytest

from app.engine import CLASS_QUESTION, Engine

INTAKE_48 = "Yaar, ye 48 volt ka EV scooter charge nahi le raha"
INTAKE_60 = "mera 60 volt scooter charge nahi ho raha"
SAFETY = ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya"]
QUESTIONS = [
    # (intake, question naming another class)
    (INTAKE_48, "bahattar volt scooter ka charger kitna hai?"),           # unsupported 72 V, has a spec
    (INTAKE_48, "bahattar volt scooter ka torque kitna hai?"),            # unsupported 72 V, no spec
    (INTAKE_48, "e-rickshaw ka charger output kitna hota hai?"),          # unsupported vehicle
    (INTAKE_48, "saath volt scooter ka charger output kitna hai?"),       # other supported class (60 V)
    (INTAKE_48, "saath volt scooter ka fuse kitna hona chahiye?"),        # other class, class-free spec
    (INTAKE_60, "adtalis volt scooter ka charger output kitna hai?"),     # 48 V asked in a 60 V job
]


def to_confirm_class(intake):
    e = Engine()
    sid = e.new_session().id
    out = None
    for line in [intake, *SAFETY]:
        out = e.turn(sid, line)
    assert out["state"] == "CONFIRM_CLASS", out["say"]
    return e, sid


@pytest.mark.parametrize("intake,q", QUESTIONS)
def test_n1_other_class_question_clears_class_and_reasks(intake, q):
    e, sid = to_confirm_class(intake)
    before = e.sessions[sid].vehicle_class
    asked = e.corpus.detect_class(q)
    assert asked and asked != before, f"test premise: {q!r} names {asked}, job is {before}"
    out = e.turn(sid, q)
    s = e.sessions[sid]
    assert "Sahi hai?" not in out["say"], out["say"]          # no class read-back a "haan" could confirm
    assert out["say"].rstrip().endswith(CLASS_QUESTION), out["say"]
    assert out["state"] == "ASK_CLASS" and out["awaiting"] == "class"
    assert s.vehicle_class is None and s.class_confirmed is False
    assert out["citation"] is None                            # no number for either class


@pytest.mark.parametrize("intake,q", QUESTIONS)
def test_n1_haan_after_other_class_question_confirms_nothing(intake, q):
    e, sid = to_confirm_class(intake)
    e.turn(sid, q)
    out = e.turn(sid, "haan")
    s = e.sessions[sid]
    assert s.class_confirmed is False and s.vehicle_class is None
    assert out["state"] == "ASK_CLASS", out["say"]
    assert not any(r["kind"] == "vehicle_class_confirmed" for r in s.log)


@pytest.mark.parametrize("intake,q", QUESTIONS)
def test_n1_other_class_question_is_logged(intake, q):
    e, sid = to_confirm_class(intake)
    e.turn(sid, q)
    events = [r["kind"] for r in e.sessions[sid].log]
    assert "vehicle_class_cleared" in events


def test_n1_unsupported_question_is_refused_and_marked():
    e, sid = to_confirm_class(INTAKE_48)
    out = e.turn(sid, "bahattar volt scooter ka charger kitna hai?")
    assert out["refused"] is True
    assert "is vehicle class ka verified data" in out["say"].lower()


def test_n1_other_supported_question_is_withheld_and_then_a_class_answer_works():
    e, sid = to_confirm_class(INTAKE_48)
    out = e.turn(sid, "saath volt scooter ka charger output kitna hai?")
    assert out["notice"] == "withheld"
    out = e.turn(sid, "60 volt")
    assert out["state"] == "CONFIRM_CLASS" and out["say"] == "Aapne 60 volt scooter bola. Sahi hai?"
    out = e.turn(sid, "haan")
    assert e.sessions[sid].class_confirmed is True and e.sessions[sid].vehicle_class == "60V"
    assert out["state"] == "AWAIT_READING"


@pytest.mark.parametrize("q", ["adtalis volt scooter ka charger output kitna hai?",  # same class as the job
                               "fuse kitna hona chahiye?",                           # no class named
                               "aftermarket controller ka torque kitna hai?"])
def test_n1_same_or_no_class_question_keeps_the_readback(q):
    e, sid = to_confirm_class(INTAKE_48)
    out = e.turn(sid, q)
    assert out["state"] == "CONFIRM_CLASS" and e.sessions[sid].vehicle_class == "48V"
    assert out["say"].rstrip().endswith("Aapne 48 volt scooter bola. Sahi hai?"), out["say"]
