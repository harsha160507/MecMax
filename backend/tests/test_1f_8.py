"""1F #8: after a spec refusal, the reply ends with the prompt the mechanic is currently on."""
import json

from app.engine import DATA_DIR, Engine

TREE = json.loads((DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
STEPS = {s["id"]: s["say"] for s in TREE["steps"]}
TO_S1 = ["Yaar, ye 48 volt ka EV scooter charge nahi le raha", "haan key off hai", "haan MCB nikal diya",
         "haan gloves pehne hain", "haan paanch minute ho gaya", "haan"]
TO_S3 = TO_S1 + ["56.2 volt", "haan", "0.2 ohm", "haan"]
REFUSAL_MARK = "verified spec"


def drive(lines):
    e = Engine()
    sid = e.new_session().id
    out = None
    for line in lines:
        out = e.turn(sid, line)
    return e, sid, out


def test_1f8_refusal_at_s3_repeats_current_step():
    e, sid, out = drive(TO_S3)
    assert out["step_id"] == "s3_thermistor"
    out = e.turn(sid, "aftermarket controller ka torque kitna hai?")
    assert out["refused"] is True
    assert REFUSAL_MARK in out["say"].lower()
    assert out["say"].rstrip().endswith(STEPS["s3_thermistor"])
    assert out["state"] == "AWAIT_READING" and out["step_id"] == "s3_thermistor"
    nxt = e.turn(sid, "OL aa raha hai, open hai")
    assert nxt["state"] == "CONFIRM_READING" and nxt["awaiting"] == "yes_no"


def test_1f8_refusal_at_s1_repeats_current_step():
    e, sid, out = drive(TO_S1)
    assert out["step_id"] == "s1_charger"
    out = e.turn(sid, "aftermarket controller ka torque kitna hai?")
    assert out["refused"] is True
    assert REFUSAL_MARK in out["say"].lower()
    assert out["say"].rstrip().endswith(STEPS["s1_charger"])
    assert out["state"] == "AWAIT_READING" and out["step_id"] == "s1_charger"


def test_1f8_reading_after_refusal_not_treated_as_echo():
    e, sid, _ = drive(TO_S1)
    out = e.turn(sid, "aftermarket controller ka torque kitna hai?")
    assert out["say"].rstrip().endswith(STEPS["s1_charger"])
    nxt = e.turn(sid, "56.2 volt")
    assert nxt["state"] == "CONFIRM_READING", nxt["say"]
    assert "56.2" in nxt["say"]


# ---- the other refusal paths in Engine.turn() ------------------------------------------------------
from app.engine import CLASS_QUESTION  # noqa: E402

SAFETY_HAANS = ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya"]
TORQUE_Q = "aftermarket controller ka torque kitna hai?"


def test_1f8_class_refusal_mid_step_repeats_current_step():
    # Spelled-out "bahattar" (72): digits would be parsed as a reading at s1, a known limit.
    e, sid, out = drive(TO_S1)
    assert out["step_id"] == "s1_charger"
    assert e.corpus.detect_class("bahattar volt scooter ka charger kitna hai?") == "UNSUPPORTED"
    out = e.turn(sid, "bahattar volt scooter ka charger kitna hai?")
    assert out["refused"] is True
    assert "is vehicle class ka verified data" in out["say"].lower()
    assert out["say"].rstrip().endswith(STEPS["s1_charger"]), out["say"]
    assert out["state"] == "AWAIT_READING" and out["step_id"] == "s1_charger"
    assert out["awaiting"] == "reading"


def test_1f8_other_class_refusal_repeats_current_step():
    e, sid, out = drive(TO_S1)
    assert out["step_id"] == "s1_charger"
    q = "saath volt scooter ka charger output kitna hai?"
    assert e.corpus.detect_class(q) == "60V"  # names the other supported class, no digits
    out = e.turn(sid, q)
    assert out["refused"] is True
    assert "dusri class ka spec" in out["say"].lower()
    assert out["say"].rstrip().endswith(STEPS["s1_charger"]), out["say"]
    assert out["state"] == "AWAIT_READING" and out["step_id"] == "s1_charger"
    assert out["citation"] is None  # no 48 V or 60 V number leaked with the refusal


def test_1f8_refusal_in_ask_class_repeats_class_question():
    e, sid, out = drive(["scooter charge nahi le raha"] + SAFETY_HAANS)
    assert out["state"] == "ASK_CLASS"
    out = e.turn(sid, TORQUE_Q)
    assert out["refused"] is True
    assert REFUSAL_MARK in out["say"].lower()
    assert out["say"].rstrip().endswith(CLASS_QUESTION), out["say"]
    assert out["state"] == "ASK_CLASS" and out["awaiting"] == "class"
    nxt = e.turn(sid, "48 volt")
    assert nxt["state"] == "CONFIRM_CLASS" and nxt["awaiting"] == "yes_no"


def test_1f8_refusal_in_confirm_class_repeats_class_readback():
    # The aftermarket torque question finds no corpus spec, so it reaches REFUSAL before the
    # CONFIRM_CLASS "withheld" branch; the reply must still end with the class read-back.
    e, sid, out = drive(["Yaar, ye 48 volt ka EV scooter charge nahi le raha"] + SAFETY_HAANS)
    assert out["state"] == "CONFIRM_CLASS"
    readback = e._class_readback(e.sessions[sid])
    assert readback == "Aapne 48 volt scooter bola. Sahi hai?"
    out = e.turn(sid, TORQUE_Q)
    assert out["refused"] is True
    assert REFUSAL_MARK in out["say"].lower()
    assert out["say"].rstrip().endswith(readback), out["say"]
    assert out["state"] == "CONFIRM_CLASS" and out["awaiting"] == "yes_no"
    nxt = e.turn(sid, "haan")  # not mistaken for echo of the repeated read-back; confirms the class
    assert nxt["state"] == "AWAIT_READING" and nxt["step_id"] == "s1_charger", nxt["say"]
    assert e.sessions[sid].class_confirmed is True


def test_1f8_reading_after_class_refusals_not_treated_as_echo():
    for q in ("bahattar volt scooter ka charger kitna hai?", "saath volt scooter ka charger output kitna hai?"):
        e, sid, _ = drive(TO_S1)
        out = e.turn(sid, q)
        assert out["say"].rstrip().endswith(STEPS["s1_charger"]), out["say"]
        nxt = e.turn(sid, "56.2 volt")
        assert nxt["state"] == "CONFIRM_READING", nxt["say"]
        assert "56.2" in nxt["say"]
