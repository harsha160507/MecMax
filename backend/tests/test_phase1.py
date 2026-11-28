"""Phase 1 rules: vehicle class, plausibility rejection before read-back, job log, session cap."""
import json

from app.engine import IMPLAUSIBLE, Engine

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def run(engine, sid, *lines):
    out = None
    for line in lines:
        out = engine.turn(sid, line)
    return out


def test_vehicle_class_asked_after_checklist_when_not_given():
    e = Engine()
    sid = e.new_session().id
    r = run(e, sid, "scooter charge nahi ho raha", *SAFETY)
    assert r["state"] == "VEHICLE_CLASS" and "48 volt" in r["say"]
    r = e.turn(sid, "56.2 volt")  # a reading, not a class: ask again
    assert r["state"] == "VEHICLE_CLASS" and "Samajh nahi" in r["say"]
    r = e.turn(sid, "saath volt wala scooter")
    assert r["state"] == "AWAIT_READING" and r["vehicle_class"] == "scooter_60v"
    assert "60 V scooter" in r["citation"]


def test_charger_spec_depends_on_class():
    for cls_text, reading, passes in [("72 volt scooter", "85 volt", True), ("72 volt scooter", "56.2 volt", False),
                                      ("48 volt scooter", "56.2 volt", True), ("e-rickshaw", "58 volt", True)]:
        e = Engine()
        sid = e.new_session().id
        run(e, sid, f"{cls_text} charge nahi le raha", *SAFETY)
        run(e, sid, reading, "haan")
        assert e.sessions[sid].trace[0]["pass"] is passes, (cls_text, reading)


def test_unknown_vehicle_class_is_refused():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "charge nahi ho raha", *SAFETY)
    r = e.turn(sid, "96 volt bike hai")
    assert r["refused"] and r["state"] == "VEHICLE_CLASS"
    assert any(x["kind"] == "refusal" for x in e.sessions[sid].log)


def test_class_specific_spec_question_asks_for_class_first():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "charge nahi ho raha", *SAFETY)
    r = e.turn(sid, "charger output kitna hona chahiye?")
    assert r["citation"] is None and not r["refused"] and "Gaadi kaunsi" in r["say"]
    r = e.turn(sid, "60 volt scooter")
    r = e.turn(sid, "charger output kitna hona chahiye?")
    assert r["citation"].endswith("(60 V scooter)")


def test_implausible_reading_rejected_before_read_back():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY)
    r = e.turn(sid, "562 volt")  # ASR dropped the decimal point
    assert r["rejected"] and r["say"].startswith(IMPLAUSIBLE)
    assert r["state"] == "AWAIT_READING" and "562" not in r["say"]  # never read back, never compared
    assert e.sessions[sid].trace == []
    r = e.turn(sid, "open")  # open circuit is impossible on a voltage step
    assert r["rejected"]
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING" and "56.2 volt" in r["say"]
    kinds = [x["kind"] for x in e.sessions[sid].log]
    assert kinds.count("reading_rejected_implausible") == 2


def test_open_circuit_allowed_on_resistance_steps():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "56.2 volt", "haan")
    r = e.turn(sid, "OL aa raha hai")
    assert not r["rejected"] and r["state"] == "CONFIRM_READING"


def test_hindi_devanagari_answers():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 वोल्ट स्कूटर चार्ज नहीं हो रहा", "हाँ", "हाँ", "हाँ", "हाँ")
    r = e.turn(sid, "छप्पन दशमलव दो वोल्ट")
    assert r["state"] == "CONFIRM_READING" and "56.2 volt" in r["say"]
    r = e.turn(sid, "नहीं")
    assert r["state"] == "AWAIT_READING"


def test_job_log_has_checklist_readings_citations_and_is_json_safe():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "56.2 volt", "haan", "0.2 ohm", "haan",
        "aftermarket controller ka torque kitna hai?", "OL", "haan")
    log = e.job_log(e.sessions[sid])
    json.dumps(log, allow_nan=False)
    kinds = [x["kind"] for x in log["log"]]
    assert kinds.count("safety_confirmed") == 4 and "refusal" in kinds and "vehicle_class" in kinds
    assert all(t["citation"] for t in log["trace"]) and log["diagnosis"] == "port_thermistor_harness"
    assert log["vehicle_class"].startswith("48 V e-scooter") and "not verification" in log["disclaimer"]


def test_session_store_is_capped():
    e = Engine()
    e.max_sessions = 5
    first = e.new_session().id
    second = e.new_session().id
    for _ in range(3):
        e.new_session()
    e.get(first)  # recently used, so it survives
    for _ in range(2):
        e.new_session()
    assert len(e.sessions) == 5 and first in e.sessions and second not in e.sessions


def test_reset_starts_a_fresh_log():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", "haan")
    r = e.turn(sid, "naya job")
    assert r["state"] == "INTAKE" and e.sessions[sid].vehicle_class is None
