"""Phase R, cause a1: "charge" spelling and script variants at intake.

Each variant must open the SOP checklist exactly like "scooter charge nahi ho raha".
"""
import pytest

from app.engine import CLASS_REFUSAL, Engine

KEYS = ("state", "say", "locked", "notice", "awaiting", "sop_done", "refused", "citation", "step_id")
OUT_OF_SCOPE = "Abhi main sirf EV scooter charging problem ke liye trained hoon."


def first_turn(text):
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, text)
    return e, s, r


def same_as(reference, text):
    _, _, ref = first_turn(reference)
    e, s, r = first_turn(text)
    for k in KEYS:
        assert r[k] == ref[k], f"{text!r}: {k} = {r[k]!r}, expected {ref[k]!r}"
    assert any(x["kind"] == "tree_selected" for x in e.sessions[s.id].log)
    return e, s, r


VARIANTS = [
    "arre bhai scooter charj nhi ho rha",            # I1
    "umm ek sec… gaadi chaarge nahi le rahi",         # I2
    "स्कूटर चार्ज नहीं हो रहा",                        # I3
    "chaarj nahi ho raha",
    "charging nahi ho rahi",
    "चार्जिंग नहीं हो रही",
    "चार्जर लगाने पर भी चार्ज नहीं होता",
]


@pytest.mark.parametrize("text", VARIANTS)
def test_variant_opens_sop_checklist(text):
    e, s, r = same_as("scooter charge nahi ho raha", text)
    assert r["state"] == "SAFETY" and r["locked"]
    assert e.sessions[s.id].vehicle_class is None


@pytest.mark.parametrize("text,ref,cls", [
    ("48 volt scooter charj nahi ho raha", "48 volt scooter charge nahi ho raha", "48V"),
    ("60 वोल्ट स्कूटर चार्ज नहीं हो रहा", "60 volt scooter charge nahi ho raha", "60V"),
])
def test_variant_with_class(text, ref, cls):
    e, s, r = same_as(ref, text)
    assert r["state"] == "SAFETY"
    assert e.sessions[s.id].vehicle_class == cls


# ---- guards ------------------------------------------------------------------
@pytest.mark.parametrize("text", ["engine oil kaunsa daalna hai?", "petrol bike start nahi ho rahi",
                                  "aaj mausam kaisa hai", "scooter ka horn nahi baj raha",
                                  "char din se band hai", "scooter char din se band hai"])
def test_guard_not_a_charge_symptom(text):
    e, s, r = first_turn(text)
    assert r["state"] == "INTAKE" and not r["locked"]
    assert r["say"].startswith(OUT_OF_SCOPE), r["say"]
    assert not any(x["kind"] == "tree_selected" for x in e.sessions[s.id].log)


def test_guard_72v_erickshaw_checklist_then_class_refusal():
    e, s, r = first_turn("72 volt e-rickshaw charge nahi ho raha")
    assert r["state"] == "SAFETY" and r["locked"]
    for t in ["haan", "haan", "haan"]:
        e.turn(s.id, t)
    r = e.turn(s.id, "haan")
    assert r["refused"] and r["say"].endswith(CLASS_REFUSAL) and r["state"] == "ASK_CLASS"


# ---- e-rickshaw (any script) stays refused after the checklist (gap after 14d4973) ----
def after_checklist(text):
    e, s, r = first_turn(text)
    assert r["state"] == "SAFETY" and r["locked"], f"{text!r}: checklist not opened: {r['say']!r}"
    for t in ["haan", "haan", "haan"]:
        e.turn(s.id, t)
    return e, s, e.turn(s.id, "haan")


@pytest.mark.parametrize("text", [
    "ई-रिक्शा चार्ज नहीं हो रहा", "ई रिक्शा चार्ज नहीं हो रहा", "रिक्शा चार्ज नहीं हो रहा",
    "e rikshaw charj nahi ho raha", "erickshaw charge nahi ho raha", "toto charge nahi ho raha",
])
def test_erickshaw_variant_gets_class_refusal(text):
    _, _, ref = after_checklist("72 volt e-rickshaw charge nahi ho raha")
    e, s, r = after_checklist(text)
    assert r["say"] == ref["say"], f"{text!r} -> {r['say']!r}"
    assert r["refused"] and r["state"] == "ASK_CLASS" and r["say"].endswith(CLASS_REFUSAL)
    assert e.sessions[s.id].vehicle_class is None


def test_devanagari_erickshaw_correction_like_roman():
    _, sr, ref = after_checklist("e-rickshaw nahi, 48 volt scooter charge nahi ho raha")
    e, s, r = after_checklist("ई-रिक्शा नहीं, 48 वोल्ट स्कूटर चार्ज नहीं हो रहा")
    for k in KEYS:
        assert r[k] == ref[k], f"{k} = {r[k]!r}, expected {ref[k]!r}"
    assert e.sessions[s.id].vehicle_class == "48V" and not r["refused"]
