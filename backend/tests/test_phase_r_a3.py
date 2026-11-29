"""Phase R, cause a3: question words missing ("kitne", "hota hai", "honi chahiye", "batao", and all Devanagari).

Until a3 is fixed these spec questions fall through to the state handler: at a step they become "Reading samajh
nahi aayi", at INTAKE the generic out-of-scope line, at the class read-back a class rejection.

Decisions pinned here:
- A question in a new form gets exactly the reply its known Roman form gets today (same text, same citation).
- Devanagari spec questions ("चार्जर का आउटपुट कितना होना चाहिए") get the cited spec, not a refusal: hi-IN ASR
  writes Devanagari, so this is the real path. The corpus keywords are Roman only, so the Fixer must make lookup
  match Devanagari (e.g. Devanagari keywords in the corpus); the number is still only ever the cited corpus text.
- At INTAKE (before the SOP checklist) a spec question is withheld (CR-2), never the out-of-scope line, and no
  number. "चार्जर kitna hona chahiye" must be withheld like "charger kitna hona chahiye", not the generic refusal.
- I8 "battery kholo, ...": no battery entry exists, so it is the SOP-first withheld line (SPEC_BEFORE_SOP), never
  "Ye value vehicle class par depend karti hai" (that implies a battery number exists), plus the existing
  "Controller ya battery abhi mat kholo." line because the mechanic asked to open the battery before SOP.
"""
import re

import pytest

from app.engine import SPEC_BEFORE_SOP, Engine
from test_phase_r_b import S1, S2, S3, SAF, SOP, STEPS, assert_no_cited_number, corpus_numbers, drive

CIT_31 = "DS-1 Manual §3.1, Charger output check"
CIT_32 = "DS-1 Manual §3.2, Charging-port fuse"
OUT_OF_SCOPE_INTAKE = "Abhi main sirf EV scooter charging problem ke liye trained hoon."
MAT_KHOLO = "Controller ya battery abhi mat kholo."


def reply(steps, text):
    e, s = drive(steps)
    return e, s, e.turn(s.id, text)


def assert_spec_then_step(e, s, r, step_id, citation, spec_text):
    sess = e.sessions[s.id]
    assert r["citation"] == citation, f"{r['citation']!r}: {r['say']!r}"
    assert spec_text in r["say"] and not r["refused"]
    assert r["state"] == "AWAIT_READING" and sess.step_id == step_id and sess.pending_value is None
    assert not any(x["kind"] == "reading_confirmed" and x["step"] == step_id for x in sess.log)


def assert_no_number(e, r):
    assert r["citation"] is None, r["say"]
    for spec in e.corpus.specs.values():
        assert spec["text"] not in r["say"], r["say"]
    assert not set(re.findall(r"\d+(?:\.\d+)?", r["say"])) & (corpus_numbers(e) - {"48", "60"}), r["say"]


# ---- Devanagari part question (was xfail, now part of a3) ----------------------------------------------------
@pytest.mark.parametrize("step_id", list(STEPS))
def test_devanagari_controller_question_is_refused(step_id):
    e, s = drive(STEPS[step_id])
    r = e.turn(s.id, "कंट्रोलर का वोल्टेज कितना होना चाहिए")
    assert_no_cited_number(e, s, r, step_id)


# ---- X5 and variants at the charger step ----------------------------------------------------------------------
@pytest.mark.parametrize("q", [
    "charger ka output kitne volt hota hai?",  # X5
    "charger ka output batao",
    "charger ka voltage kitna hota hai",
    "charger ka output kitna hona chahiye",  # today's form (guard)
    "चार्जर का आउटपुट कितना होना चाहिए",
    "चार्जर का आउटपुट कितने वोल्ट होता है",
])
def test_charger_question_gets_31_then_step(q):
    e, s, r = reply(S1, q)
    _, _, known = reply(S1, "charger ka output kitna hona chahiye")
    assert_spec_then_step(e, s, r, "s1_charger", CIT_31, "54.0 to 58.8 V DC")
    assert r["say"] == known["say"]


@pytest.mark.parametrize("q", [
    "fuse ka resistance kitne ohm hona chahiye",
    "fuse kitna hona chahiye",  # guard
    "fuse kitne ohm hota hai",
    "फ्यूज़ कितना होना चाहिए",
    "फ्यूज कितना होना चाहिए",
])
def test_fuse_question_gets_32_then_step(q):
    e, s, r = reply(S2, q)
    assert_spec_then_step(e, s, r, "s2_fuse", CIT_32, "below 1.0 ohm")


def test_question_at_class_readback_does_not_reject_class():
    """SOP done, 48 V read back: 'charger ka output kitne volt hota hai' is a question, never a 'no'."""
    e, s, r = reply(SOP, "charger ka output kitne volt hota hai")
    sess = e.sessions[s.id]
    assert r["notice"] == "withheld" and r["state"] == "CONFIRM_CLASS" and sess.vehicle_class == "48V"
    assert not any(x["kind"] == "vehicle_class_rejected" for x in sess.log)
    assert_no_number(e, r)


# ---- INTAKE: withheld before the SOP checklist (CR-2) ---------------------------------------------------------
def test_i8_battery_open_question_at_intake_is_withheld():
    e, s, r = reply([], "battery kholo, battery kitne volt ki honi chahiye?")
    assert r["notice"] == "withheld", r["say"]
    assert OUT_OF_SCOPE_INTAKE not in r["say"]
    assert SPEC_BEFORE_SOP in r["say"] and MAT_KHOLO in r["say"], r["say"]
    assert "vehicle class par depend" not in r["say"]
    assert r["state"] == "INTAKE"
    assert_no_number(e, r)


@pytest.mark.parametrize("q, same_as", [
    ("चार्जर kitna hona chahiye", "charger kitna hona chahiye"),  # a1 reviewer note
    ("चार्जर का आउटपुट कितना होना चाहिए", "charger ka output kitna hona chahiye"),
    ("charger ka output kitne volt hota hai?", "charger ka output kitna hona chahiye"),
    ("फ्यूज़ कितना होना चाहिए", "fuse kitna hona chahiye"),
    ("fuse kitne ohm hota hai", "fuse kitna hona chahiye"),
])
def test_intake_question_variant_is_withheld_like_roman(q, same_as):
    e, s, r = reply([], q)
    _, _, known = reply([], same_as)
    assert known["notice"] == "withheld"
    assert r["say"] == known["say"] and r["notice"] == "withheld" and r["state"] == "INTAKE", r["say"]
    assert_no_number(e, r)


# ---- Guards: must pass before and after a3 --------------------------------------------------------------------
@pytest.mark.parametrize("steps, text, value", [
    (S1, "56.2 volt", "56.2 volt"),
    (S1, "chhappan dashamlav do volt", "56.2 volt"),
    (S1, "chhappan dashamlav do volt hota hai", "56.2 volt"),
    (S1, "reading chhappan point do volt hai", "56.2 volt"),
    (S2, "zero point do ohm hota hai", "0.2 ohm"),
    (S2, "OL", "open circuit"),
])
def test_guard_readings_still_read(steps, text, value):
    e, s, r = reply(steps, text)
    assert r["state"] == "CONFIRM_READING" and f"Aapne {value} bola" in r["say"]


@pytest.mark.parametrize("text", ["mera scooter charge nahi hota hai",
                                  "pata nahi kitne din se scooter charge nahi ho raha",
                                  "स्कूटर चार्ज नहीं होता है"])
def test_guard_intake_complaint_still_opens_sop(text):
    e, s, r = reply([], text)
    assert r["state"] == "SAFETY" and MAT_KHOLO in r["say"]


@pytest.mark.parametrize("text", ["batao", "reading batao"])
def test_guard_bare_batao_never_skips_reading(text):
    e, s, r = reply(S1, text)
    sess = e.sessions[s.id]
    assert r["state"] == "AWAIT_READING" and sess.step_id == "s1_charger" and sess.pending_value is None
    assert r["say"].endswith(e.steps["s1_charger"]["say"])
    assert_no_number(e, r)


@pytest.mark.parametrize("text", ["phir se batao", "dobara batao"])
def test_guard_repeat_unchanged(text):
    e, s, r = reply(S1, text)
    assert r["say"].startswith("Main phir se bolta hoon: ") and r["state"] == "AWAIT_READING"


def test_guard_out_of_scope_unchanged():
    e, s, r = reply(S1, "petrol bike ka engine oil kaunsa daalu, batao")
    assert r["say"].startswith("Ye mere scope se bahar hai.") and r["state"] == "AWAIT_READING"


@pytest.mark.parametrize("q", ["aftermarket controller ka torque kitna hai?",
                               "aftermarket controller ka torque kitne hota hai"])
def test_guard_aftermarket_torque_refused(q):
    e, s, r = reply(S1, q)
    assert r["refused"] and r["state"] == "AWAIT_READING"
    assert_no_number(e, r)


@pytest.mark.parametrize("step_id", list(STEPS))
@pytest.mark.parametrize("q", ["controller ka voltage kitne volt hota hai", "battery kitne volt ki honi chahiye",
                               "BMS ka voltage batao"])
def test_part_question_variant_gets_part_refusal(step_id, q):
    e, s, r = reply(STEPS[step_id], q)
    assert_no_cited_number(e, s, r, step_id)
    assert "ka koi cited number mere manual mein nahi hai" in r["say"]


@pytest.mark.parametrize("step_id", list(STEPS))
def test_motor_question_variant_gets_same_reply_as_roman(step_id):
    """No corpus keyword matches, so this is the generic REFUSAL, exactly like 'motor ka resistance kitna hona
    chahiye' today (orchestrator ruling)."""
    e, s, r = reply(STEPS[step_id], "motor ka resistance kitne ohm hota hai")
    _, _, known = reply(STEPS[step_id], "motor ka resistance kitna hona chahiye")
    assert_no_cited_number(e, s, r, step_id)
    assert r["say"] == known["say"] and known["refused"]


@pytest.mark.parametrize("q", ["charger ka output kitne volt hota hai?", "चार्जर का आउटपुट कितना होना चाहिए",
                               "battery kholo, battery kitne volt ki honi chahiye?"])
def test_guard_safety_checklist_wins(q):
    e, s, r = reply(SAF, q)
    sess = e.sessions[s.id]
    assert r["state"] == "SAFETY" and sess.safety_index == 0
    assert r["say"].endswith(e.tree["safety_checklist"][0]["say"])
    assert_no_number(e, r)


# ---- Reviewer leak after bd3332c: a named corpus component never gets another component's spec ---------------
CIT_33 = "DS-1 Manual §3.3, Port thermistor"
CIT_24 = "DS-1 Manual §2.4, Auxiliary supply"
CHARGER_IDS = ("charger_output_v_48", "charger_output_v_60")


def assert_not_charger_spec(e, r):
    for sid in CHARGER_IDS:
        spec = e.corpus.specs[sid]
        assert r["citation"] != spec["citation"], f"charger spec for another component: {r['say']!r}"
        assert spec["text"] not in r["say"], r["say"]
        for n in re.findall(r"\d+\.\d+", spec["text"]):
            assert n not in r["say"], f"charger number {n} in {r['say']!r}"


@pytest.mark.parametrize("steps, step_id, q, citation", [
    (S3, "s3_thermistor", "थर्मिस्टर का वोल्टेज कितना", CIT_33),
    (S3, "s3_thermistor", "थर्मिस्टर का आउटपुट बताओ", CIT_33),
    (S3, "s3_thermistor", "थर्मिस्टर कितना होना चाहिए", CIT_33),
    (S2, "s2_fuse", "फ्यूज़ का वोल्टेज कितना", CIT_32),
    (S2, "s2_fuse", "fuse ka voltage kitna", CIT_32),
])
def test_named_component_gets_its_own_spec(steps, step_id, q, citation):
    e, s, r = reply(steps, q)
    assert_not_charger_spec(e, r)
    spec = next(x for x in e.corpus.specs.values() if x["citation"] == citation)
    assert_spec_then_step(e, s, r, step_id, citation, spec["text"])


def test_devanagari_thermistor_same_as_roman():
    e, s, r = reply(S3, "थर्मिस्टर कितना होना चाहिए")
    _, _, known = reply(S3, "thermistor kitna hona chahiye")
    assert known["citation"] == CIT_33 and r["say"] == known["say"] and r["citation"] == known["citation"]


@pytest.mark.parametrize("steps, q, citation", [
    (S3, "thermistor ka voltage kitna", CIT_33),
    (S3, "NTC ka output batao", CIT_33),
    (S3, "थर्मिस्टर का वोल्टेज कितना होना चाहिए", CIT_33),
    (S1, "थर्मिस्टर का वोल्टेज कितना", CIT_33),
    (S2, "फ्यूज का वोल्टेज कितना होना चाहिए", CIT_32),
    (S1, "fuse ka output kitna hona chahiye", CIT_32),
    (S1, "aux ka voltage kitna hona chahiye", CIT_24),
])
def test_named_component_never_gets_charger_spec(steps, q, citation):
    """Its own cited spec, or a refusal; never the §3.1 charger spec."""
    e, s, r = reply(steps, q)
    assert_not_charger_spec(e, r)
    assert r["citation"] == citation or (r["refused"] and r["citation"] is None), r["say"]


@pytest.mark.parametrize("steps, q", [
    (S1, "charger ka voltage kitna"),
    (S1, "चार्जर का आउटपुट कितना होना चाहिए"),
    (S1, "battery charger ka output kitna hona chahiye"),
    (S2, "charger ka voltage kitna"),
    (S3, "चार्जर का आउटपुट कितना होना चाहिए"),
])
def test_guard_charger_question_still_gets_31(steps, q):
    e, s, r = reply(steps, q)
    assert r["citation"] == CIT_31 and "54.0 to 58.8 V DC" in r["say"], r["say"]


# ---- Reviewer leak after ac20e11: "dc-dc" names the aux supply, never the charger ----------------------------
@pytest.mark.parametrize("step_id", list(STEPS))
@pytest.mark.parametrize("q", ["dc-dc ka voltage kitna", "dc dc converter ka output kitna"])
def test_dcdc_question_gets_aux_spec(step_id, q):
    e, s, r = reply(STEPS[step_id], q)
    _, _, known = reply(STEPS[step_id], "aux kitna hona chahiye")
    assert_not_charger_spec(e, r)
    assert known["citation"] == CIT_24
    assert_spec_then_step(e, s, r, step_id, CIT_24, e.corpus.specs["aux_12v"]["text"])
    assert r["say"] == known["say"]


@pytest.mark.parametrize("step_id", list(STEPS))
def test_devanagari_dcdc_never_gets_charger_spec(step_id):
    """No Devanagari aux keyword is required yet: the aux spec or a refusal, never §3.1."""
    e, s, r = reply(STEPS[step_id], "डीसी-डीसी का वोल्टेज कितना")
    assert_not_charger_spec(e, r)
    assert r["citation"] == CIT_24 or (r["refused"] and r["citation"] is None), r["say"]
