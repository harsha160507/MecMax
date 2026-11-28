"""Regression tests for defects found in the pre-landing review (28 Nov)."""
import pytest

from app.engine import REFUSAL, Engine, is_yes, parse_reading

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def run(engine, sid, *lines):
    out = None
    for line in lines:
        out = engine.turn(sid, line)
    return out


def at_charger_step(cls="48 volt scooter"):
    e = Engine()
    sid = e.new_session().id
    run(e, sid, f"{cls} charge nahi ho raha", *SAFETY)
    return e, sid


@pytest.mark.parametrize("text", ["कहाँ है MCB?", "यहाँ?", "जीरो", "अभी कर रहा हूँ", "रुको देख रहा हूं", "जी रुको",
                                  "MCB kaun sa? sahi se samjhao", "gloves kaun se pehne?", "ok, ye kaise karte hain?",
                                  "theek hai, MCB kahan hota hai?", "ruko, kar raha hoon", "gloves pehne hain?"])
def test_not_a_yes(text):
    assert not is_yes(text)


@pytest.mark.parametrize("text", ["haan", "हाँ", "हां जी", "haan ho gaya", "theek hai", "bilkul", "सही है", "haan sahi"])
def test_clear_yes(text):
    assert is_yes(text)


def test_devanagari_non_answers_never_unlock_hv():
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    for t in ["कहाँ है?", "यहाँ?", "कहाँ?", "जीरो?", "अभी कर रहा हूँ"]:
        r = e.turn(sid, t)
    assert r["locked"] and r["state"] == "SAFETY" and e.sessions[sid].safety_index == 0


@pytest.mark.parametrize("query", ["aftermarket controller ka output voltage kitna hai?",
                                   "battery ka voltage kitna hona chahiye", "headlight ka fuse kitna hona chahiye",
                                   "motor ka resistance kitna hai"])
def test_unrelated_part_questions_are_refused(query):
    e, sid = at_charger_step()
    r = e.turn(sid, query)
    assert r["refused"] and r["say"] == REFUSAL and r["citation"] is None


def test_related_question_still_answered():
    e, sid = at_charger_step()
    r = e.turn(sid, "charging port fuse kitna hona chahiye?")
    assert r["citation"].startswith("DS-1 Manual §3.2")


def test_correction_during_read_back_is_not_a_confirmation():
    e, sid = at_charger_step()
    e.turn(sid, "56.2 volt")
    r = e.turn(sid, "haan sahi, waise 52 volt tha")
    assert r["state"] == "CONFIRM_READING" and "52 volt" in r["say"] and e.sessions[sid].trace == []
    r = e.turn(sid, "haan")
    assert e.sessions[sid].trace[0]["reading"] == "52 volt" and not e.sessions[sid].trace[0]["pass"]


def test_question_with_a_number_is_not_read_back_as_a_reading():
    e, sid = at_charger_step()
    r = e.turn(sid, "48 volt scooter ka charger kitna hona chahiye?")
    assert r["state"] == "AWAIT_READING" and "Aapne" not in r["say"] and r["citation"]


def test_no_specs_before_the_job_starts():
    e = Engine()
    sid = e.new_session().id
    r = e.turn(sid, "thermistor ka resistance kitna hona chahiye")
    assert r["citation"] is None and r["state"] == "INTAKE"


@pytest.mark.parametrize("text", ["fuse reset kiya, 56 volt", "charger restart karke 56 volt"])
def test_reset_word_inside_a_sentence_keeps_the_job(text):
    e, sid = at_charger_step()
    before = len(e.sessions[sid].log)
    e.turn(sid, text)
    assert e.sessions[sid].vehicle_class == "scooter_48v" and len(e.sessions[sid].log) > before


def test_intake_class_needs_a_volt_unit_and_is_announced():
    e = Engine()
    sid = e.new_session().id
    r = run(e, sid, "60 km chalne ke baad scooter charge nahi hota, 48 volt hai", *SAFETY)
    assert e.sessions[sid].vehicle_class == "scooter_48v" and "Gaadi: 48 volt scooter" in r["say"]


@pytest.mark.parametrize("text, cls", [("72 volt e-rickshaw", "unknown"), ("e rickshaw 48 volt", "erickshaw_48v"),
                                       ("5 minute", None), ("60 km", None), ("96 volt", "unknown")])
def test_detect_class(text, cls):
    assert Engine().detect_class(text) == cls


@pytest.mark.parametrize("reading, rejected", [("120 volt", False), ("120.1 volt", True), ("0 volt", False),
                                               ("minus 56 volt", True)])
def test_plausible_bounds_on_charger_step(reading, rejected):
    e, sid = at_charger_step()
    assert e.turn(sid, reading)["rejected"] is rejected


@pytest.mark.parametrize("spoken, unit, expected", [
    ("1,00,000 ohm", "ohm", 100000.0), ("1 lakh ohm", "ohm", 100000.0), ("1 mega ohm", "ohm", 1e6),
    ("100,000 ohm", "kohm", 100.0), ("56 point fifty six volt", "V", 56.56), ("bata do 56 volt", "V", 56.0),
    ("teen chaar volt", "V", None), ("56 volt aur 52 volt", "V", None), ("10 volt", "ohm", None),
    ("0.5 ohm", "V", None), ("10 k", "V", None),
])
def test_number_parsing_edge_cases(spoken, unit, expected):
    got = parse_reading(spoken, unit)
    assert got == (pytest.approx(expected) if expected is not None else None)


def test_open_fuse_said_in_lakh_does_not_pass():
    e, sid = at_charger_step()
    run(e, sid, "56.2 volt", "haan")
    r = run(e, sid, "1,00,000 ohm", "haan")
    assert r["diagnosis"] == "port_fuse_blown"


@pytest.mark.parametrize("cls, reading", [("60 volt scooter", "68 volt"), ("72 volt scooter", "85 volt"),
                                          ("e-rickshaw", "58 volt")])
def test_deny_then_confirm_on_each_class(cls, reading):
    e, sid = at_charger_step(cls)
    run(e, sid, reading, "nahi")
    s = e.sessions[sid]
    assert s.state == "AWAIT_READING" and s.pending_value is None and s.trace == []
    run(e, sid, reading, "haan")
    assert s.trace[0]["pass"] and s.trace[0]["citation"]


@pytest.mark.parametrize("prefix", [[], SAFETY[:2], ["56.2 volt", "haan"], ["56.2 volt", "haan", "0.2 ohm", "haan"]])
def test_naya_job_resets_from_any_point(prefix):
    e, sid = at_charger_step()
    run(e, sid, *prefix)
    r = e.turn(sid, "naya job")
    s = e.sessions[sid]
    assert r["state"] == "INTAKE" and s.trace == [] and s.vehicle_class is None


def test_tree_and_corpus_mismatch_fails_at_startup(tmp_path):
    import json
    from app.engine import DATA_DIR
    corpus = json.loads((DATA_DIR / "corpus_demo_ds1.json").read_text(encoding="utf-8"))
    corpus["vehicle_classes"].append({"id": "scooter_96v", "name": "96 V", "say": "96 volt scooter"})
    p = tmp_path / "c.json"
    p.write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(ValueError, match="spec_by_class"):
        Engine(corpus_path=p)


# ---- second review pass ----------------------------------------------------

@pytest.mark.parametrize("text", ["haan wait kiya", "haan paanch minute wait kiya", "paanch minute ruk gaya",
                                  "haan kar diya, ab kya karna hai", "haan, maine kab ka kar diya"])
def test_natural_completed_answers_are_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize("text", ["ruko", "wait karo", "gloves pehne hain?", "kya karna hai"])
def test_holds_and_questions_still_not_yes(text):
    assert not is_yes(text)


def test_question_at_safety_gets_a_hint():
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    r = e.turn(sid, "key kahan hoti hai")
    assert r["say"].startswith("Pehle haan ya nahi bolo") and r["locked"]


@pytest.mark.parametrize("spoken, unit, expected", [
    ("T1 T2 pe 10 kilo ohm", "kohm", 10.0), ("pin 1 aur 2 ke beech 10 kilo ohm", "kohm", 10.0),
    ("200 milli ohm", "ohm", 0.2), ("200 mΩ", "ohm", 0.2),
])
def test_pin_labels_and_milli(spoken, unit, expected):
    assert parse_reading(spoken, unit) == pytest.approx(expected)


def test_problem_plus_question_at_intake_starts_the_checklist():
    e = Engine()
    sid = e.new_session().id
    r = e.turn(sid, "scooter charge nahi ho raha, charger ka voltage kitna hona chahiye?")
    assert r["state"] == "SAFETY" and r["locked"]


@pytest.mark.parametrize("text", ["56.2 volt hai, range mein hai", "56.2 volt, spec theek"])
def test_reading_mentioning_range_is_still_a_reading(text):
    e, sid = at_charger_step()
    r = e.turn(sid, text)
    assert r["state"] == "CONFIRM_READING" and "56.2 volt" in r["say"]
