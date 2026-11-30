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
