import json
import math

from app.engine import REFUSAL, Engine, parse_reading


def run(engine, sid, *lines):
    out = None
    for line in lines:
        out = engine.turn(sid, line)
    return out


SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def test_hv_lock_blocks_steps_until_all_confirmed():
    e = Engine()
    sid = e.new_session().id
    r = e.turn(sid, "yaar 48 volt scooter charge nahi le raha, controller khol du?")
    assert r["locked"] and "mat kholo" in r["say"]
    r = e.turn(sid, "nahi abhi nahi kiya")
    assert r["locked"] and "aage ke steps nahi" in r["say"]
    r = e.turn(sid, "charger output kitna hona chahiye?")
    assert r["locked"] and r["citation"] is None
    r = run(e, sid, *SAFETY, "haan")  # last "haan" confirms the 48 V class read-back
    assert not r["locked"] and r["state"] == "AWAIT_READING"
    log_kinds = [x["kind"] for x in e.sessions[sid].log]
    assert log_kinds.count("safety_confirmed") == 4


def test_reading_is_read_back_before_comparison():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # last "haan" confirms the 48 V class read-back
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING" and "56.2 volt" in r["say"]
    r = e.turn(sid, "nahi")  # misheard -> say again, nothing compared
    assert r["state"] == "AWAIT_READING" and e.sessions[sid].trace == []


def test_full_story_reaches_thermistor_diagnosis_and_customer_note():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # last "haan" confirms the 48 V class read-back
    run(e, sid, "56.2 volt", "haan")          # charger OK
    run(e, sid, "0.2 ohm", "haan")            # fuse OK
    r = run(e, sid, "open hai", "haan")       # thermistor open -> harness fault
    assert r["diagnosis"] == "port_thermistor_harness" and r["citation"]
    r = e.turn(sid, "customer ke liye note bana do")
    text = r["customer_note"]["text"]
    assert "wiring" in text and "badalne ki zaroorat nahi" in text and len(r["customer_note"]["trace"]) == 3
    json.dumps(e.sessions[sid].log, allow_nan=False)  # log must be JSON-safe (open circuit = inf)


def test_out_of_corpus_spec_is_refused():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # last "haan" confirms the 48 V class read-back
    r = e.turn(sid, "aftermarket controller ka torque kitna hai?")
    assert r["refused"] and r["say"].startswith(REFUSAL)
    # 1F #8: the refusal is followed by the step the mechanic is on (s1 after the class is confirmed).
    assert r["step_id"] == "s1_charger" and r["say"].rstrip().endswith(e.steps["s1_charger"]["say"])


def test_in_corpus_spec_is_cited():
    e = Engine()
    sid = e.new_session().id
    run(e, sid, "48 volt scooter charge nahi ho raha", *SAFETY, "haan")  # last "haan" confirms the 48 V class read-back
    r = e.turn(sid, "fuse ka resistance kitna hona chahiye?")
    assert not r["refused"] and r["citation"].startswith("DS-1 Manual")


def test_parse_reading_units():
    assert parse_reading("10.2 k", "kohm") == 10.2
    assert parse_reading("10200 ohm", "kohm") == 10.2
    assert math.isinf(parse_reading("OL aa raha", "ohm"))
    assert parse_reading("kuch nahi pata", "V") is None
