"""Sub-phase 1A tests: C6 mode label, C2 plausible bounds, spoken-number normaliser.

Known bugs are marked xfail(strict=True) so the suite stays green and each bug stays visible.
"""
import json
import math

import pytest
from fastapi.testclient import TestClient

from app import providers
from app.engine import Engine, normalize_number_speech, parse_reading
from app.main import app

SAFETY = ["48 volt scooter charge nahi ho raha", "haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain",
          "haan 5 minute ho gaya", "haan"]  # last "haan" confirms the 48 V class read-back
TO_STEP = {"V": [], "ohm": ["56.2 volt", "haan"], "kohm": ["56.2 volt", "haan", "0.2 ohm", "haan"]}
REJECT = "Ye reading possible nahi lagti, dobara measure karo."


def at_step(unit):
    e = Engine()
    sid = e.new_session().id
    for line in SAFETY + TO_STEP[unit]:
        e.turn(sid, line)
    s = e.sessions[sid]
    assert s.state == "AWAIT_READING"
    return e, sid, s


# ---- C6: /api/health mode_label ------------------------------------------------

def test_health_keyless_label(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["speech_mode"] == "KEYLESS"
    assert body["mode_label"] == "KEYLESS mode, Sarvam key not set"


def test_health_with_key_label(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-test-value")
    body = TestClient(app).get("/api/health").json()
    assert body["speech_mode"] == "SARVAM"
    assert body["mode_label"] == "Sarvam voice on (bulbul:v4-flash), browser fallback"  # 1G


def test_mode_label_reads_env_at_call_time(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert providers.mode_label() == "KEYLESS mode, Sarvam key not set"
    monkeypatch.setenv("SARVAM_API_KEY", "x")
    assert providers.mode_label() == "Sarvam voice on (bulbul:v4-flash), browser fallback"  # 1G
    monkeypatch.setenv("SARVAM_API_KEY", "")  # empty key counts as no key
    assert providers.mode_label() == "KEYLESS mode, Sarvam key not set"


def test_index_served_keyless(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert TestClient(app).get("/").status_code == 200


# ---- C2: corpus plausible bounds ---------------------------------------------

def test_every_spec_has_plausible_bound():
    for spec in Engine().corpus.specs.values():
        assert spec["plausible_min"] <= spec["min"] <= spec["max"] <= spec["plausible_max"], spec["id"]
        assert spec["plausible_note"].startswith("sanity bound, not a spec:"), spec["id"]
        assert spec["citation"]


@pytest.mark.parametrize("unit,line", [
    ("V", "500 volt"), ("V", "99999999 volt"), ("V", "80.0001 volt"),
    ("ohm", "10.1 k"), ("ohm", "20000 ohm"),
    ("kohm", "1001 k"), ("kohm", "5000 kilo ohm"),
])
def test_out_of_bound_reading_is_rejected(unit, line):
    e, sid, s = at_step(unit)
    before, trace_before = len(s.log), list(s.trace)
    r = e.turn(sid, line)
    assert r["say"].startswith(REJECT)
    assert r["state"] == "AWAIT_READING" and r["awaiting"] == "reading"
    assert "Sahi hai?" not in r["say"] and s.pending_value is None
    assert s.trace == trace_before
    rejected = [x for x in s.log[before:] if x["kind"] == "reading_rejected"]
    assert len(rejected) == 1 and rejected[0]["note"].startswith("sanity bound, not a spec:")
    json.dumps(s.log, allow_nan=False)


@pytest.mark.parametrize("unit,line,shown", [
    ("V", "80 volt", "80 volt"), ("V", "0 volt", "0 volt"),
    ("ohm", "10 k", "10000 ohm"), ("ohm", "0 ohm", "0 ohm"),
    ("kohm", "1000 k", "1000 kilo-ohm"), ("kohm", "0 k", "0 kilo-ohm"),
])
def test_bound_edges_are_inclusive_and_read_back(unit, line, shown):
    e, sid, s = at_step(unit)
    r = e.turn(sid, line)
    assert r["state"] == "CONFIRM_READING" and r["say"] == f"Aapne {shown} bola. Sahi hai?"


@pytest.mark.parametrize("unit", ["ohm", "kohm"])
@pytest.mark.parametrize("line", ["OL aa raha", "open hai", "infinity"])
def test_open_circuit_skips_bound(unit, line):
    e, sid, s = at_step(unit)
    r = e.turn(sid, line)
    assert r["say"] == "Aapne open circuit bola. Sahi hai?"
    assert not any(x["kind"] == "reading_rejected" for x in s.log)
    json.dumps(s.log, allow_nan=False)


def test_in_bound_reading_goes_to_read_back():
    e, sid, s = at_step("V")
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING" and r["say"] == "Aapne 56.2 volt bola. Sahi hai?"


def test_rejected_then_valid_reading_proceeds():
    e, sid, s = at_step("V")
    assert e.turn(sid, "500 volt")["say"].startswith(REJECT)
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING"
    r = e.turn(sid, "haan")
    assert r["step_id"] == "s2_fuse" and len(s.trace) == 1 and s.trace[0]["reading"] == "56.2 volt"


def test_repeated_rejections_never_advance():
    e, sid, s = at_step("V")
    for _ in range(5):
        assert e.turn(sid, "999 volt")["state"] == "AWAIT_READING"
    assert s.trace == [] and sum(x["kind"] == "reading_rejected" for x in s.log) == 5


def test_new_reading_during_confirm_is_not_compared():
    """In CONFIRM_READING an out-of-bound number is not a 'haan': nothing is compared, ask again."""
    e, sid, s = at_step("V")
    e.turn(sid, "56.2 volt")
    r = e.turn(sid, "999 volt")
    assert r["state"] == "AWAIT_READING" and s.trace == [] and s.pending_value is None


def test_haan_while_awaiting_reading_is_not_a_reading():
    e, sid, s = at_step("V")
    r = e.turn(sid, "haan")
    assert r["state"] == "AWAIT_READING" and r["say"].startswith("Reading samajh nahi aayi")


def test_full_flow_with_spoken_numbers():
    e, sid, s = at_step("V")
    for line in ["chhappan point do volt", "haan", "point do ohm", "haan", "das point do kilo ohm", "haan"]:
        r = e.turn(sid, line)
    assert [t["reading"] for t in s.trace] == ["56.2 volt", "0.2 ohm", "10.2 kilo-ohm"]
    assert r["diagnosis"] == "escalate_bms"
    json.dumps(s.log, allow_nan=False)


# ---- Normaliser --------------------------------------------------------------

@pytest.mark.parametrize("text,unit,expected", [
    ("56 point 2 volt", "V", 56.2),
    ("56 dashamlav 2", "V", 56.2),
    ("56 दशमलव 2", "V", 56.2),
    ("छप्पन दशमलव दो", "V", 56.2),
    ("chhappan point do", "V", 56.2),
    ("das point do kilo ohm", "kohm", 10.2),
    ("point do paanch", "V", 0.25),
    ("५६.२", "V", 56.2),
    ("5६.२", "V", 56.2),
    ("56 पॉइंट 2 वोल्ट", "V", 56.2),
    ("56,2", "V", 56.2),
    ("point 2", "V", 0.2),
    ("unchaas", "V", 49.0),
    ("chhiyaasi", "V", 86.0),
    ("sau", "V", 100.0),
    ("do sau", "V", 200.0),
    ("ek sau das", "V", 110.0),
    ("pachpan point aath", "V", 55.8),
    ("56 point do paanch", "V", 56.25),
    ("10200 ohm", "kohm", 10.2),
    ("10 k", "kohm", 10.0),
    ("2 k", "ohm", 2000.0),
    ("do baar check kiya 56 volt", "V", 56.0),
])
def test_normaliser_values(text, unit, expected):
    assert parse_reading(text, unit) == pytest.approx(expected)


def test_normalize_number_speech_output():
    assert normalize_number_speech("chhappan point do volt") == "56.2 volt"
    assert normalize_number_speech("56 वोल्ट") == "56 volt"
    # with literal digits present, a stray number word in the sentence is left alone
    assert normalize_number_speech("do baar check kiya 56 volt") == "do baar check kiya 56 volt"


@pytest.mark.parametrize("text", ["point point", "dashamlav", "", "kuch nahi", "nan", "inf", "😀",
                                  "haan", "fifty six", pytest.param("x" * 200_000, id="long"), None])
def test_garbled_input_returns_none(text):
    for unit in ("V", "ohm", "kohm"):
        assert parse_reading(text, unit) is None
    normalize_number_speech(text)  # never crashes


@pytest.mark.parametrize("text", ["point point", "dashamlav", "", "kuch nahi", "😀😀", pytest.param("x" * 50_000, id="long"),
                                  "56..2.3 ,,, point", "।।।", "​‍"])
def test_garbled_input_through_engine_never_crashes(text):
    e, sid, s = at_step("V")
    r = e.turn(sid, text)
    assert r["state"] in ("AWAIT_READING", "CONFIRM_READING")
    json.dumps(s.log, allow_nan=False)


def test_spec_question_with_bata_do_is_answered():
    e, sid, s = at_step("V")
    r = e.turn(sid, "fuse ka resistance kitna hai, bata do")
    assert r["citation"].startswith("DS-1 Manual §3.2") and not r["refused"]
    assert r["state"] == "AWAIT_READING" and s.pending_value is None


# ---- Bugs found while trying to break it (xfail strict) -----------------------

@pytest.mark.parametrize("text", ["-56 volt", "minus 56 volt", "ऋण 56 volt", "minus chhappan volt"])
def test_negative_reading_keeps_sign_and_is_rejected(text):
    assert parse_reading(text, "V") == -56.0
    e, sid, s = at_step("V")
    r = e.turn(sid, text)
    assert r["say"].startswith("Ye reading possible nahi lagti") and s.trace == []


def test_thousands_separator():
    assert parse_reading("1,000 ohm", "ohm") == 1000.0
    assert parse_reading("1,00,000 ohm", "ohm") == 100000.0
    assert parse_reading("10,200 ohm", "kohm") == pytest.approx(10.2)
    assert parse_reading("56,2 volt", "V") == 56.2  # decimal comma still works


@pytest.mark.parametrize("text,expected", [("ek hazaar ohm", 1000.0), ("das hazaar do sau ohm", 10200.0),
                                           ("10 hazaar ohm", 10000.0), ("दस हज़ार ohm", 10000.0),
                                           ("ek hazaar paanch ohm", 1005.0)])
def test_hazaar_multiplies_by_1000(text, expected):
    assert parse_reading(text, "ohm") == expected


def test_hazaar_on_kohm_step():
    assert parse_reading("das hazaar do sau ohm", "kohm") == pytest.approx(10.2)
    assert parse_reading("hazaar ohm", "ohm") is None  # scale word alone is not a number


@pytest.mark.parametrize("text,expected", [("99 ohm", 0.099), ("0.3 ohm", 0.0003), ("100 ohm", 0.1),
                                           ("10200 ohm", 10.2), ("10.2 k", 10.2), ("10.2 kilo ohm", 10.2),
                                           ("10.2", 10.2)])
def test_explicit_ohm_on_kohm_step(text, expected):
    assert parse_reading(text, "kohm") == pytest.approx(expected)


def test_number_wins_over_open_word():
    assert parse_reading("connector open karke 10.2 k aaya", "kohm") == 10.2
    assert math.isinf(parse_reading("OL aa raha hai", "kohm"))
    assert math.isinf(parse_reading("open hai, do baar dekha", "ohm"))  # number words don't override OL


@pytest.mark.xfail(strict=True, reason="filler 'ek minute ruko' becomes a 1 volt reading")
def test_bug_filler_number_word_becomes_reading():
    e, sid, s = at_step("V")
    r = e.turn(sid, "ek minute ruko")
    assert r["state"] == "AWAIT_READING"


@pytest.mark.xfail(strict=True, reason="spec question with digits is treated as a reading; aux_12v spec unreachable")
@pytest.mark.parametrize("q", ["12v aux ka voltage kitna hona chahiye",
                               "48 volt scooter ka charger output kitna hona chahiye"])
def test_bug_question_with_digits_is_treated_as_reading(q):
    e, sid, s = at_step("V")
    r = e.turn(sid, q)
    assert r["citation"] is not None and r["state"] == "AWAIT_READING"


@pytest.mark.parametrize("text", ["56..2 volt", "56 . 2 volt", "56।2 volt", "56.2.3 volt", "५६..२ volt"])
def test_malformed_decimal_asks_again(text):
    assert parse_reading(text, "V") is None
    e, sid, s = at_step("V")
    r = e.turn(sid, text)
    assert r["say"].startswith("Reading samajh nahi aayi") and r["state"] == "AWAIT_READING"


@pytest.mark.parametrize("text,expected", [("56.2 volt", 56.2), ("56.2 volt.", 56.2), ("५६.२", 56.2)])
def test_clean_decimal_still_parses(text, expected):
    assert parse_reading(text, "V") == expected
