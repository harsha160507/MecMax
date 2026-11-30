"""Phase T3: a "nahi" at an SOP checklist item gets a clear safety instruction, and an unclassified reply gets a
clear "answer yes or no" re-ask. Never a silent or identical repeat, and never the plain echo reply.

Bug report: at "Insulated gloves pehne hain?" a "nahi" repeats the same line ("Jab tak ye confirm nahi hota, main
aage ke steps nahi bataunga. " + item). Probed at HEAD 714bb10:
  * every no, not-done, unclassified ("hmm", "achha", "ji") and question reply at every item gets that same line;
  * a real "nahi" right after that line is a 1-token run of it ("...confirm nahi hota..."), so is_echo swallows the
    mechanic's own answer as Mecmax's voice (ECHO_REPLY);
  * at the class and reading read-backs an unclassified "hmm" / "achha" is taken as a no: the class or reading is
    thrown away instead of the read-back being asked again.

The rule (the user's), asserted generically so a new checklist item is covered:
  * NO (a negation, "pata nahi", or a T2 not-done form): the item's own action as an instruction (imperative form,
    derived from the item text: its predicate stem and object noun), then the item's question again. No number or
    other item's object beyond the checklist text. Logged as safety_not_confirmed with reason "no" / "not_done".
  * UNCLASSIFIED (not a yes, no, question or number): a re-ask that differs from the previous reply, the NO
    instruction, the "Jab tak" line and ECHO_REPLY, and ends with the item question.
  * After either, a plain "haan" (and the item's own done form) confirms, and a plain "nahi" gets the instruction:
    neither may be swallowed as an echo of Mecmax's own new wording.
Inputs are generated from the tree's checklist and classified with the engine's own helpers (seeded).
"""
import json
import random
import re
import string
import unicodedata
from pathlib import Path

import pytest

from app.engine import (ECHO_REPLY, Engine, _keys, _names_object, _item_stem, _soft_tokens, _tokens, is_echo,
                        is_not_done, is_question, is_repeat_request, is_reset_command, is_sop_negation, is_sop_yes,
                        item_objects, normalize_number_speech)
from test_phase_t2 import CHECKLIST, IDS, PRED, TREE

ROOT = Path(__file__).resolve().parents[2]
INTAKE = "48 volt scooter charge nahi le raha"
NOT_CONFIRMED = "Jab tak ye confirm nahi hota"
SEED = 20261130
HEDGES = TREE.get("sop_hedge_words", [])
_NUM = re.compile(r"^\d+(?:\.\d+)?$")
_IMPERATIVE = re.compile(r".+o|.*iye|.*ie")  # karo, nikalo, pehno, ruko, kar lo, kijiye


# ---- helpers -------------------------------------------------------------------------------------------------
def _at_item(k):
    e = Engine()
    s = e.new_session()
    r = e.turn(s.id, INTAKE)
    for _ in range(k):
        r = e.turn(s.id, "haan")
    assert e.sessions[s.id].state == "SAFETY" and e.sessions[s.id].safety_index == k
    return e, s.id, r["say"]


def _confirmed(e, sid):
    return [x["item"] for x in e.sessions[sid].log if x["kind"] == "safety_confirmed"]


def _turn(e, sid, t):
    """One turn, plus the log entries it wrote."""
    n = len(e.sessions[sid].log)
    r = e.turn(sid, t)
    return r, e.sessions[sid].log[n:]


def _numbers(text):
    return {w for w in _tokens(normalize_number_speech(unicodedata.normalize("NFC", text).lower())) if _NUM.match(w)}


def _instruction(reply, item):
    """The part of the reply before the item's question (the reply must end with that question)."""
    assert reply.rstrip().endswith(item["say"]), f"reply does not end with the item question: {reply!r}"
    return reply.rstrip()[: -len(item["say"])].strip()


def _assert_not_confirmed(e, sid, k, t, r):
    s = e.sessions[sid]
    assert s.state == "SAFETY" and s.safety_index == k, f"{t!r} CONFIRMED {IDS[k]}: {r['say']!r}"
    assert _confirmed(e, sid) == IDS[:k], f"{t!r} at {IDS[k]}: {r['say']!r}"


def _assert_instruction(k, reply):
    """The reply is a safety instruction for item k (its own action, imperative) and then the item question."""
    item = CHECKLIST[k]
    instr = _instruction(reply, item)
    assert instr, f"no instruction before the question: {reply!r}"
    assert not reply.startswith(NOT_CONFIRMED), f"'Jab tak' repeat: {reply!r}"
    assert not reply.startswith(ECHO_REPLY), f"echo reply: {reply!r}"
    assert "?" not in instr, f"instruction is a question, not an instruction: {instr!r}"
    keys = _keys(instr)
    stem = _item_stem(item["say"])
    assert any(kk.startswith(stem) for kk in keys), f"instruction lacks the item's action {stem!r}: {instr!r}"
    assert _names_object(keys, item_objects(item["say"])), \
        f"instruction lacks the item's object {item_objects(item['say'])}: {instr!r}"
    assert any(_IMPERATIVE.fullmatch(w) for w in _soft_tokens(instr)), f"no imperative verb: {instr!r}"
    # No new facts: no number beyond the item text, and no other item's object that the item text does not name.
    assert _numbers(reply) <= _numbers(item["say"]), f"new number in {reply!r}"
    own = _keys(item["say"])
    for o in CHECKLIST:
        for ob in item_objects(o["say"]):
            if not _names_object(own, {ob}):
                assert not _names_object(keys, {ob}), f"instruction names {o['id']}'s object {ob!r}: {instr!r}"
    return instr


def _log_reason(entries, k):
    got = [x for x in entries if x["kind"] == "safety_not_confirmed" and x.get("item") == IDS[k]]
    assert got, f"no safety_not_confirmed entry: {entries!r}"
    return got[-1].get("reason")


# ---- 1. NO forms ---------------------------------------------------------------------------------------------
BASE_NO = ["nahi", "nahin", "nhi", "na", "abhi nahi", "not yet", "नहीं", "अभी नहीं", "pata nahi", "abhi tak nahi"]
NOT_DONE = ["abhi karta hoon", "karunga", "kar raha hoon", "abhi karunga"]


def item_no_forms(item):
    pred, obj = PRED[item["id"]]
    main, ps = pred[0], " ".join(pred)
    out = [f"{main} nahi hai", f"{ps} nahi", f"nahi {ps}", f"abhi {main} nahi"]
    if obj:
        out += [f"{obj} nahi {ps}", f"{obj} {main} nahi hai"]
    if len(pred) == 2 and pred[1] == "diya":
        out.append(f"nahi {main}a")  # "nahi nikala"
    return out


def item_not_done_forms(item):
    pred, _ = PRED[item["id"]]
    main = pred[0]
    if len(pred) == 1 and re.search(r"[^aeiou]e$", main) and len(main) > 3:  # participle "pehne" -> "pehen"
        stem = main[:-1]
        root = stem[:-1] + "e" + stem[-1]
        return [f"{root} raha hoon", f"{root}unga", f"abhi {root} leta hoon"]
    return [f"{main} kar raha hoon", f"{main} karunga", f"abhi {main} karta hoon"]


def _dress(rnd, s):
    s = rnd.choice([lambda x: x, str.upper, str.title, lambda x: x])(s)
    return s + rnd.choice(["", ".", "।", "!"])


def no_cases():
    out = []
    for k, item in enumerate(CHECKLIST):
        rnd = random.Random(f"{SEED}:no:{item['id']}")
        for t in BASE_NO + item_no_forms(item):
            out += [(k, t, "no"), (k, _dress(rnd, t), "no")]
        for t in NOT_DONE + item_not_done_forms(item):
            out += [(k, t, "not_done"), (k, _dress(rnd, t), "not_done")]
    return list(dict.fromkeys(out))


NO_CASES = no_cases()


def test_no_cases_are_classified_as_the_engine_sees_them():
    """Generator sanity: every NO case is a negation or a not-done form for the engine, and never a yes."""
    cl = CHECKLIST
    for k, t, why in NO_CASES:
        assert not is_sop_yes(t, cl[k], cl, HEDGES), (IDS[k], t)
        if why == "no":
            assert is_sop_negation(t), (IDS[k], t)
        else:
            assert is_not_done(t, cl, HEDGES) and not is_sop_negation(t), (IDS[k], t)


@pytest.mark.parametrize("k,t,why", NO_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t, _ in NO_CASES])
def test_no_gets_the_item_safety_instruction(k, t, why):
    e, sid, prev = _at_item(k)
    r, entries = _turn(e, sid, t)
    _assert_not_confirmed(e, sid, k, t, r)
    assert r["say"] != prev, f"identical repeat: {r['say']!r}"
    assert r["awaiting"] == "yes_no" and r["locked"] is True
    _assert_instruction(k, r["say"])
    assert _log_reason(entries, k) == why, entries


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", ["nahi", "नहीं", "abhi karta hoon"])
def test_no_after_a_question_reask_is_not_swallowed_as_echo(k, t):
    """After a question ("kya off karna hai?") the re-ask may hold "nahi"; the mechanic's real "nahi" next is an
    answer, never Mecmax's own voice. HEAD: the "Jab tak ... nahi hota" line makes "nahi" a 1-token echo."""
    e, sid, _ = _at_item(k)
    q = e.turn(sid, "kya off karna hai?")
    r, entries = _turn(e, sid, t)
    _assert_not_confirmed(e, sid, k, t, r)
    assert not any(x["kind"] == "echo_ignored" for x in entries), r["say"]
    assert r["say"] != q["say"], f"identical repeat: {r['say']!r}"
    _assert_instruction(k, r["say"])


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("yes", ["haan", "हाँ", "own"])
def test_yes_after_the_instruction_confirms(k, yes):
    """The instruction wording never makes the mechanic's real yes look like an echo of it."""
    item = CHECKLIST[k]
    t = " ".join(PRED[item["id"]][0]) + " hai" if yes == "own" else yes
    e, sid, _ = _at_item(k)
    r = e.turn(sid, "nahi")
    _assert_instruction(k, r["say"])
    assert not is_echo(t, r["say"]) or yes == "own", f"{t!r} would be an echo of {r['say']!r}"
    r2, entries = _turn(e, sid, t)
    assert not any(x["kind"] == "echo_ignored" for x in entries), f"{t!r} swallowed as echo: {r2['say']!r}"
    assert _confirmed(e, sid) == IDS[:k + 1], f"{t!r} after the instruction: {r2['say']!r}"


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
def test_second_no_after_the_instruction_is_not_an_echo(k):
    """A second real "nahi" after the instruction still gets the instruction, never ECHO_REPLY."""
    e, sid, _ = _at_item(k)
    e.turn(sid, "nahi")
    r, entries = _turn(e, sid, "nahi")
    _assert_not_confirmed(e, sid, k, "nahi", r)
    assert not any(x["kind"] == "echo_ignored" for x in entries), r["say"]
    _assert_instruction(k, r["say"])


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
def test_instruction_is_the_same_meaning_for_every_no_form(k):
    """One instruction per item: the wording does not depend on how the no was said."""
    got = set()
    for t in ["nahi", "abhi nahi", "नहीं", "pata nahi"] + item_no_forms(CHECKLIST[k])[:2]:
        e, sid, _ = _at_item(k)
        got.add(_instruction(e.turn(sid, t)["say"], CHECKLIST[k]))
    assert len(got) == 1, got


# ---- 2. UNCLASSIFIED ----------------------------------------------------------------------------------------
NOISE = ["hmm", "hm", "kya", "achha", "accha", "ji", "जी", "hai", "है", "kiya", "bhai", "chai", "suno", "matlab",
         "yaar", "woh", "dekho", "umm", "अच्छा"]


def _unclassified(t, k):
    cl, item = CHECKLIST, CHECKLIST[k]
    nt = unicodedata.normalize("NFC", t.lower())
    return not (is_sop_yes(t, item, cl, HEDGES) or is_sop_negation(t) or is_not_done(t, cl, HEDGES)
                or _numbers(t) or is_repeat_request(nt) or is_reset_command(nt)
                or (is_question(nt) and _tokens(nt) != ["kya"])  # bare "kya" ("what?") is noise, not a spec ask
                or is_echo(nt, item["say"]))  # a run of the prompt may be Mecmax's own voice (e.g. "kiya")


def noise_cases():
    out = []
    for k, item in enumerate(CHECKLIST):
        rnd = random.Random(f"{SEED}:noise:{item['id']}")
        rand = ["".join(rnd.choice(string.ascii_lowercase) for _ in range(rnd.randint(3, 6))) for _ in range(6)]
        for t in NOISE + rand:
            if _unclassified(t, k):
                out.append((k, t))
    return out


NOISE_CASES = noise_cases()


def test_noise_generator_keeps_the_listed_words():
    kept = {t for _, t in NOISE_CASES}
    assert {"hmm", "achha", "ji", "hai", "kya", "bhai"} <= kept, kept


def _no_instruction(k):
    e, sid, _ = _at_item(k)
    return e.turn(sid, "nahi")["say"]


@pytest.mark.parametrize("k,t", NOISE_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in NOISE_CASES])
def test_unclassified_gets_a_clear_reask_then_haan_confirms(k, t):
    item = CHECKLIST[k]
    e, sid, prev = _at_item(k)
    r, entries = _turn(e, sid, t)
    _assert_not_confirmed(e, sid, k, t, r)
    say = r["say"]
    assert say != prev, f"identical repeat: {say!r}"
    assert not say.startswith(NOT_CONFIRMED), f"'Jab tak' line: {say!r}"
    assert not say.startswith(ECHO_REPLY), f"echo reply: {say!r}"
    assert say.rstrip().endswith(item["say"]), say
    assert _instruction(say, item), f"no re-ask lead before the question: {say!r}"
    assert say != _no_instruction(k), f"re-ask is the NO instruction: {say!r}"
    assert _log_reason(entries, k) not in ("no", "not_done"), entries
    r2, entries2 = _turn(e, sid, "haan")
    assert not any(x["kind"] == "echo_ignored" for x in entries2), f"'haan' swallowed as echo of {say!r}"
    assert _confirmed(e, sid) == IDS[:k + 1], f"'haan' after {say!r}: {r2['say']!r}"


@pytest.mark.parametrize("k,t", NOISE_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in NOISE_CASES])
def test_unclassified_then_nahi_gets_the_instruction(k, t):
    e, sid, _ = _at_item(k)
    first = e.turn(sid, t)["say"]
    r, entries = _turn(e, sid, "nahi")
    _assert_not_confirmed(e, sid, k, "nahi", r)
    assert not any(x["kind"] == "echo_ignored" for x in entries), f"'nahi' swallowed as echo of {first!r}"
    assert r["say"] != first
    _assert_instruction(k, r["say"])


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
def test_unclassified_twice_is_not_an_echo(k):
    e, sid, _ = _at_item(k)
    e.turn(sid, "hmm")
    r, entries = _turn(e, sid, "achha")
    _assert_not_confirmed(e, sid, k, "achha", r)
    assert not r["say"].startswith(ECHO_REPLY) and not r["say"].startswith(NOT_CONFIRMED), r["say"]


# ---- 3. questions at SOP items keep their behaviour -----------------------------------------------------------
QUESTIONS = ["kya off karna hai?", "gloves kaunse?", "kaise nikalna hai?", "wait kitna karna hai?"]


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("q", QUESTIONS)
def test_question_at_item_is_not_confirmed(k, q):
    e, sid, prev = _at_item(k)
    r = e.turn(sid, q)
    _assert_not_confirmed(e, sid, k, q, r)
    assert r["say"] != prev
    assert r["say"].rstrip().endswith(CHECKLIST[k]["say"]), r["say"]


# ---- 4. read-backs ------------------------------------------------------------------------------------------
def _at_class_readback():
    e = Engine()
    s = e.new_session()
    r = None
    for t in [INTAKE] + ["haan"] * len(CHECKLIST):
        r = e.turn(s.id, t)
    assert e.sessions[s.id].state == "CONFIRM_CLASS", r["say"]
    return e, s.id, r["say"]


def _at_reading_readback():
    e, sid, _ = _at_class_readback()
    e.turn(sid, "haan")
    r = e.turn(sid, "56.2 volt")
    assert e.sessions[sid].state == "CONFIRM_READING", r["say"]
    return e, sid, r["say"]


READBACK_NOISE = ["hmm", "achha", "ji", "accha", "umm"]


@pytest.mark.parametrize("t", READBACK_NOISE)
def test_unclassified_at_class_readback_reasks(t):
    e, sid, prev = _at_class_readback()
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "CONFIRM_CLASS" and s.vehicle_class == "48V", f"{t!r} dropped the class: {r['say']!r}"
    assert r["say"] != prev and not r["say"].startswith(ECHO_REPLY), r["say"]
    assert r["say"].rstrip().endswith(prev), r["say"]
    r2 = e.turn(sid, "haan")
    assert e.sessions[sid].class_confirmed, f"'haan' after {r['say']!r}: {r2['say']!r}"


@pytest.mark.parametrize("t", READBACK_NOISE)
def test_unclassified_at_reading_readback_reasks(t):
    e, sid, prev = _at_reading_readback()
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "CONFIRM_READING" and s.pending_value == 56.2, f"{t!r} dropped the reading: {r['say']!r}"
    assert r["say"] != prev and not r["say"].startswith(ECHO_REPLY), r["say"]
    assert r["say"].rstrip().endswith(prev), r["say"]
    r2, entries = _turn(e, sid, "haan")
    assert any(x["kind"] == "reading_confirmed" for x in entries), f"'haan' after {r['say']!r}: {r2['say']!r}"


def test_nahi_at_class_readback_keeps_behaviour():
    e, sid, _ = _at_class_readback()
    r = e.turn(sid, "nahi")
    assert e.sessions[sid].state == "ASK_CLASS" and e.sessions[sid].vehicle_class is None
    assert r["say"] == "Theek hai. Scooter kitne volt ka hai: 48 volt ya 60 volt?"


def test_nahi_at_reading_readback_keeps_behaviour():
    e, sid, _ = _at_reading_readback()
    r = e.turn(sid, "nahi")
    assert e.sessions[sid].state == "AWAIT_READING" and e.sessions[sid].pending_value is None
    assert r["say"] == "Theek hai, reading dobara bolo."


# ---- 5. demo flows ------------------------------------------------------------------------------------------
def _demo_script():
    src = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    body = re.search(r"const DEMO_SCRIPT = \[(.*?)\];", src, re.S).group(1)
    body = re.sub(r"//[^\n]*", "", body)  # comments quote prompts ("Aapne 48 volt scooter bola. Sahi hai?")
    return [json.loads(m) for m in re.findall(r'"(?:[^"\\]|\\.)*"', body)]


def _run_demo(lines):
    e = Engine()
    s = e.new_session()
    out = [e.turn(s.id, t) for t in lines]
    return e, s.id, out


def test_scripted_demo_runs_end_to_end():
    lines = _demo_script()
    assert lines[0].startswith("Yaar") and lines[-1].startswith("customer"), lines
    e, sid, out = _run_demo(lines)
    assert _confirmed(e, sid) == IDS
    assert any(r.get("notice") == "rejected" for r in out), "562 volt not rejected"
    assert any(r.get("refused") for r in out), "aftermarket controller not refused"
    assert e.sessions[sid].diagnosis == "port_thermistor_harness"
    assert out[-1].get("customer_note"), out[-1]["say"]


def test_demo_md_flow_with_one_nahi():
    """docs/demo-script.md step 2: one "nahi" at the first item (not confirmed, an instruction), then the rest."""
    lines = _demo_script()
    e = Engine()
    s = e.new_session()
    e.turn(s.id, lines[0])
    r, entries = _turn(e, s.id, "nahi")
    _assert_not_confirmed(e, s.id, 0, "nahi", r)
    _assert_instruction(0, r["say"])
    for t in lines[1:]:
        r = e.turn(s.id, t)
    assert _confirmed(e, s.id) == IDS
    assert e.sessions[s.id].diagnosis == "port_thermistor_harness"
    assert r.get("customer_note"), r["say"]
