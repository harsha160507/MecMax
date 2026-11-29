"""Phase R, cause a2: Devanagari haan/nahi at SOP checklist items and reading read-backs.

Chrome's hi-IN recogniser often writes "हाँ" / "हां" / "नहीं" instead of Roman "haan" / "nahi".
X1-X4 are the Verifier inputs. Note: chandrabindu (U+0901, "हाँ") and anusvara (U+0902, "हां") are
different code points, not NFC-equivalent, so both spellings must be recognised on their own.
"""
import unicodedata

import pytest

from app.engine import REFUSAL, Engine, is_no, is_yes

SAF = ["48 volt scooter charge nahi ho raha"]
SOP = SAF + ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
S1 = SOP + ["haan"]
CR1 = S1 + ["56.2 volt"]

CHANDRABINDU = "हाँ"  # हाँ
ANUSVARA = "हां"      # हां
MCB_PROMPT = "Main battery MCB ya disconnect nikal diya hai?"
KEY_PROMPT = "Pehle confirm karo: ignition key off hai?"
REDO = "Theek hai, reading dobara bolo."


def drive(steps):
    e = Engine()
    s = e.new_session()
    for t in steps:
        e.turn(s.id, t)
    return e, s


def kinds(e, s):
    return [x["kind"] for x in e.sessions[s.id].log]


def test_spellings_are_distinct_code_points():
    assert CHANDRABINDU != ANUSVARA
    assert unicodedata.normalize("NFC", CHANDRABINDU) != unicodedata.normalize("NFC", ANUSVARA)


# ---- X1-X4 (Verifier inputs) -------------------------------------------------
def test_x1_saf_haan_chabi_band_advances_to_mcb():
    e, s = drive(SAF)
    r = e.turn(s.id, "हाँ, चाबी बंद है")
    assert r["say"] == MCB_PROMPT, r["say"]
    assert r["state"] == "SAFETY" and r["locked"]
    log = e.sessions[s.id].log
    assert any(x["kind"] == "safety_confirmed" and x["item"] == "key_off" for x in log)


def test_x2_saf_haan_anusvara_advances_to_mcb():
    e, s = drive(SAF)
    r = e.turn(s.id, ANUSVARA)
    assert r["say"] == MCB_PROMPT, r["say"]
    assert e.sessions[s.id].safety_index == 1


def test_x3_cr1_haan_sahi_hai_confirms_reading():
    e, s = drive(CR1)
    r = e.turn(s.id, "हाँ सही है")
    assert r["say"].startswith("56.2 volt spec ke andar hai."), r["say"]
    assert r["state"] == "AWAIT_READING" and r["step_id"] == "s2_fuse"
    log = e.sessions[s.id].log
    assert any(x["kind"] == "reading_confirmed" and x["reading"] == "56.2 volt" for x in log)


def test_x4_nahin_is_a_no_word():
    assert is_no("नहीं"), "Devanagari नहीं must be a NO word, not just 'not a yes word'"
    e, s = drive(CR1)
    r = e.turn(s.id, "नहीं")
    assert r["say"] == REDO and r["state"] == "AWAIT_READING"
    assert e.sessions[s.id].pending_value is None
    assert "reading_confirmed" not in kinds(e, s)


# ---- Devanagari variants ------------------------------------------------------
@pytest.mark.parametrize("word", [CHANDRABINDU, ANUSVARA])
def test_is_yes_both_spellings(word):
    assert is_yes(word)


@pytest.mark.parametrize("text", ["जी हाँ", "हाँ जी", "ठीक है", "सही है", "जी हां"])
def test_yes_variants_at_checklist_item(text):
    e, s = drive(SAF)
    r = e.turn(s.id, text)
    assert r["say"] == MCB_PROMPT, f"{text!r} -> {r['say']!r}"


# "सही है" alone is left out at the read-back: it is the tail of the spoken prompt "...सही है?", so the
# echo guard ignores it on purpose (a late earpiece picks up the tail).
@pytest.mark.parametrize("text", ["जी हाँ", "हाँ जी", "ठीक है", ANUSVARA])
def test_yes_variants_at_readback(text):
    e, s = drive(CR1)
    r = e.turn(s.id, text)
    assert r["say"].startswith("56.2 volt spec ke andar hai."), f"{text!r} -> {r['say']!r}"


@pytest.mark.parametrize("text", ["नहीं", "ना"])
def test_no_variants_are_no_words(text):
    assert is_no(text)


@pytest.mark.parametrize("text", ["नहीं", "ना"])
def test_no_variants_at_checklist_item(text):
    e, s = drive(SAF)
    r = e.turn(s.id, text)
    assert r["say"].endswith(KEY_PROMPT) and r["locked"]
    assert e.sessions[s.id].safety_index == 0
    assert "safety_not_confirmed" in kinds(e, s)


@pytest.mark.parametrize("text", ["नहीं", "ना"])
def test_no_variants_at_readback(text):
    e, s = drive(CR1)
    r = e.turn(s.id, text)
    assert r["say"] == REDO


# ---- guards (pass now, must keep passing) ------------------------------------
@pytest.mark.parametrize("text", ["haan", "haa", "ha", "han", "haan ji", "ha ji", "bilkul", "theek hai"])
def test_guard_roman_yes_at_checklist(text):
    e, s = drive(SAF)
    assert e.turn(s.id, text)["say"] == MCB_PROMPT


@pytest.mark.parametrize("text", ["haan", "ha ji bilkul", "haan sahi"])
def test_guard_roman_yes_at_readback(text):
    e, s = drive(CR1)
    assert e.turn(s.id, text)["say"].startswith("56.2 volt spec ke andar hai.")


@pytest.mark.parametrize("text", ["nahi", "nhi", "nahin", "abhi nahi"])
def test_guard_roman_no(text):
    e, s = drive(SAF)
    assert e.turn(s.id, text)["locked"] and e.sessions[s.id].safety_index == 0
    e, s = drive(CR1)
    assert e.turn(s.id, text)["say"] == REDO


def test_guard_devanagari_nahin_at_checklist_stays_locked():
    e, s = drive(SAF)
    r = e.turn(s.id, "नहीं")
    assert r["locked"] and r["state"] == "SAFETY"
    assert e.sessions[s.id].safety_index == 0
    assert "safety_confirmed" not in kinds(e, s)


@pytest.mark.parametrize("text", ["हाँ ... नहीं", "हाँ, नहीं अभी नहीं निकाला"])
def test_guard_mixed_haan_nahin_not_accepted(text):
    assert not is_yes(text)
    e, s = drive(SAF)
    r = e.turn(s.id, text)
    assert r["locked"] and e.sessions[s.id].safety_index == 0
    e, s = drive(CR1)
    assert "reading_confirmed" not in (e.turn(s.id, text), kinds(e, s))[1]


def test_guard_out_of_scope_at_intake():
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, "engine oil kaunsa daalna hai?")
    assert r["state"] == "INTAKE"
    assert r["say"].startswith("Abhi main sirf EV scooter charging problem ke liye trained hoon.")


def test_guard_aftermarket_torque_refused_at_charger_step():
    e, s = drive(S1)
    r = e.turn(s.id, "aftermarket controller ka torque kitna hai?")
    assert r["refused"] and r["say"].startswith(REFUSAL)
    assert r["state"] == "AWAIT_READING"
