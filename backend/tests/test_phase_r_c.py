"""Phase R, cause c: after a cited spec answer, repeat the current prompt (refusals already do, via _then_prompt).

Decisions pinned here:
- At a step (AWAIT_READING) a spec question gets the corpus spec text EXACTLY as written (numbers unchanged), with
  its citation unchanged, THEN the current step prompt, once. State, step and pending reading are unchanged.
- At a reading read-back (CONFIRM_READING, e.g. 56.2 pending) a spec question is not an answer. Today it falls into
  _on_confirm_reading, which treats it as "not yes": the pending 56.2 is dropped and "Theek hai, reading dobara
  bolo." is said, with no spec. Right: the cited spec text, then the read-back question "Aapne 56.2 volt bola.
  Sahi hai?", state CONFIRM_READING and 56.2 still pending; "haan" afterwards confirms it as usual.
- say_spoken covers the whole combined reply (spec part and prompt part), with every digit run kept.
- Echo guard: the step prompt is in the last reply now, so a real reading said next must still be read, not
  swallowed as an echo of the combined reply.
"""
import pytest

from app.engine import (CLASS_QUESTION, OUT_OF_SCOPE_REPLY, REFUSAL, REPEAT_LEAD, SPEC_BEFORE_SOP, ECHO_REPLY,
                        Engine)
from app.spoken import to_spoken
from test_1g_spoken import check_reply
from test_phase_r_b import S1, S2, S3, SAF, SOP, drive

CR1 = S1 + ["56.2 volt"]
CR2 = S2 + ["0.2 ohm"]
READBACK_562 = "Aapne 56.2 volt bola. Sahi hai?"


def spec(e, sid):
    return e.corpus.specs[sid]


def assert_spec_then_step(e, s, r, step_id, sid):
    sess = e.sessions[s.id]
    sp, prompt = spec(e, sid), e.steps[step_id]["say"]
    assert r["citation"] == sp["citation"], f"{r['citation']!r}: {r['say']!r}"
    assert not r["refused"] and r["notice"] is None, r["say"]
    assert r["say"].startswith(sp["text"]), f"spec text not verbatim at start: {r['say']!r}"
    assert r["say"].endswith(prompt), f"current step not repeated after the spec: {r['say']!r}"
    assert r["say"].count(prompt) == 1, r["say"]
    assert r["say"] == f"{sp['text']} {prompt}", r["say"]
    assert r["state"] == "AWAIT_READING" and r["awaiting"] == "reading"
    assert sess.step_id == step_id and sess.pending_value is None
    assert not any(x["kind"] == "reading_confirmed" and x["step"] == step_id for x in sess.log)
    # The corpus entry itself is untouched.
    fresh = Engine().corpus.specs[sid]
    assert sp["text"] == fresh["text"] and sp["citation"] == fresh["citation"]
    check_reply(r, f"spec+step {sid}")
    assert to_spoken(prompt) in r["say_spoken"], f"step missing from say_spoken: {r['say_spoken']!r}"


# ---- F2 and the same pattern at every step --------------------------------------------------------------------
@pytest.mark.parametrize("steps,step_id,q,sid", [
    (S2, "s2_fuse", "fuse kitna hona chahiye", "port_fuse_ohm"),  # F2
    (S1, "s1_charger", "charger ka output kitna hona chahiye", "charger_output_v_48"),
    (S3, "s3_thermistor", "thermistor kitna hona chahiye", "port_thermistor_kohm"),
    (S2, "s2_fuse", "aux kitna hona chahiye", "aux_12v"),
    (S1, "s1_charger", "aux ka voltage kitna hona chahiye", "aux_12v"),
    (S1, "s1_charger", "चार्जर का आउटपुट कितना होना चाहिए", "charger_output_v_48"),
    (S3, "s3_thermistor", "fuse kitna hona chahiye", "port_fuse_ohm"),  # another step's spec: still this step after
])
def test_spec_answer_then_current_step(steps, step_id, q, sid):
    e, s = drive(steps)
    r = e.turn(s.id, q)
    assert_spec_then_step(e, s, r, step_id, sid)


def test_spec_answer_logs_nothing_pending_and_flow_continues():
    e, s = drive(S2)
    e.turn(s.id, "fuse kitna hona chahiye")
    r = e.turn(s.id, "0.2 ohm")
    assert r["state"] == "CONFIRM_READING" and e.sessions[s.id].pending_value == 0.2, r["say"]
    r = e.turn(s.id, "haan")
    assert r["state"] == "AWAIT_READING" and e.sessions[s.id].step_id == "s3_thermistor", r["say"]


# ---- At a reading read-back: spec, then the read-back question; the pending reading is kept -------------------
@pytest.mark.parametrize("q,sid", [
    ("charger ka output kitna hona chahiye", "charger_output_v_48"),
    ("चार्जर का आउटपुट कितना होना चाहिए", "charger_output_v_48"),
    ("fuse kitna hona chahiye", "port_fuse_ohm"),
])
def test_spec_question_at_readback_keeps_pending(q, sid):
    e, s = drive(CR1)
    r = e.turn(s.id, q)
    sess, sp = e.sessions[s.id], spec(e, sid)
    assert r["say"] == f"{sp['text']} {READBACK_562}", r["say"]
    assert r["citation"] == sp["citation"] and not r["refused"]
    assert r["state"] == "CONFIRM_READING" and r["awaiting"] == "yes_no"
    assert sess.pending_value == 56.2 and sess.step_id == "s1_charger"
    assert not any(x["kind"] == "reading_confirmed" for x in sess.log)
    check_reply(r, "spec+readback")
    r = e.turn(s.id, "haan")
    assert r["state"] == "AWAIT_READING" and sess.step_id == "s2_fuse", r["say"]
    assert sess.trace[-1]["reading"].startswith("56.2"), sess.trace


# ---- Echo guard: a real reading after the combined reply is still read -----------------------------------------
@pytest.mark.parametrize("steps,q,reading,value", [
    (S1, "charger ka output kitna hona chahiye", "56.2 volt", 56.2),
    (S1, "charger ka output kitna hona chahiye", "54 volt", 54.0),
    (S2, "fuse kitna hona chahiye", "0.2 ohm", 0.2),
    (S2, "fuse kitna hona chahiye", "1 ohm", 1.0),
    (S3, "thermistor kitna hona chahiye", "10 kilo ohm", 10.0),
    (S3, "thermistor kitna hona chahiye", "11 kilo-ohm", 11.0),
])
def test_reading_after_combined_reply_is_not_an_echo(steps, q, reading, value):
    e, s = drive(steps)
    e.turn(s.id, q)
    r = e.turn(s.id, reading)
    assert not r["say"].startswith(ECHO_REPLY), r["say"]
    assert r["state"] == "CONFIRM_READING" and e.sessions[s.id].pending_value == pytest.approx(value), r["say"]


def test_echo_of_combined_reply_is_still_ignored():
    e, s = drive(S2)
    r = e.turn(s.id, "fuse kitna hona chahiye")
    r2 = e.turn(s.id, r["say"])
    assert r2["say"].startswith(ECHO_REPLY) and e.sessions[s.id].pending_value is None, r2["say"]


# ---- Guards: must pass now and after the fix -------------------------------------------------------------------
@pytest.mark.parametrize("steps,step_id", [(S1, "s1_charger"), (S2, "s2_fuse"), (S3, "s3_thermistor")])
def test_refusal_ends_with_step_once(steps, step_id):
    e, s = drive(steps)
    r = e.turn(s.id, "aftermarket controller ka torque kitna hai?")
    prompt = e.steps[step_id]["say"]
    assert r["refused"] and r["say"].endswith(prompt) and r["say"].count(prompt) == 1, r["say"]
    e2, s2 = drive(steps)
    r = e2.turn(s2.id, "horn ka torque kitna hona chahiye")
    if r["refused"]:
        assert r["say"] == f"{REFUSAL} {prompt}", r["say"]


@pytest.mark.parametrize("steps,step_id", [(S1, "s1_charger"), (S2, "s2_fuse")])
def test_part_refusal_unchanged(steps, step_id):
    e, s = drive(steps)
    r = e.turn(s.id, "controller ka voltage kitna hona chahiye?")
    prompt = e.steps[step_id]["say"]
    assert r["say"] == ("Controller ka koi cited number mere manual mein nahi hai. Main andaza nahi lagaunga. "
                        + prompt), r["say"]
    assert r["refused"] and r["citation"] is None


def test_withheld_before_sop_unchanged():
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"] == SPEC_BEFORE_SOP and r["citation"] is None and r["notice"] == "withheld"


def test_withheld_while_locked_unchanged():
    e, s = drive(SAF)
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"].startswith("Diagnostic steps abhi locked hain. Pehle safety. ") and r["citation"] is None


def test_withheld_at_class_readback_unchanged():
    e, s = drive(SOP)
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"] == "Pehle vehicle class confirm karo. Aapne 48 volt scooter bola. Sahi hai?" \
        or r["say"].startswith("Pehle vehicle class confirm karo. Aapne "), r["say"]
    assert r["citation"] is None and r["notice"] == "withheld" and r["state"] == "CONFIRM_CLASS"


def test_withheld_before_class_unchanged():
    e, s = drive(["scooter charge nahi ho raha", "haan", "haan", "haan", "haan"])
    assert e.sessions[s.id].state == "ASK_CLASS"
    r = e.turn(s.id, "fuse kitna hona chahiye")
    assert r["say"] == "Spec ki value vehicle class confirm hone ke baad hi bataunga. " + CLASS_QUESTION, r["say"]
    assert r["citation"] is None


@pytest.mark.parametrize("steps,reading,value", [(S1, "56.2 volt", 56.2), (S2, "0.2 ohm", 0.2)])
def test_readings_still_read(steps, reading, value):
    e, s = drive(steps)
    r = e.turn(s.id, reading)
    assert r["state"] == "CONFIRM_READING" and e.sessions[s.id].pending_value == value, r["say"]


def test_repeat_unchanged():
    e, s = drive(S2)
    r = e.turn(s.id, "phir se bolo")
    assert r["say"] == REPEAT_LEAD + e.steps["s2_fuse"]["say"]
    e, s = drive(CR1)
    r = e.turn(s.id, "kya bola?")
    assert r["say"] == REPEAT_LEAD + READBACK_562 and e.sessions[s.id].pending_value == 56.2


def test_out_of_scope_unchanged():
    e, s = drive(S1)
    r = e.turn(s.id, "accha bhai, petrol bike ka engine oil kaunsa daalu?")
    assert r["say"] == OUT_OF_SCOPE_REPLY + e.steps["s1_charger"]["say"]
