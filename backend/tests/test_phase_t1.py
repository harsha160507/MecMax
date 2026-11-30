"""Phase T1: a plain yes always moves on, at every SOP checklist item and every read-back.

Bug report (manual Chrome test): at the 4th SOP item "Disconnect ke baad paanch minute wait kiya hai?" the reply
to "haan" was the not-confirmed repeat "Jab tak ye confirm nahi hota, ...".

Root cause (probed at HEAD 19f6964 and at pre-R2 19a61be, same result, so pre-existing): the item is the only
prompt with a spelled-out number. The browser speaks say_spoken "डिस्कनेक्ट के बाद पाँच मिनट वेट किया है?" and
Chrome hi-IN ASR writes spoken numbers as digits, so the mic's echo of the prompt tail arrives as
"5 मिनट वेट किया है". is_echo (engine.py, the `extra` digit check) treats the "5" as a new number the prompt did
not contain, so the echo is not caught; "किया" is a yes word only in Roman ("kiya"), so _on_safety answers
"Jab tak ye confirm nahi hota" and repeats the item, whose own echo again holds "पाँच" -> "5". The mechanic's
real "haan" is lost behind the echo. The Roman twin "5 minute wait kiya hai" is worse: it is not caught as an
echo either, and "kiya" is a yes word, so the echo CONFIRMS the item.

A plain yes typed directly (Roman or Devanagari, any case, whitespace, ".", "।", "!", NFC/NFD) advances at every
item and read-back today; those tests are the regression net. A "?" line is never a yes (R2 rules kept).
"""
import json
import random
import re
import unicodedata
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine import ECHO_REPLY, Engine, _tokens, fmt, normalize_number_speech
from app.main import app
from app.spoken import to_spoken

DATA = Path(__file__).resolve().parents[1] / "data"
TREE = json.loads((DATA / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
CORPUS = json.loads((DATA / "corpus_demo_ds1.json").read_text(encoding="utf-8"))
CHECKLIST = TREE["safety_checklist"]
SPECS = {e["id"]: e for e in CORPUS["specs"]}
STEPS = TREE["steps"]
CLASSES = [c["id"] for c in CORPUS["vehicle_classes"]]
CLASS_SAY = {c["id"]: c["say"] for c in CORPUS["vehicle_classes"]}
NOT_CONFIRMED = "Jab tak ye confirm nahi hota"

# ---- plain-yes forms: seeded, so every run tests the same strings ------------------------------------------------
YES_BASES = ["haan", "han", "haa", "ha", "yes", "haanji", "haan ji", "ok",
             "हाँ", "हां", "हाँजी", "हांजी", "जी हाँ", "हां जी", "हाँ जी"]


def _variants(bases, n_per_base=3, seed=20261130):
    rnd = random.Random(seed)
    out = []
    for b in bases:
        out.append(b)
        for _ in range(n_per_base):
            v = rnd.choice([str.lower, str.upper, str.title, lambda x: x])(b)
            v = v + rnd.choice(["", ".", "।", "!", " ।", "!!"])
            v = rnd.choice(["", " ", "  ", " ", "\t"]) + v + rnd.choice(["", " ", " ", "\n"])
            v = unicodedata.normalize(rnd.choice(["NFC", "NFD"]), v)
            out.append(v)
    return list(dict.fromkeys(out))


YES_FORMS = _variants(YES_BASES)
QUESTION_FORMS = ["haan?", "kya haan", "haan kya?", "हाँ?", "क्या हाँ", "haanji?", "sahi hai kya?"]


# ---- drivers --------------------------------------------------------------------------------------------------
def _mid(spec_id):
    sp = SPECS[spec_id]
    return (sp["min"] + sp["max"]) / 2, sp["unit"]


def _spec_id(step, cls):
    return step["spec"][cls] if isinstance(step["spec"], dict) else step["spec"]


def _at_item(k):
    """A session waiting on SOP checklist item k (0-based)."""
    e = Engine()
    s = e.new_session()
    e.turn(s.id, "scooter charge nahi ho raha")
    for _ in range(k):
        e.turn(s.id, "haan")
    assert e.sessions[s.id].state == "SAFETY" and e.sessions[s.id].safety_index == k
    return e, s.id


def _at_class_readback(cls):
    e, sid = _at_item(0)
    for _ in CHECKLIST:
        e.turn(sid, "haan")
    r = e.turn(sid, CLASS_SAY[cls])
    assert e.sessions[sid].state == "CONFIRM_CLASS", r["say"]
    return e, sid


def _at_reading_readback(cls, step_index):
    """A session at the read-back of step `step_index`, every earlier step passed with an in-spec corpus value."""
    e, sid = _at_class_readback(cls)
    r = e.turn(sid, "haan")
    for i, step in enumerate(STEPS[:step_index + 1]):
        assert e.sessions[sid].step_id == step["id"], r["say"]
        value, unit = _mid(_spec_id(step, cls))
        r = e.turn(sid, fmt(value, unit))
        assert e.sessions[sid].state == "CONFIRM_READING", r["say"]
        if i < step_index:
            r = e.turn(sid, "haan")
    return e, sid


def _confirmed_items(e, sid):
    return [x["item"] for x in e.sessions[sid].log if x["kind"] == "safety_confirmed"]


# ---- 1. regression net: a plain yes advances everywhere -------------------------------------------------------
@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=[c["id"] for c in CHECKLIST])
@pytest.mark.parametrize("t", YES_FORMS)
def test_plain_yes_advances_every_sop_item(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert _confirmed_items(e, sid)[-1:] == [CHECKLIST[k]["id"]], f"{t!r} at {CHECKLIST[k]['id']}: {r['say']!r}"
    assert s.state != "SAFETY" or s.safety_index == k + 1, r["say"]


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("t", YES_FORMS)
def test_plain_yes_confirms_class_readback(cls, t):
    e, sid = _at_class_readback(cls)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.class_confirmed and s.vehicle_class == cls and s.state == "AWAIT_READING", f"{t!r}: {r['say']!r}"


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("step_index", range(len(STEPS)), ids=[st["id"] for st in STEPS])
@pytest.mark.parametrize("t", YES_FORMS)
def test_plain_yes_confirms_every_reading_readback(cls, step_index, t):
    e, sid = _at_reading_readback(cls, step_index)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.trace and s.trace[-1]["step"] == STEPS[step_index]["id"], f"{t!r}: {r['say']!r}"
    assert s.trace[-1]["pass"] is True and s.state != "CONFIRM_READING", r["say"]


# ---- 2. R2/R3 rules still hold at every yes point ---------------------------------------------------------------
@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=[c["id"] for c in CHECKLIST])
@pytest.mark.parametrize("t", QUESTION_FORMS)
def test_question_is_never_a_yes_at_sop_item(k, t):
    e, sid = _at_item(k)
    e.turn(sid, t)
    assert e.sessions[sid].safety_index == k and not _confirmed_items(e, sid)[k:], t


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("t", QUESTION_FORMS + ["haan 72 volt", "haanji e-rickshaw hai", "हाँ 72 वोल्ट"])
def test_question_or_other_class_never_confirms_class(cls, t):
    e, sid = _at_class_readback(cls)
    e.turn(sid, t)
    assert not e.sessions[sid].class_confirmed, t


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("step_index", range(len(STEPS)), ids=[st["id"] for st in STEPS])
@pytest.mark.parametrize("q", QUESTION_FORMS + ["other_value"])
def test_question_or_other_value_never_confirms_reading(cls, step_index, q):
    e, sid = _at_reading_readback(cls, step_index)
    spec = SPECS[_spec_id(STEPS[step_index], cls)]
    t = f"haan {fmt(spec['max'] + 1, spec['unit'])}" if q == "other_value" else q
    e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "CONFIRM_READING" and s.pending_value is not None, t
    assert not any(x["step"] == STEPS[step_index]["id"] for x in s.trace), t


# ---- 3. the failing path: Chrome writes the echoed number word as a digit ---------------------------------------
def _digit_echoes(item):
    """Tails (3+ tokens) of the item prompt, Roman and Devanagari, with spelled numbers as ASR digits."""
    out = []
    for prompt in (to_spoken(item["say"]), item["say"]):
        toks = _tokens(normalize_number_speech(prompt.lower()))
        for n in range(3, len(toks) + 1):
            tail = toks[-n:]
            if any(w.isdigit() for w in tail) and tail != _tokens(prompt.lower())[-n:]:
                out.append(" ".join(tail))
    return out


DIGIT_ECHOES = [(c["id"], k, t) for k, c in enumerate(CHECKLIST) for t in _digit_echoes(c)]


def test_some_checklist_prompt_has_a_spelled_number():
    """Keeps section 3 meaningful: today the discharge_wait item says 'paanch minute'."""
    assert DIGIT_ECHOES and {"5 मिनट वेट किया है", "5 minute wait kiya hai"} <= {t for _, _, t in DIGIT_ECHOES}


@pytest.mark.parametrize("item_id,k,t", DIGIT_ECHOES, ids=[f"{i}:{t}" for i, _, t in DIGIT_ECHOES])
def test_digit_echo_of_prompt_is_an_echo_not_a_confirmation(item_id, k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    assert not _confirmed_items(e, sid)[k:], f"echo {t!r} CONFIRMED {item_id}: {r['say']!r}"
    assert r["say"].startswith(ECHO_REPLY), f"echo {t!r} at {item_id} not caught: {r['say']!r}"
    # Then the mechanic's own plain yes moves on.
    r = e.turn(sid, "हां")
    assert _confirmed_items(e, sid)[-1:] == [item_id], r["say"]


def test_discharge_wait_echo_then_haan_via_api():
    """The reported path, end to end over /api/turn: Chrome's echo of item 4, then the mechanic's 'हां'."""
    k = next(i for i, c in enumerate(CHECKLIST) if c["id"] == "discharge_wait")
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    c.post("/api/turn", json={"session_id": sid, "text": "scooter charge nahi ho raha"})
    for _ in range(k):
        c.post("/api/turn", json={"session_id": sid, "text": "हां"})
    r = c.post("/api/turn", json={"session_id": sid, "text": "5 मिनट वेट किया है"}).json()
    assert r["state"] == "SAFETY" and not r["say"].startswith(NOT_CONFIRMED), r["say"]
    r = c.post("/api/turn", json={"session_id": sid, "text": "हां"}).json()
    assert r["state"] != "SAFETY" and r["sop_done"], r["say"]
    log = c.get(f"/api/session/{sid}/log").json()["log"]
    assert [x["item"] for x in log if x["kind"] == "safety_confirmed"] == [x["id"] for x in CHECKLIST]


@pytest.mark.parametrize("item_id,k,t", DIGIT_ECHOES, ids=[f"{i}:{t}" for i, _, t in DIGIT_ECHOES])
@pytest.mark.parametrize("yes", ["हां", "haan"])
def test_yes_with_digit_echo_still_advances(item_id, k, t, yes):
    """Do not over-correct: the mechanic's own yes next to the echoed tail ('हां 5 मिनट वेट किया है') confirms."""
    for line in (f"{yes} {t}", f"{t} {yes}"):
        e, sid = _at_item(k)
        r = e.turn(sid, line)
        assert _confirmed_items(e, sid)[-1:] == [item_id], f"{line!r}: {r['say']!r}"


# ---- 4. liveness: a real reading equal to a number in the step prompt is not swallowed as an echo ------------------
# The s1 prompt starts "Theek hai, 48 volt scooter. ..." (or 60 volt). A real charger reading of exactly the class
# voltage (a low-charger fault, in the plausible range) must reach the read-back, in every script and form.
CLASS_VOLT_FORMS = {
    48: ["48 volt", "48 वोल्ट", "४८ वोल्ट", "अड़तालीस वोल्ट", "adtalis volt"],
    60: ["60 volt", "60 वोल्ट", "६० वोल्ट", "साठ वोल्ट", "saath volt"],
}
CLASS_VOLTS = {cls: int(_spec_id(STEPS[0], cls).rsplit("_", 1)[1]) for cls in CLASSES}  # charger_output_v_48


def _at_first_step(cls):
    e, sid = _at_class_readback(cls)
    r = e.turn(sid, "haan")
    assert e.sessions[sid].state == "AWAIT_READING" and e.sessions[sid].step_id == STEPS[0]["id"], r["say"]
    return e, sid, r


@pytest.mark.parametrize("cls", CLASSES)
def test_class_voltage_is_in_the_s1_prompt(cls):
    """Keeps section 4 meaningful: the s1 prompt names the class voltage, and that voltage is plausible."""
    _, _, r = _at_first_step(cls)
    v = CLASS_VOLTS[cls]
    sp = SPECS[_spec_id(STEPS[0], cls)]
    assert str(v) in r["say"] and sp["plausible_min"] <= v <= sp["plausible_max"], r["say"]


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("form_index", range(5))
def test_bare_class_voltage_reading_reaches_readback(cls, form_index):
    v = CLASS_VOLTS[cls]
    t = CLASS_VOLT_FORMS[v][form_index]
    e, sid, _ = _at_first_step(cls)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "CONFIRM_READING" and s.pending_value == v, f"{t!r}: {r['say']!r}"
    assert r["say"] == f"Aapne {fmt(v, 'V')} bola. Sahi hai?", r["say"]
    # By itself it confirms nothing: no trace entry, and the same line again (an echo of the read-back) is not a yes.
    assert not s.trace
    r = e.turn(sid, t)
    assert s.state == "CONFIRM_READING" and not s.trace, f"{t!r} again: {r['say']!r}"
    r = e.turn(sid, "haan")
    assert s.trace and s.trace[-1]["step"] == STEPS[0]["id"] and s.trace[-1]["reading"] is not None, r["say"]


@pytest.mark.parametrize("cls", CLASSES)
def test_echo_of_step_prompt_with_class_voltage_never_confirms_a_reading(cls):
    """An actual echo of 'Theek hai, 48 volt scooter' may give a read-back, never a confirmed reading."""
    e, sid, r = _at_first_step(cls)
    for prompt in (r["say"], r.get("say_spoken") or r["say"]):
        head = " ".join(prompt.split()[:4])
        e.turn(sid, head)
        assert not e.sessions[sid].trace, head


def _prompt_numbers_in_range(prompt, spec):
    nums = {float(w) for w in _tokens(normalize_number_speech(prompt.lower())) if re.fullmatch(r"\d+(?:\.\d+)?", w)}
    return sorted(n for n in nums if spec["plausible_min"] <= n <= spec["plausible_max"])


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("step_index", range(len(STEPS)), ids=[st["id"] for st in STEPS])
def test_any_plausible_number_in_a_step_prompt_can_be_read(cls, step_index):
    """Generalises the s1 case: every plausible number the engine just said at a step can be entered as a reading."""
    e, sid = _at_class_readback(cls)
    r = e.turn(sid, "haan")
    for step in STEPS[:step_index]:
        value, unit = _mid(_spec_id(step, cls))
        e.turn(sid, fmt(value, unit))
        r = e.turn(sid, "haan")
    step = STEPS[step_index]
    assert e.sessions[sid].step_id == step["id"], r["say"]
    spec = SPECS[_spec_id(step, cls)]
    for prompt in {r["say"], r.get("say_spoken") or r["say"]}:
        for n in _prompt_numbers_in_range(prompt, spec):
            e2, sid2 = _at_class_readback(cls)
            e2.turn(sid2, "haan")
            for st in STEPS[:step_index]:
                value, unit = _mid(_spec_id(st, cls))
                e2.turn(sid2, fmt(value, unit))
                e2.turn(sid2, "haan")
            t = fmt(n, spec["unit"])
            r2 = e2.turn(sid2, t)
            assert e2.sessions[sid2].state == "CONFIRM_READING" and e2.sessions[sid2].pending_value == n, \
                f"{t!r} after {prompt!r}: {r2['say']!r}"


# ---- 5. the echo of the previous step's result, in another unit, is still an echo ------------------------------------
# From s2 on, the step prompt opens with the last result ("56.4 volt spec ke andar hai. ..." at s2_fuse, unit ohm;
# "0.5 ohm spec ke andar hai. ..." at s3_thermistor, unit kilo-ohm). Its echo, or the bare number, must never be
# offered as a reading of the new step ("Aapne 56.4 ohm bola", "Aapne 0.0005 kilo-ohm bola").
def _at_step(cls, step_index):
    e, sid = _at_class_readback(cls)
    r = e.turn(sid, "haan")
    for step in STEPS[:step_index]:
        value, unit = _mid(_spec_id(step, cls))
        e.turn(sid, fmt(value, unit))
        r = e.turn(sid, "haan")
    assert e.sessions[sid].state == "AWAIT_READING" and e.sessions[sid].step_id == STEPS[step_index]["id"], r["say"]
    return e, sid, r


def _previous_result_echoes(cls, step_index):
    _, _, r = _at_step(cls, step_index)
    prev = STEPS[step_index - 1]
    value, unit = _mid(_spec_id(prev, cls))
    said = fmt(value, unit)
    assert r["say"].startswith(said), r["say"]  # the prompt opens with the previous result
    n_unit_toks = len(said.split())
    roman = " ".join(r["say"].split()[:n_unit_toks])
    dev = " ".join(r["say_spoken"].split()[:n_unit_toks])
    bare = said.split()[0]
    return [roman, dev, bare]


PREV_ECHO_CASES = [(cls, i, k) for cls in CLASSES for i in range(1, len(STEPS)) for k in range(3)]


@pytest.mark.parametrize("cls,step_index,k", PREV_ECHO_CASES,
                         ids=[f"{c}-{STEPS[i]['id']}-{['roman', 'devanagari', 'bare'][k]}" for c, i, k in PREV_ECHO_CASES])
def test_echo_of_previous_result_is_not_a_reading_of_the_new_step(cls, step_index, k):
    t = _previous_result_echoes(cls, step_index)[k]
    e, sid, _ = _at_step(cls, step_index)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "AWAIT_READING" and s.pending_value is None, f"{t!r} at {STEPS[step_index]['id']}: {r['say']!r}"
    assert r["say"].startswith(ECHO_REPLY), r["say"]
    n_trace = len(s.trace)
    e.turn(sid, "haan")
    assert len(s.trace) == n_trace and s.pending_value is None, t
