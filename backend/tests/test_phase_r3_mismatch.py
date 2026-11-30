"""Phase R3: a yes followed by a different value never confirms the value being read back.

Bug (HEAD 5f5e62c): _on_confirm_class / _on_confirm_reading only check is_yes(t) and not is_question(t), so
"haan 72 volt" at "Aapne 48 volt scooter bola. Sahi hai?" confirms 48 V, and "haanji 560 volt" at
"Aapne 56.2 volt bola. Sahi hai?" confirms 56.2 V.

Required:
- Class read-back: a yes naming another supported class ("haan 60 volt") switches to the 60 V read-back; a yes
  naming an unsupported class ("haan 72 volt", "haanji e-rickshaw hai") gets the class refusal, class cleared,
  state ASK_CLASS. 48 V is never confirmed. Same path as a question naming another class (0a2a65b).
- Reading read-back: not confirmed, state stays CONFIRM_READING, pending_value kept, reply ends with the
  read-back, and every number in the reply comes from the read-back or the corpus. A following plain "haan"
  confirms the original reading.
- A yes that repeats the same value ("haan 48 volt", "haan 56.2 volt", "haan chhappan dashamlav do volt")
  confirms exactly as today. "nahi <value>" is unchanged (replies recorded from HEAD 5f5e62c).

None of the inputs below is swallowed by the echo guard today (all were probed at HEAD 5f5e62c).
"""
import pytest

from test_phase_r2_q import CLASS_RB, CR1, CR2, RB, allowed_numbers, confirmed, kinds, nums
from test_phase_r_b import SOP, drive

from app.engine import CLASS_REFUSAL

CLASS_60_RB = "Aapne 60 volt scooter bola. Sahi hai?"
FIRST_STEP_SAY = ("Theek hai, 48 volt scooter. Sabse pehle sasta check. Charger ko scooter se alag karke mains "
                  "mein lagao. Multimeter DC volt par rakho aur charger plug ke plus aur minus pin par voltage batao.")
REDO = "Theek hai, reading dobara bolo."


def _class_confirmed(e, s):
    return e.sessions[s.id].class_confirmed or bool(kinds(e, s, "vehicle_class_confirmed"))


# ---- 1. CONFIRM_CLASS: yes + another class must NOT confirm 48 V ------------------------------------------------
CLASS_SWITCH = ["haan 60 volt", "हाँ 60 वोल्ट",
                # A bare number is still a class answer on a yes line (review of e4fd0dd).
                "haan 60", "haan saath"]
CLASS_UNSUPPORTED = ["haan 72 volt", "haanji 72 volt hai", "haanji e-rickshaw hai", "हाँ 72 वोल्ट",
                     "हाँजी 72 वोल्ट", "हाँ ७२ वोल्ट",
                     "haan 72", "haanji 72", "हाँ ७२", "haan bahattar", "haan 84", "haan 36", "haan 72 hai"]


@pytest.mark.parametrize("t", CLASS_SWITCH)
def test_yes_with_other_supported_class_switches_readback(t):
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == "48V"
    r = e.turn(s.id, t)
    assert not _class_confirmed(e, s), f"{t!r} CONFIRMED the class ({sess.vehicle_class}): {r['say']!r}"
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == "60V", f"{t!r} -> {sess.state}: {r['say']!r}"
    assert r["say"] == CLASS_60_RB, f"{t!r}: expected the 60 V read-back, got {r['say']!r}"
    # The switched read-back is then confirmed by a plain yes, as 60 V (not 48 V).
    r = e.turn(s.id, "haan")
    assert sess.class_confirmed and sess.vehicle_class == "60V" and r["state"] == "AWAIT_READING", r["say"]


@pytest.mark.parametrize("t", CLASS_UNSUPPORTED)
def test_yes_with_unsupported_class_refuses(t):
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == "48V"
    r = e.turn(s.id, t)
    assert not _class_confirmed(e, s), f"{t!r} CONFIRMED the class ({sess.vehicle_class}): {r['say']!r}"
    assert sess.state == "ASK_CLASS" and sess.vehicle_class is None, f"{t!r} -> {sess.state}: {r['say']!r}"
    assert r["refused"] and r["say"].startswith(CLASS_REFUSAL), f"{t!r}: no class refusal: {r['say']!r}"
    # Saying 48 V again and a plain yes then confirms 48 V.
    e.turn(s.id, "48 volt")
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == "48V"
    r = e.turn(s.id, "haan")
    assert sess.class_confirmed and sess.vehicle_class == "48V" and r["state"] == "AWAIT_READING", r["say"]


@pytest.mark.parametrize("t", ["haan", "haanji", "हाँ", "haan 48 volt", "haan 48 volt hi hai", "हाँ 48 वोल्ट",
                               # A bare number with another unit or no unit is not a class (review finding A).
                               "haan 5 minute ho gaya", "haan 48 volt scooter hai 2 saal purana",
                               "haan 48", "haan 48 hai", "haan adtalis"])
def test_yes_with_same_class_confirms(t):
    e, s = drive(SOP)
    r = e.turn(s.id, t)
    sess = e.sessions[s.id]
    assert sess.class_confirmed and sess.vehicle_class == "48V", f"{t!r} did not confirm 48 V: {r['say']!r}"
    assert r["state"] == "AWAIT_READING" and sess.step_id == "s1_charger" and r["say"] == FIRST_STEP_SAY, r["say"]


def test_nahi_other_supported_class_unchanged():
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    r = e.turn(s.id, "nahi 60 volt")
    assert r["say"] == CLASS_60_RB and not r["refused"], r["say"]
    assert sess.state == "CONFIRM_CLASS" and sess.vehicle_class == "60V" and not _class_confirmed(e, s)


def test_nahi_unsupported_class_unchanged():
    e, s = drive(SOP)
    sess = e.sessions[s.id]
    r = e.turn(s.id, "nahi, 72 volt hai")
    assert r["say"] == CLASS_REFUSAL and r["refused"], r["say"]
    assert sess.state == "ASK_CLASS" and sess.vehicle_class is None and not _class_confirmed(e, s)


# ---- 2. CONFIRM_READING: yes + a different number must NOT confirm ----------------------------------------------
READING_MISMATCH = [
    ("CR1", "haanji 560 volt"), ("CR1", "haan 72 volt"), ("CR1", "haan 65 volt"), ("CR1", "haan 5.62 volt"),
    ("CR1", "हाँजी 560 वोल्ट"), ("CR1", "हाँ ५६० वोल्ट"),
    ("CR1", "haan chhappan volt"),   # normalize_number_speech -> "haan 56 volt"; 56 != 56.2
    ("CR1", "हाँ छप्पन वोल्ट"),       # -> 56
    ("CR2", "haan 2 ohm"), ("CR2", "haan 20 ohm"),
    # Every number in the line counts, not only the first (review finding B).
    ("CR1", "haan pehle 56.2 tha ab 60"), ("CR1", "haan 56.2 se 58.8 volt"),
    ("CR1", "haan 5 minute ho gaya"), ("CR1", "haan do minute"),
    # A unit word that contradicts the pending unit is a mismatch (review finding C).
    ("CR1", "haan 56.2 ohm"), ("CR1", "haan 56.2 kilovolt"), ("CR1", "haan 56.2 milivolt"),
    ("CR1", "haan 56.2 millivolt"), ("CR2", "haan 0.2 volt"), ("CR2", "haan 0.2 kilo ohm"),
]
BASE = {"CR1": CR1, "CR2": CR2}
PENDING = {"CR1": 56.2, "CR2": 0.2}
STEP = {"CR1": "s1_charger", "CR2": "s2_fuse"}


@pytest.mark.parametrize("where,t", READING_MISMATCH)
def test_yes_with_different_number_does_not_confirm(where, t):
    e, s = drive(BASE[where])
    sess = e.sessions[s.id]
    assert sess.state == "CONFIRM_READING" and sess.pending_value == PENDING[where]
    r = e.turn(s.id, t)
    assert not confirmed(e, s, STEP[where]), \
        f"{t!r} CONFIRMED the pending {PENDING[where]} reading: {r['say']!r}"
    assert sess.state == "CONFIRM_READING", f"{t!r} -> {sess.state}: {r['say']!r}"
    assert sess.pending_value == PENDING[where], f"{t!r} changed the pending reading to {sess.pending_value}"
    assert sess.step_id == STEP[where]
    assert r["say"].endswith(RB[where]), f"{t!r}: reply does not end with the read-back: {r['say']!r}"
    extra = nums(r["say"]) - allowed_numbers(e, RB[where])
    assert not extra, f"{t!r}: uncited numbers {extra} in {r['say']!r}"
    # A following plain "haan" confirms the original reading.
    r = e.turn(s.id, "haan")
    conf = confirmed(e, s, STEP[where])
    assert len(conf) == 1, r["say"]
    assert sess.trace[-1]["reading"].startswith(str(PENDING[where])), sess.trace


READING_SAME = [
    ("CR1", "haan"), ("CR1", "haanji"), ("CR1", "हाँ"), ("CR1", "haan 56.2"), ("CR1", "haan 56.2 volt"),
    ("CR1", "haanji 56.2 volt hai"), ("CR1", "हाँ 56.2 वोल्ट"), ("CR1", "haan chhappan dashamlav do volt"),
    ("CR2", "haan"), ("CR2", "haan 0.2 ohm"),
    ("CR1", "haan 56.2 volt hai"), ("CR1", "हाँ ५६.२ वोल्ट"), ("CR1", "haan 56.2 V"),
]


@pytest.mark.parametrize("where,t", READING_SAME)
def test_yes_with_same_number_confirms(where, t):
    e, s = drive(BASE[where])
    r = e.turn(s.id, t)
    conf = confirmed(e, s, STEP[where])
    assert len(conf) == 1, f"{t!r} did not confirm {PENDING[where]}: {r['say']!r}"
    sess = e.sessions[s.id]
    assert sess.state == "AWAIT_READING" and sess.pending_value is None
    assert sess.trace[-1]["reading"].startswith(str(PENDING[where])), sess.trace


@pytest.mark.parametrize("where", ["CR1", "CR2"])
@pytest.mark.parametrize("t", ["nahi 60 volt", "nahi, 72 volt hai"])
def test_nahi_with_number_unchanged(where, t):
    e, s = drive(BASE[where])
    sess = e.sessions[s.id]
    r = e.turn(s.id, t)
    assert r["say"] == REDO, r["say"]
    assert sess.state == "AWAIT_READING" and sess.pending_value is None and sess.step_id == STEP[where]
    assert not confirmed(e, s, STEP[where])
