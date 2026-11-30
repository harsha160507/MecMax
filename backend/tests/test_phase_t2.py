"""Phase T2: a natural yes at an SOP checklist item is the item's own action said in a done form, haan or not.

Bug report (manual Chrome test): "off hai" at "Pehle confirm karo: ignition key off hai?", and "nikal di" /
"nikal diya" at "Main battery MCB ya disconnect nikal diya hai?" were not accepted; "haan off hai" was.
Probed at HEAD 8784f61: "off hai" / "nikal diya" are 2-token runs of the prompt tail, so is_echo swallows them
as Mecmax's own voice; "nikal di" has no YES_WORDS entry, so _on_safety repeats the item ("Jab tak ...").

The rule (the user's; no list of accepted phrases, the Fixer fixes the logic):
  * YES = the reply means the item's OWN action is done: the predicate of that item's question in a done form,
    with or without haan, however spelled or joined, Roman or Devanagari.
  * NO = a negation or "not yet" anywhere, also joined to the verb ("offnahi").
  * NEVER a yes: a "?" or interrogative; a contradicting value (key "on", another wait duration than the
    prompt's, a vehicle-class voltage); mixed yes + no; another item's action ("gloves pehne hain" at key_off).
  * Bare copula ("hai", "है") is also a 1-token run of every prompt tail, so a TTS echo would confirm a safety
    item if it counted (safety wins): it never confirms, and gets a re-ask that is neither the plain echo reply
    nor the "Jab tak" repeat (T3 sets the wording). Copula WITH the predicate ("off hai") confirms.

Forms are GENERATED from each checklist item's own `say` text (a new item is covered): the lead-in before ":"
and the trailing copula are removed, the last word is the predicate (with the word before it when the last one is a
light verb: "nikal diya", "wait kiya"), the word before the predicate is its object ("key", "gloves"). Done forms
come from the light-verb family (diya/dia/di/diye, kiya/kia/ki/kar liya/ho gaya, ...), a participle stem
("pehne" -> "pehen liye") or a state word ("off" -> "off kar diya"); seeded random spelling/joining/case/
punctuation/NFC-NFD transforms are applied; Devanagari comes from the repo's to_spoken plus generated spellings.
The only hand table is CONTRADICT: the opposite state of an item ("on" for "off") is semantic, not in the text.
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
IDS = [c["id"] for c in CHECKLIST]
SPECS = {e["id"]: e for e in CORPUS["specs"]}
STEPS = TREE["steps"]
INTAKE = "48 volt scooter charge nahi le raha"
NOT_CONFIRMED = "Jab tak ye confirm nahi hota"
SEED = 20261130

# ---- predicate extraction from the item text -----------------------------------------------------------------
COPULA = {"hai", "hain"}
LIGHT_FAMILIES = {  # Hindi light verbs: done forms of "<main> diya" etc. (grammar, not an accepted-phrase list)
    "diya": ["diya", "dia", "di", "diye", "de diya", "de di"],
    "kiya": ["kiya", "kia", "ki", "kar liya", "kar diya", "kar li", "kar liye", "ho gaya"],
    "liya": ["liya", "lia", "li", "liye", "lie"],
}
DEV_LIGHT_FAMILIES = {
    "diya": ["दिया", "दिए", "दिये", "दी", "दे दिया"],
    "kiya": ["किया", "की", "कर लिया", "कर दिया", "हो गया"],
    "liya": ["लिया", "लिए", "ली"],
}
PARTICIPLE_DONE = ["liye", "liya", "li", "lie"]
DEV_PARTICIPLE_DONE = ["लिए", "लिया", "ली"]
STATE_DONE = ["kar diya", "kar di", "ho gaya", "kiya", "kar liya"]
DEV_STATE_DONE = ["कर दिया", "हो गया", "कर दी"]


def predicate(say):
    """(predicate words, object word) from an item prompt: 'Insulated gloves pehne hain?' -> (['pehne'], 'gloves')."""
    body = say.split(":", 1)[-1]
    toks = re.findall(r"[a-z]+", body.lower())
    while toks and toks[-1] in COPULA:
        toks.pop()
    pred = [toks.pop()]
    if pred[0] in LIGHT_FAMILIES:
        pred.insert(0, toks.pop())
    return pred, (toks[-1] if toks else None)


PRED = {c["id"]: predicate(c["say"]) for c in CHECKLIST}


def _kind(pred):
    if len(pred) == 2:
        return "light"
    w = pred[0]
    return "participle" if re.search(r"[^aeiou]e$", w) and len(w) > 3 else "state"


def roman_done(pred):
    main = pred[0]
    kind = _kind(pred)
    if kind == "light":
        return [f"{main} {lv}" for lv in LIGHT_FAMILIES[pred[1]]]
    if kind == "participle":
        stem = main[:-1]                         # "pehn"
        schwa = stem[:-1] + "e" + stem[-1]       # "pehen"
        return [main] + [f"{schwa} {d}" for d in PARTICIPLE_DONE]
    return [main] + [f"{main} {d}" for d in STATE_DONE]


def dev_done(pred):
    dmain = to_spoken(pred[0])
    if re.search(r"[A-Za-z]", dmain):
        return []
    kind = _kind(pred)
    if kind == "light":
        base = [f"{dmain} {lv}" for lv in DEV_LIGHT_FAMILIES[pred[1]]]
    elif kind == "participle":
        stem = dmain[:-1] if dmain.endswith("े") else dmain     # "पहने" -> "पहन"
        base = [dmain, f"{dmain} हैं"] + [f"{stem} {d}" for d in DEV_PARTICIPLE_DONE]
    else:
        base = [f"{dmain} है"] + [f"{dmain} {d}" for d in DEV_STATE_DONE]
    spoken = to_spoken(" ".join(pred) + " hai")
    base += [spoken] if not re.search(r"[A-Za-z]", spoken) else []
    base += [b.replace("़", "") for b in base if "़" in b]   # "ऑफ़ है" -> "ऑफ है" (nukta dropped)
    return list(dict.fromkeys(base))


# ---- seeded spelling transforms -------------------------------------------------------------------------------
def _spell(rnd, s):
    ops = [
        lambda x: x,
        lambda x: x.replace(" ", ""),                                   # "nikaldiya", "offhai"
        lambda x: re.sub(r"(?<!a)a(?!a)", "aa", x, count=1),             # "nikaal"
        lambda x: x.replace("aa", "a"),
        lambda x: re.sub(r"i\b", "ee", x, count=1),                      # "di" -> "dee"
        lambda x: x.replace("iya", "ia"),
        lambda x: x.replace("eh", "ah"),                                 # "pahne"
        lambda x: x.replace("hn", "hen"),                                # "pehene"
        lambda x: x.upper(),
        lambda x: x.title(),
    ]
    return rnd.choice(ops)(s)


def _dress(rnd, s, lead=True, copula=True):
    s = _spell(rnd, s)  # spelling first, so the copula itself is never respelled ("haee")
    if copula and not re.search(r"\b(hai|hain)$", s.lower()) and not re.search("[ऀ-ॿ]", s):
        s += rnd.choice(["", "", " hai", " hain"])
    if lead:
        s = rnd.choice(["", "", "haan ", "haanji ", "हाँ ", "Haan, "]) + s
    s = s + rnd.choice(["", ".", "।", "!", " "])
    return unicodedata.normalize(rnd.choice(["NFC", "NFD"]), s)


def yes_forms(item):
    rnd = random.Random(f"{SEED}:{item['id']}")
    pred, _ = PRED[item["id"]]
    out = []
    for b in roman_done(pred):
        out += [b, b.replace(" ", ""), b + " hai"]
        out += [_dress(rnd, b) for _ in range(2)]
    for b in dev_done(pred):
        out += [b, unicodedata.normalize("NFD", b), rnd.choice(["हाँ ", "हां ", "haan "]) + b]
    nums = [w for w in _tokens(normalize_number_speech(item["say"].lower())) if w.isdigit()]
    if nums:  # the prompt's own duration, said back with the predicate
        spelled = [w for w in _tokens(item["say"].lower()) if normalize_number_speech(w) == nums[0]][0]
        out += [f"haan {nums[0]} minute {' '.join(pred)}", f"{spelled} minute ho gaya", f"{spelled} minute {' '.join(pred)} hai"]
    return list(dict.fromkeys(o for o in out if o.strip()))


def _is_prompt_run(form, say):
    """The form is a contiguous run of the prompt (Roman or spoken): text alone cannot tell it from a TTS echo."""
    for prompt in (say, to_spoken(say)):
        h = _tokens(normalize_number_speech(unicodedata.normalize("NFC", form).lower()))
        p = _tokens(normalize_number_speech(prompt.lower()))
        if h and any(p[i:i + len(h)] == h for i in range(len(p) - len(h) + 1)):
            return True
    return False


YES_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in yes_forms(c) if not _is_prompt_run(t, c["say"])]
TAIL_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in yes_forms(c) if _is_prompt_run(t, c["say"])]

GENERIC_YES = ["haan", "ho gaya", "hogaya", "done", "theek hai", "thik hai", "bilkul", "kar liya", "karliya",
               "kar diya", "haanji", "हाँ", "हो गया", "कर दिया", "कर लिया", "हा", "हान"]


def no_forms(item):
    pred, obj = PRED[item["id"]]
    main, ps = pred[0], " ".join(pred)
    dmain = to_spoken(main)
    out = ["nahi", "nahin", "nhi", "nai", "na", "mat", "abhi nahi", "abhi tak nahi", "not yet", "नहीं", "नही",
           "अभी नहीं", "haan nahi", "हाँ नहीं",
           f"{main} nahi hai", f"nahi {ps}", f"{main}nahi", f"{ps} nahi", f"abhi {main} nahi", f"haan {ps} nahi",
           f"{ps} nhi hai", f"abhi tak {ps} nahi", f"{dmain} नहीं है", f"अभी {dmain} नहीं"]
    if obj:
        out.append(f"{obj} nahi {ps}")
    if len(pred) == 2:
        out += [f"{main} nahi {pred[1]}", f"{main}anahi"]
        if pred[1] == "diya":
            out.append(f"nahi {main}a")                 # "nahi nikala"
    return list(dict.fromkeys(out))


def question_forms(item):
    pred, _ = PRED[item["id"]]
    ps = " ".join(pred)
    dps = to_spoken(ps)
    return [f"{ps} hai kya", f"kya {ps}?", f"{ps}?", f"kya {ps} hai", f"haan {ps} kya?", f"क्या {dps}", f"{dps} है?"]


# Hand table (semantic only): the state that contradicts an item's action, which its text cannot give.
CONTRADICT = {
    "key_off": ["on hai", "chalu hai", "abhi on hai", "haan on hai", "key on hai", "ऑन है", "चालू है"],
    "mcb_off": ["laga hua hai", "abhi laga hai", "haan connected hai", "लगा हुआ है"],
    "gloves": ["bina gloves ke", "haan bina gloves"],
    "discharge_wait": ["abhi abhi disconnect kiya"],
}


def contradict_forms(item):
    out = list(CONTRADICT.get(item["id"], []))
    pred, _ = PRED[item["id"]]
    nums = [int(w) for w in _tokens(normalize_number_speech(item["say"].lower())) if w.isdigit()]
    for n in nums:  # another duration than the prompt's own
        for w in ("ek", "teen", "das"):
            d = int(normalize_number_speech(w))
            if d != n:
                out += [f"haan {d} minute {' '.join(pred)}", f"{d} minute ho gaya", f"हाँ {d} मिनट {to_spoken(' '.join(pred))}",
                        f"{w} minute {' '.join(pred)}"]
    out += ["haanji 72 volt", "haan 60 volt", "haan 48 volt", "हाँ 72 वोल्ट", "haan 72 volt scooter"]
    return list(dict.fromkeys(out))


def cross_forms(k):
    """Another item's action, done, with no generic yes word: it does not confirm item k."""
    mine = set(PRED[IDS[k]][0])
    out = []
    for j, c in enumerate(CHECKLIST):
        if j == k:
            continue
        pred, obj = PRED[c["id"]]
        if mine & set(pred):
            continue
        ps = " ".join(pred)
        out += [f"{obj} {ps} hai" if obj else f"{ps} hai", ps + (" hain" if _kind(pred) == "participle" else " hai")]
    return list(dict.fromkeys(out))


# ---- drivers --------------------------------------------------------------------------------------------------
def _at_item(k):
    e = Engine()
    s = e.new_session()
    e.turn(s.id, INTAKE)
    for _ in range(k):
        e.turn(s.id, "haan")
    assert e.sessions[s.id].state == "SAFETY" and e.sessions[s.id].safety_index == k
    return e, s.id


def _confirmed(e, sid):
    return [x["item"] for x in e.sessions[sid].log if x["kind"] == "safety_confirmed"]


def _assert_yes(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert _confirmed(e, sid) == IDS[:k + 1], f"{t!r} at {IDS[k]}: {r['say']!r}"
    assert s.state != "SAFETY" or s.safety_index == k + 1, r["say"]


def _assert_not_yes(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert s.state == "SAFETY" and s.safety_index == k, f"{t!r} CONFIRMED {IDS[k]}: {r['say']!r}"
    assert _confirmed(e, sid) == IDS[:k], f"{t!r} at {IDS[k]}: {r['say']!r}"
    return r


# ---- 0. the generator sees what the text says ------------------------------------------------------------------
def test_predicates_extracted_from_item_text():
    for c in CHECKLIST:
        pred, _ = PRED[c["id"]]
        assert pred and " ".join(pred) in c["say"].lower(), c
    assert {"off hai", "nikal di", "nikal diya"} <= {t for k, t in YES_CASES + TAIL_CASES}  # the reported cases
    assert set(CONTRADICT) <= set(IDS)


# ---- 1. YES: the item's own action in a done form ------------------------------------------------------------
@pytest.mark.parametrize("k,t", YES_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in YES_CASES])
def test_done_form_of_own_action_confirms(k, t):
    _assert_yes(k, t)


@pytest.mark.parametrize("k,t", TAIL_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in TAIL_CASES])
def test_done_form_equal_to_prompt_tail_confirms(k, t):
    """"off hai", "nikal diya", "pehne hain": the user's reported yes, though also a run of the prompt tail."""
    _assert_yes(k, t)


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", GENERIC_YES)
def test_generic_yes_confirms_every_item(k, t):
    _assert_yes(k, t)


def test_done_forms_via_api():
    """/api/turn: every generated yes form of mcb_off (the reported item) confirms it and logs it."""
    k = IDS.index("mcb_off") if "mcb_off" in IDS else 0
    c = TestClient(app)
    bad = []
    for t in [t for kk, t in YES_CASES + TAIL_CASES if kk == k]:
        sid = c.post("/api/session").json()["session_id"]
        c.post("/api/turn", json={"session_id": sid, "text": INTAKE})
        for _ in range(k):
            c.post("/api/turn", json={"session_id": sid, "text": "haan"})
        r = c.post("/api/turn", json={"session_id": sid, "text": t}).json()
        log = c.get(f"/api/session/{sid}/log").json()["log"]
        if [x["item"] for x in log if x["kind"] == "safety_confirmed"] != IDS[:k + 1]:
            bad.append((t, r["say"]))
    assert not bad, bad[:8]


# ---- 2. NO, questions, contradictions, other items: never a yes -----------------------------------------------
NO_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in no_forms(c)]
Q_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in question_forms(c)]
CONTRA_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in contradict_forms(c)]
CROSS_CASES = [(k, t) for k in range(len(CHECKLIST)) for t in cross_forms(k)]


@pytest.mark.parametrize("k,t", NO_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in NO_CASES])
def test_negation_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k,t", Q_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in Q_CASES])
def test_question_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k,t", CONTRA_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in CONTRA_CASES])
def test_contradicting_value_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k,t", CROSS_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in CROSS_CASES])
def test_other_items_action_does_not_confirm_this_item(k, t):
    _assert_not_yes(k, t)


# ---- 3. bare copula: never a confirmation, and a clear re-ask --------------------------------------------------
COPULA_FORMS = ["hai", "hain", "है", "हैं", "Hai.", "है।"]


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", COPULA_FORMS)
def test_bare_copula_never_confirms_and_gets_clear_reask(k, t):
    e, sid = _at_item(k)
    prev = [x["text"] for x in e.sessions[sid].log if x["kind"] == "said"][-1]
    r = _assert_not_yes(k, t)
    assert r["say"] != prev, f"{t!r}: same prompt again"
    assert r["say"] != ECHO_REPLY + prev, f"{t!r}: plain echo reply"
    assert not r["say"].startswith(NOT_CONFIRMED), f"{t!r}: 'Jab tak' repeat"


# ---- 4. read-back: a done form with another number never confirms a reading ------------------------------------
def test_done_form_with_number_never_confirms_reading_readback():
    e, sid = _at_item(0)
    for _ in CHECKLIST:
        e.turn(sid, "haan")
    e.turn(sid, "haan")  # 48 V class read-back
    step = STEPS[0]
    spec = SPECS[step["spec"]["48V"] if isinstance(step["spec"], dict) and "48V" in step["spec"]
                 else (list(step["spec"].values())[0] if isinstance(step["spec"], dict) else step["spec"])]
    e.turn(sid, fmt((spec["min"] + spec["max"]) / 2, spec["unit"]))
    assert e.sessions[sid].state == "CONFIRM_READING"
    e.turn(sid, "haan 5 minute wait kiya")
    assert e.sessions[sid].state == "CONFIRM_READING" and not e.sessions[sid].trace


# ---- 5. another item's verb with THIS item's own object is a yes for this item --------------------------------
# The object nouns come from the item's own text ("MCB ya disconnect", "ignition key"). "key nikal di" at key off
# (key removed, so the ignition is off) is treated as a yes; "pehne hain" at key off (no key word) stays a no-yes.
OWN_OBJECT_YES = [("mcb_off", "MCB off kar diya"), ("mcb_off", "mcb off hai"), ("mcb_off", "disconnect off kar diya"),
                  ("key_off", "key nikal di")]


@pytest.mark.parametrize("item_id,t", OWN_OBJECT_YES, ids=[f"{i}:{t!r}" for i, t in OWN_OBJECT_YES])
def test_other_items_verb_with_own_object_confirms(item_id, t):
    _assert_yes(IDS.index(item_id), t)


@pytest.mark.parametrize("t", ["pehne hain", "haan gloves pehne hain", "nikal diya hai"])
def test_other_items_verb_without_own_object_does_not_confirm(t):
    _assert_not_yes(IDS.index("key_off"), t)


# ---- 6. echo guard kept: longer runs of the prompt and ASR-digit tails are still echoes -----------------------
@pytest.mark.parametrize("k,t", [(0, "key off hai"), (3, "5 minute wait kiya hai"), (3, "5 मिनट वेट किया है"),
                                 (3, "Disconnect ke baad paanch minute wait kiya hai")])
def test_longer_or_digit_echo_still_blocked(k, t):
    r = _assert_not_yes(k, t)
    assert r["say"].startswith(ECHO_REPLY), r["say"]
