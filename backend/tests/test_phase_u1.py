"""Phase U1: one reply classifier for every pending yes/no question (SOP checklist items and reading read-backs).

Bugs seen in real Chrome (30 Nov):
  * At "Disconnect ke baad paanch minute wait kiya hai?" the mechanic said "kiya maine": the prompt was repeated.
  * "हां वेट किया मैंने" did not advance either ("मैंने" romanizes to "mainne", which the T2 infinitive mark "-nne"
    reads as "still to do").
  * At "Aapne 52 volt bola. Sahi hai?" the reply "सही है" was refused. The refusal itself was the echo guard
    (Phase U4, NOT tested here); U1 only requires that the classifier calls "सही है" a yes. End to end this file
    uses forms that are not a run of the prompt (e.g. "हाँ सही है"), so the echo guard is never the reason.

CONTRACT (the Fixer implements this in backend/app/engine.py without editing these tests)
-----------------------------------------------------------------------------------------
    Engine.classify_reply(self, s: Session, text: str) -> str      # s = engine.sessions[session_id]

  * Returns exactly one of "yes", "no", "number", "unclear".
  * Pure: it reads the session and never changes it (no state change, no log entry, the pending value is kept).
  * The pending question comes from the session:
        s.state == "SAFETY"           -> the item tree["safety_checklist"][s.safety_index]
        s.state == "CONFIRM_READING"  -> the read-back "Aapne <s.pending_value in the step's unit> bola. Sahi hai?"
  * "yes": the reply says the pending question is done / true. The question supplies the object, so a bare done
    form is a yes for the current item: kar diya, kar liya, ho gaya, pura hua, pura ho gaya, pura kar diya (and the
    bare light verb "kiya" at an item whose own predicate is "<verb> kiya", e.g. "wait kiya"), with an optional
    pronoun (maine / humne / मैंने / हमने) before or after it and an optional haan / हां lead. The item's own verb or
    object in a done form, with the same pronouns and word orders, is a yes. At a read-back: the read-back's own
    words ("sahi", "सही", "bola" with a pronoun), "theek hai", or the same value in the same unit.
  * "no": a negation or a not-done form anywhere: "nahi kiya", "abhi nahi", "baki hai", "नहीं किया", "अभी नहीं",
    "बाकी है"; a future ("karunga", "kar dunga", "करूंगा") or progressive ("kar raha hoon", "कर रहा हूँ") form.
    At a read-back: "nahi", "galat", "nahi bola", "sahi nahi hai".
  * "number": the reply states a value the question did not supply. At an SOP item: a duration or voltage other
    than the item's own (any value at an item that has none). At a read-back: any number other than the pending
    value, or the pending number in another unit. A different value wins over a yes word ("haan 53 volt").
  * "unclear": anything else, including a bare copula ("hai", "है"), a question ("kya kiya", "क्या किया?",
    "kiya kya", "sahi hai kya?") and filler ("hmm", "achha").
  * Never "yes" (safety must not loosen): a bare copula, any negation, a future or progressive form, a question,
    another number or unit, or a done form that names ANOTHER checklist item's verb or object (taken from the tree)
    without naming the current item's own object. (T2 kept: another item's verb WITH this item's own object, e.g.
    "MCB off kar diya" at the MCB item, stays a yes; this file never generates that combination as a "cross" case.)
  * Understanding must come from the pending question plus Phase T's phonetic key, negation, not-done and question
    checks, never from a list of accepted replies. These tests are generative for that reason: replies are built
    from verb forms (grammar) and the item's own verb / object, read FROM THE TREE JSON and the read-back prompt.

Engine wiring (end to end through Engine.turn):
  * SOP item: yes ticks exactly that item (one "safety_confirmed" log entry, safety_index + 1); no takes the no
    path (the item's "if_no" instruction and SOP_LOCK_LINE, nothing ticked); unclear / number tick nothing.
  * Read-back: yes confirms the pending reading (a "reading_confirmed" entry, one trace entry); no clears it
    (state AWAIT_READING, pending_value None); unclear keeps it pending (CONFIRM_READING, same pending_value);
    number confirms nothing.

Spec decisions made here:
  * Bare "kiya" is a yes only at an item whose own predicate uses "kiya" (discharge_wait, read from the tree):
    test_phase_t2_generic requires bare "kiya" NOT to confirm key_off / mcb_off / gloves, so "kiya maine" at those
    items is left untested.
  * Future and progressive forms classify as "no" (the engine already takes the no path for not-done forms).
  * Questions and bare copula classify as "unclear"; a done form naming another item is only required to be
    "not yes" (unclear, no or number are all acceptable).
  * End-to-end cases exclude forms that are a run of 3+ tokens of the prompt (or wholly a run of it): those meet
    the echo guard, which is Phase U4's.
"""
import json
import random
import re
import unicodedata
from pathlib import Path

import pytest

from app.engine import SOP_LOCK_LINE, Engine, _tokens, fmt, normalize_number_speech
from app.spoken import to_spoken

DATA = Path(__file__).resolve().parents[1] / "data"
TREE = json.loads((DATA / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
CORPUS = json.loads((DATA / "corpus_demo_ds1.json").read_text(encoding="utf-8"))
CHECKLIST = TREE["safety_checklist"]
IDS = [c["id"] for c in CHECKLIST]
STEPS = TREE["steps"]
SPECS = {e["id"]: e for e in CORPUS["specs"]}
CLASS_SAY = {c["id"]: c["say"] for c in CORPUS["vehicle_classes"]}
INTAKE = "scooter charge nahi ho raha"
SEED = 20261130
LABELS = {"yes", "no", "number", "unclear"}

# ---- grammar (verb forms, not accepted replies) ------------------------------------------------------------------
COPULA = {"hai", "hain"}
LIGHT = {"diya", "kiya", "liya"}
# (Roman, Devanagari, transitive): a transitive form takes a pronoun subject ("maine kar diya"), "ho gaya" does not.
GENERIC_DONE = [("kar diya", "कर दिया", True), ("kar liya", "कर लिया", True), ("ho gaya", "हो गया", False),
                ("pura hua", "पूरा हुआ", False), ("pura ho gaya", "पूरा हो गया", False),
                ("pura kar diya", "पूरा कर दिया", True)]
BARE_KIYA = ("kiya", "किया", True)  # only where the item's own predicate is "<verb> kiya"
PRONOUNS = {"r": ["maine", "humne", "Maine"], "d": ["मैंने", "हमने"]}
LEADS = {"r": ["haan ", "haanji ", "Haan, ", "ha "], "d": ["हां ", "हाँ ", "हाँ जी "]}
TAILS = ["", "", ".", "!", "।"]
FUTURE = {"r": ["lunga", "dunga", "karunga"], "d": ["लूंगा", "दूंगा", "करूंगा"]}
PROGRESSIVE = {"r": ["raha hoon", "rahe hain"], "d": ["रहा हूँ", "रहे हैं"]}
NEG = {"r": "nahi", "d": "नहीं"}
STILL_LEFT = {"r": ["baki hai", "abhi baki hai"], "d": ["बाकी है", "अभी बाकी है"]}
NOT_YET = {"r": ["abhi nahi", "abhi tak nahi"], "d": ["अभी नहीं", "अभी तक नहीं"]}


def _dev(word):
    """Devanagari of a Roman word via the repo's own to_spoken, or None when it has no Devanagari form."""
    d = to_spoken(word)
    return None if re.search(r"[A-Za-z]", d) else d


def parse_item(say):
    """From the item's own text: predicate words, verb base for not-done forms, object phrases, own values.

    'Main battery MCB ya disconnect nikal diya hai?' -> pred ['nikal', 'diya'], base 'nikal',
    objects ['disconnect', 'MCB']; 'Disconnect ke baad paanch minute wait kiya hai?' -> objects ['paanch minute']."""
    body = say.split(":", 1)[-1]
    toks = re.findall(r"[A-Za-z]+", body)
    while toks and toks[-1].lower() in COPULA:
        toks.pop()
    pred = [toks.pop().lower()]
    if pred[0] in LIGHT and toks:
        pred.insert(0, toks.pop().lower())
    phrases, cur = [], []
    while toks and len([w for p in phrases for w in p.split()]) + len(cur) < 2:
        w = toks.pop()
        if w.lower() in ("ya", "aur", "or"):
            if cur:
                phrases.append(" ".join(cur))
            cur = []
            continue
        cur.insert(0, w)
    if cur:
        phrases.append(" ".join(cur))
    objects = []
    for p in phrases:
        objects.append(p)
        words = p.split()
        if len(words) > 1 and not any(normalize_number_speech(w.lower()).isdigit() for w in words):
            objects.append(words[-1])  # the head noun alone: "key", "gloves"
    if len(pred) == 2:
        kind = "light"
    elif re.search(r"[^aeiou]e$", pred[0]) and len(pred[0]) > 3:
        kind = "participle"
    else:
        kind = "state"
    values = {w for w in _tokens(normalize_number_speech(say.lower())) if w.isdigit()}
    return {"pred": pred, "kind": kind, "objects": list(dict.fromkeys(objects)), "values": values,
            "words": {w.lower() for w in re.findall(r"[A-Za-z]+", say)}}


ITEM = {c["id"]: parse_item(c["say"]) for c in CHECKLIST}


def own_done(info):
    """The item's own verb in done forms: [(roman, devanagari or None, transitive)]."""
    pred, kind = info["pred"], info["kind"]
    main = pred[0]
    dmain = _dev(main)
    out = []
    if kind == "light" and pred[1] == "kiya":
        out += [(f"{main} kiya", dmain and f"{dmain} किया", True), (f"{main} kar liya", dmain and f"{dmain} कर लिया", True)]
    elif kind == "light":
        out += [(f"{main} {pred[1]}", dmain and f"{dmain} दिया", True), (f"{main} di", dmain and f"{dmain} दी", True),
                (f"{main} de diya", dmain and f"{dmain} दे दिया", True)]
    elif kind == "participle":
        stem = main[:-1]
        schwa = stem[:-1] + "e" + stem[-1]  # "pehne" -> "pehen"
        dstem = dmain[:-1] if dmain and dmain.endswith("े") else None
        out += [(main, dmain, True), (f"{schwa} liye", dstem and f"{dstem} लिए", True)]
    else:
        out += [(f"{main} kar diya", dmain and f"{dmain} कर दिया", True), (f"{main} ho gaya", dmain and f"{dmain} हो गया", False)]
    return out


def verb_base(info):
    """The verb stem a future / progressive form attaches to: 'wait', 'nikal', 'pehen', 'off kar'."""
    pred, kind = info["pred"], info["kind"]
    if kind == "light":
        return pred[0]
    if kind == "participle":
        stem = pred[0][:-1]
        return stem[:-1] + "e" + stem[-1]
    return pred[0] + " kar"


def _obj_dev(obj):
    parts = [_dev(w) or w for w in obj.split()]
    return " ".join(parts)


def compose(rnd, base, transitive, script):
    """Leads, pronoun before / after, punctuation and Unicode normal form around one done form."""
    leads, prons = LEADS[script], PRONOUNS[script]
    out = [base, rnd.choice(leads) + base]
    if transitive:  # both word orders, plainly, then dressed with a random lead / pronoun / punctuation
        out += [f"{prons[0]} {base}", f"{base} {prons[0]}", f"{leads[0]}{base} {prons[0]}"]
        out += [f"{rnd.choice(prons)} {base}", f"{base} {rnd.choice(prons)}",
                f"{rnd.choice(leads)}{rnd.choice(prons)} {base}", f"{rnd.choice(leads)}{base} {rnd.choice(prons)}"]
    out = [o + rnd.choice(TAILS) if i > 4 else o for i, o in enumerate(out)]
    if script == "d":
        out += [unicodedata.normalize("NFD", o) for o in out[:2]]
    return out


def _bases(info, item_id, with_generic=True, with_own=True):
    """[(base, transitive, script)] of done forms for one item."""
    out = []
    if with_generic:
        gens = GENERIC_DONE + ([BARE_KIYA] if info["kind"] == "light" and info["pred"][1] == "kiya" else [])
        for r, d, tr in gens:
            out += [(r, tr, "r"), (d, tr, "d")]
    if with_own:
        for r, d, tr in own_done(info):
            out.append((r, tr, "r"))
            if d:
                out.append((d, tr, "d"))
            for obj in info["objects"]:
                out.append((f"{obj} {r}", tr, "r"))
                if d:
                    out.append((f"{_obj_dev(obj)} {d}", tr, "d"))
    return out


def sop_yes_forms(k):
    item_id = IDS[k]
    info = ITEM[item_id]
    rnd = random.Random(f"{SEED}:yes:{item_id}")
    out = []
    for base, tr, script in _bases(info, item_id):
        out += compose(rnd, base, tr, script)
    if info["values"]:  # the item's own value said back in digits: still this item's value
        n = sorted(info["values"])[0]
        out += [f"{n} minute {' '.join(info['pred'])} maine", f"haan maine {n} minute {' '.join(info['pred'])}"]
    return list(dict.fromkeys(o for o in out if o.strip()))


def sop_no_forms(k):
    info = ITEM[IDS[k]]
    rnd = random.Random(f"{SEED}:no:{IDS[k]}")
    main = info["pred"][0]
    dmain = _dev(main)
    out = ["nahi kiya", "nahi kiya maine", "maine nahi kiya", "abhi nahi kiya", "नहीं किया", "मैंने नहीं किया",
           "नहीं किया मैंने", f"{main} nahi kiya", f"maine {main} nahi kiya", f"nahi, {main} nahi kiya"]
    if dmain:
        out += [f"{dmain} नहीं किया", f"मैंने {dmain} नहीं किया"]
    for script in ("r", "d"):
        out += NOT_YET[script] + STILL_LEFT[script]
        out += [rnd.choice(LEADS[script]) + w for w in STILL_LEFT[script]]
    for obj in info["objects"]:
        out += [f"{obj} abhi baki hai", f"{obj} nahi kiya"]
    return list(dict.fromkeys(out))


def sop_future_progressive_forms(k):
    info = ITEM[IDS[k]]
    base = verb_base(info)
    dbase = " ".join(_dev(w) or "" for w in base.split()).strip()
    dbase = dbase if dbase and len(dbase.split()) == len(base.split()) else None
    out = ["karunga", "kar dunga", "kar lunga", "haan karunga", "करूंगा", "कर दूंगा", "हां करूंगा",
           "kar raha hoon", "haan kar raha hoon", "कर रहा हूँ", "हाँ कर रहा हूँ"]
    for f in FUTURE["r"]:
        out += [f"{base} {f}", f"haan {base} {f}", f"main {base} {f}"]
    for p in PROGRESSIVE["r"]:
        out += [f"{base} {p}", f"haan {base} {p}"]
    if dbase:
        out += [f"{dbase} {f}" for f in FUTURE["d"]] + [f"{dbase} {p}" for p in PROGRESSIVE["d"]]
    return list(dict.fromkeys(out))


def sop_question_forms(k):
    info = ITEM[IDS[k]]
    ps = " ".join(info["pred"])
    dps = " ".join(_dev(w) or w for w in ps.split())
    return list(dict.fromkeys(["kya kiya", "क्या किया?", "kiya kya", "kiya kya?", "kya kiya?", "kya ho gaya?",
                               "हो गया क्या?", f"kya maine {ps}?", f"{ps} kya?", f"क्या {dps}?", f"{ps} maine kya?",
                               "kar diya kya?", "क्या कर दिया?"]))


COPULA_FORMS = ["hai", "है", "hain", "हैं", "Hai.", "है।"]


def sop_number_forms(k):
    info = ITEM[IDS[k]]
    ps = " ".join(info["pred"])
    out = ["haan 48 volt", "maine 60 volt", "हाँ 72 वोल्ट", "48 volt ho gaya"]
    for w in ("ek", "teen", "das"):
        d = normalize_number_speech(w)
        if d in info["values"]:
            continue
        out += [f"{w} minute {ps} maine", f"maine {d} minute {ps}", f"haan {d} minute ho gaya", f"{w} minute kar liya"]
    return list(dict.fromkeys(out))


def sop_cross_forms(k):
    """Done forms that name ANOTHER item's verb or object (from the tree) and not this item's own object."""
    me = ITEM[IDS[k]]
    rnd = random.Random(f"{SEED}:cross:{IDS[k]}")
    out = []
    for j, c in enumerate(CHECKLIST):
        if j == k:
            continue
        other = ITEM[c["id"]]
        # another item's verb, done (skipped when it shares a word with this item's own predicate)
        if not set(other["pred"]) & set(me["pred"]):
            for r, d, tr in own_done(other):
                out += [r + (" hai" if not tr else ""), f"maine {r}" if tr else f"haan {r}", f"{r} maine" if tr else r]
                if d:
                    out += [f"मैंने {d}" if tr else f"हाँ {d}", f"हां {d} मैंने" if tr else d]
        # another item's object with a generic done form or with this item's own verb
        for obj in other["objects"]:
            if {w.lower() for w in obj.split()} & me["words"]:
                continue  # "disconnect" is also in the discharge_wait item's own text
            gen_r, gen_d, gen_tr = rnd.choice([g for g in GENERIC_DONE if g[2]])
            out += [f"maine {obj} {gen_r}", f"{obj} ho gaya", f"haan {obj} {gen_r} maine", f"{_obj_dev(obj)} {gen_d}"]
            for r, d, tr in own_done(me)[:1]:
                out += [f"maine {obj} {r}", f"{obj} {r} maine"]
                if d:
                    out.append(f"मैंने {_obj_dev(obj)} {d}")
    return list(dict.fromkeys(out))


# ---- drivers ----------------------------------------------------------------------------------------------------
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


def _spec_id(step, cls):
    return step["spec"][cls] if isinstance(step["spec"], dict) else step["spec"]


def _mid(spec_id):
    sp = SPECS[spec_id]
    return (sp["min"] + sp["max"]) / 2, sp["unit"]


def _at_readback(cls, step_index, value=None):
    """A session at the read-back of step `step_index`; earlier steps pass with in-spec corpus values."""
    e, sid = _at_item(0)
    for _ in CHECKLIST:
        e.turn(sid, "haan")
    r = e.turn(sid, CLASS_SAY[cls])
    assert e.sessions[sid].state == "CONFIRM_CLASS", r["say"]
    r = e.turn(sid, "haan")
    for i, step in enumerate(STEPS[:step_index + 1]):
        assert e.sessions[sid].step_id == step["id"], r["say"]
        v, unit = _mid(_spec_id(step, cls))
        if i == step_index and value is not None:
            v = value
        r = e.turn(sid, fmt(v, unit))
        assert e.sessions[sid].state == "CONFIRM_READING", r["say"]
        if i < step_index:
            r = e.turn(sid, "haan")
    return e, sid, r["say"]


def _longest_run(a, b):
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            n = 0
            while i + n < len(a) and j + n < len(b) and a[i + n] == b[j + n]:
                n += 1
            best = max(best, n)
    return best


def _echo_like(form, prompt):
    """Test-side: the form is wholly a run of the prompt, or shares 3+ tokens in a row with it (Roman or spoken).
    Such forms meet the echo guard (Phase U4), so they are left out of the end-to-end tests here."""
    h = _tokens(normalize_number_speech(unicodedata.normalize("NFC", form).lower()))
    for p in (prompt, to_spoken(prompt)):
        pt = _tokens(normalize_number_speech(unicodedata.normalize("NFC", p).lower()))
        run = _longest_run(h, pt)
        if h and (run == len(h) or run >= 3):
            return True
    return False


def _classify(e, sid, t):
    s = e.sessions[sid]
    before = (s.state, s.safety_index, s.pending_value, s.step_id, len(s.log), len(s.trace))
    got = e.classify_reply(s, t)
    after = (s.state, s.safety_index, s.pending_value, s.step_id, len(s.log), len(s.trace))
    assert before == after, f"classify_reply changed the session for {t!r}"
    assert got in LABELS, f"{t!r}: {got!r} is not one of {sorted(LABELS)}"
    return got


def _cases(gen, ks=range(len(CHECKLIST))):
    return [(k, t) for k in ks for t in gen(k)]


def _ids(cases):
    return [f"{IDS[k]}:{t!r}" for k, t in cases]


def _e2e(cases):
    return [(k, t) for k, t in cases if not _echo_like(t, CHECKLIST[k]["say"])]


SOP_YES = _cases(sop_yes_forms)
SOP_NO = _cases(sop_no_forms)
SOP_NOT_DONE = _cases(sop_future_progressive_forms)
SOP_Q = _cases(sop_question_forms)
SOP_COPULA = _cases(lambda k: COPULA_FORMS)
SOP_NUMBER = _cases(sop_number_forms)
SOP_CROSS = _cases(sop_cross_forms)


# ---- 0. the generators read the tree ------------------------------------------------------------------------------
def test_generators_read_items_from_tree():
    for c in CHECKLIST:
        info = ITEM[c["id"]]
        assert " ".join(info["pred"]) in c["say"].lower() and info["objects"], (c["id"], info)
    wait = IDS.index("discharge_wait")
    assert "kiya maine" in sop_yes_forms(wait) and "किया मैंने" in sop_yes_forms(wait)
    assert any(t.startswith(("हां वेट किया मैंने", "हाँ वेट किया मैंने")) for t in sop_yes_forms(wait))
    assert all("kiya" != t for k in range(len(CHECKLIST)) if k != wait for t in sop_yes_forms(k))
    assert {"baki hai", "abhi nahi", "nahi kiya", "नहीं किया", "अभी नहीं", "बाकी है"} <= set(sop_no_forms(0))
    assert SOP_CROSS and all(sop_cross_forms(k) for k in range(len(CHECKLIST)))


def test_classify_reply_is_an_engine_method():
    assert callable(getattr(Engine, "classify_reply", None)), "Engine.classify_reply(s, text) is the U1 contract"


# ---- 1. the reported bugs, as they were said ----------------------------------------------------------------------
REPORTED_SOP = ["kiya maine", "हां वेट किया मैंने", "किया मैंने", "ho gaya", "kar diya", "pura hua", "हो गया",
                "कर दिया"]


@pytest.mark.parametrize("t", REPORTED_SOP)
def test_reported_discharge_wait_replies_classify_yes(t):
    e, sid = _at_item(IDS.index("discharge_wait"))
    assert _classify(e, sid, t) == "yes"


@pytest.mark.parametrize("t", REPORTED_SOP)
def test_reported_discharge_wait_replies_tick_the_item(t):
    k = IDS.index("discharge_wait")
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    assert _confirmed(e, sid) == IDS[:k + 1], f"{t!r}: {r['say']!r}"


@pytest.mark.parametrize("t", ["सही है", "sahi hai", "हाँ सही है", "haan sahi hai"])
def test_reported_readback_sahi_hai_classifies_yes(t):
    e, sid, _ = _at_readback("48V", 0, value=52.0)
    assert _classify(e, sid, t) == "yes"


def test_reported_readback_haan_sahi_hai_confirms_end_to_end():
    """'सही है' alone meets the echo guard (U4); 'हाँ सही है' is not a prompt run, so only U1 decides it."""
    e, sid, _ = _at_readback("48V", 0, value=52.0)
    r = e.turn(sid, "हाँ सही है")
    assert [x for x in e.sessions[sid].log if x["kind"] == "reading_confirmed"], r["say"]


# ---- 2. SOP items: classifier ---------------------------------------------------------------------------------
@pytest.mark.parametrize("k,t", SOP_YES, ids=_ids(SOP_YES))
def test_sop_done_form_classifies_yes(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "yes"


@pytest.mark.parametrize("k,t", SOP_NO, ids=_ids(SOP_NO))
def test_sop_not_done_classifies_no(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "no"


@pytest.mark.parametrize("k,t", SOP_NOT_DONE, ids=_ids(SOP_NOT_DONE))
def test_sop_future_or_progressive_classifies_no(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "no"


@pytest.mark.parametrize("k,t", SOP_Q, ids=_ids(SOP_Q))
def test_sop_question_classifies_unclear(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "unclear"


@pytest.mark.parametrize("k,t", SOP_COPULA, ids=_ids(SOP_COPULA))
def test_sop_bare_copula_classifies_unclear(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "unclear"


@pytest.mark.parametrize("k,t", SOP_NUMBER, ids=_ids(SOP_NUMBER))
def test_sop_other_value_classifies_number(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "number"


@pytest.mark.parametrize("k,t", SOP_CROSS, ids=_ids(SOP_CROSS))
def test_sop_other_items_verb_or_object_is_never_yes(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) != "yes"


# ---- 3. SOP items: end to end ---------------------------------------------------------------------------------
SOP_YES_E2E = _e2e(SOP_YES)
SOP_NO_E2E = _e2e(SOP_NO)
SOP_NEVER_E2E = _e2e(SOP_NOT_DONE + SOP_Q + SOP_COPULA + SOP_NUMBER + SOP_CROSS)


def _assert_not_ticked(e, sid, k, t, r):
    s = e.sessions[sid]
    assert s.state == "SAFETY" and s.safety_index == k, f"{t!r} CONFIRMED {IDS[k]}: {r['say']!r}"
    assert _confirmed(e, sid) == IDS[:k], f"{t!r} at {IDS[k]}: {r['say']!r}"


@pytest.mark.parametrize("k,t", SOP_YES_E2E, ids=_ids(SOP_YES_E2E))
def test_sop_yes_ticks_exactly_that_item(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert _confirmed(e, sid) == IDS[:k + 1], f"{t!r} at {IDS[k]}: {r['say']!r}"
    assert s.state != "SAFETY" or s.safety_index == k + 1, r["say"]


@pytest.mark.parametrize("k,t", SOP_NO_E2E, ids=_ids(SOP_NO_E2E))
def test_sop_no_takes_the_no_path(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    _assert_not_ticked(e, sid, k, t, r)
    assert CHECKLIST[k]["if_no"] in r["say"] and SOP_LOCK_LINE in r["say"], f"{t!r}: {r['say']!r}"


@pytest.mark.parametrize("k,t", SOP_NEVER_E2E, ids=_ids(SOP_NEVER_E2E))
def test_sop_never_yes_ticks_nothing(k, t):
    e, sid = _at_item(k)
    r = e.turn(sid, t)
    _assert_not_ticked(e, sid, k, t, r)


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", ["hmm", "achha", "हम्म", "अच्छा"])
def test_sop_filler_classifies_unclear_and_ticks_nothing(k, t):
    e, sid = _at_item(k)
    assert _classify(e, sid, t) == "unclear"
    r = e.turn(sid, t)
    _assert_not_ticked(e, sid, k, t, r)


# ---- 4. reading read-backs --------------------------------------------------------------------------------------
# Every step that asks for a reading, at its in-spec corpus midpoint, for each class whose spec differs, plus the
# reported 52 volt at the 48 V charger step.
READBACKS = [("48V", i, None) for i in range(len(STEPS))]
READBACKS += [(c, i, None) for c in CLASS_SAY if c != "48V" for i, st in enumerate(STEPS) if isinstance(st["spec"], dict)]
READBACKS += [("48V", 0, 52.0)]
RB_IDS = [f"{c}:{STEPS[i]['id']}" + (f"@{v:g}" if v is not None else "") for c, i, v in READBACKS]
WRONG_UNIT = {"V": ("ohm", "ओम"), "ohm": ("volt", "वोल्ट"), "kohm": ("volt", "वोल्ट")}


def _readback_info(rb):
    cls, i, v = rb
    spec = SPECS[_spec_id(STEPS[i], cls)]
    value = v if v is not None else (spec["min"] + spec["max"]) / 2
    _, _, prompt = _at_readback(cls, i, v)
    m = re.search(r"(\w+) (.+) (\w+)\. (\w+) (\w+)\?$", prompt)
    assert m, prompt
    return {"prompt": prompt, "value_text": m.group(2), "verb": m.group(3).lower(), "ok": m.group(4).lower(),
            "cop": m.group(5).lower(), "value": value, "unit": spec["unit"]}


RB = [_readback_info(rb) for rb in READBACKS]


def rb_yes_forms(n):
    x = RB[n]
    vt, verb, ok, cop = x["value_text"], x["verb"], x["ok"], x["cop"]
    dvt, dverb, dok, dcop = to_spoken(vt), _dev(verb), _dev(ok), _dev(cop)
    rnd = random.Random(f"{SEED}:rbyes:{n}")
    roman = [f"{ok} {cop}", ok, f"{vt} {ok} {cop}", "theek hai", f"bilkul {ok}", f"maine {verb}", f"{verb} maine",
             f"maine {vt} {verb}", f"{vt} {verb} maine", f"maine {vt} hi {verb}", vt]
    dev = [f"{dok} {dcop}", dok, f"{dvt} {dok} {dcop}", "ठीक है", f"मैंने {dverb}", f"{dverb} मैंने",
           f"मैंने {dvt} {dverb}", f"{dvt} {dverb} मैंने", dvt]
    out = []
    for b in roman:
        out += ([] if b == vt else [b]) + [rnd.choice(LEADS["r"]) + b + rnd.choice(TAILS)]
    for b in dev:
        out += ([] if b == dvt else [b, unicodedata.normalize("NFD", b)]) + [rnd.choice(LEADS["d"]) + b + rnd.choice(TAILS)]
    return list(dict.fromkeys(out))


def rb_no_forms(n):
    x = RB[n]
    verb, ok, cop = x["verb"], x["ok"], x["cop"]
    dverb, dok, dcop = _dev(verb), _dev(ok), _dev(cop)
    return list(dict.fromkeys(["nahi", "galat", "galat hai", f"nahi {verb}", f"maine nahi {verb}",
                               f"maine ye nahi {verb}", f"{ok} nahi {cop}", "nahi, galat", "नहीं", "गलत है",
                               f"मैंने नहीं {dverb}", f"{dok} नहीं {dcop}", f"{dverb} नहीं मैंने"]))


def rb_number_forms(n):
    x = RB[n]
    other = fmt(x["value"] + 1, x["unit"])
    num = fmt(x["value"], x["unit"]).split()[0]
    wu, dwu = WRONG_UNIT[x["unit"]]
    verb, ok, cop = x["verb"], x["ok"], x["cop"]
    return list(dict.fromkeys([f"haan {other}", f"maine {other} {verb}", f"{ok} {cop}, {other}", f"haan {num} {wu}",
                               f"{num} {wu} {verb} maine", f"हाँ {to_spoken(other)}", f"मैंने {num} {dwu} {_dev(verb)}",
                               f"हां {num} {dwu}"]))


def rb_unclear_forms(n):
    x = RB[n]
    ok, cop, verb = x["ok"], x["cop"], x["verb"]
    dok, dcop = _dev(ok), _dev(cop)
    return list(dict.fromkeys(["hai", "है", "hmm", "achha", "अच्छा", f"{ok} {cop} kya?", f"{ok} {cop}?",
                               f"kya {ok} {cop}", f"{dok} {dcop}?", f"क्या {dok} {dcop}", f"{verb} kya?",
                               f"maine {verb} kya?"]))


def _rb_cases(gen):
    return [(n, t) for n in range(len(RB)) for t in gen(n)]


def _rb_ids(cases):
    return [f"{RB_IDS[n]}:{t!r}" for n, t in cases]


def _rb_e2e(cases):
    return [(n, t) for n, t in cases if not _echo_like(t, RB[n]["prompt"])]


RB_YES = _rb_cases(rb_yes_forms)
RB_NO = _rb_cases(rb_no_forms)
RB_NUMBER = _rb_cases(rb_number_forms)
RB_UNCLEAR = _rb_cases(rb_unclear_forms)


def _at_rb(n):
    cls, i, v = READBACKS[n]
    e, sid, _ = _at_readback(cls, i, v)
    return e, sid


def _confirmed_readings(e, sid):
    return [x for x in e.sessions[sid].log if x["kind"] == "reading_confirmed"]


def test_readback_generators_read_the_prompt():
    for x in RB:
        assert x["verb"] == "bola" and x["ok"] == "sahi" and x["cop"] == "hai", x  # today's template
    assert "सही है" in rb_yes_forms(len(RB) - 1) and "52 volt" in RB[-1]["prompt"]


@pytest.mark.parametrize("n,t", RB_YES, ids=_rb_ids(RB_YES))
def test_readback_yes_classifies_yes(n, t):
    e, sid = _at_rb(n)
    assert _classify(e, sid, t) == "yes"


@pytest.mark.parametrize("n,t", RB_NO, ids=_rb_ids(RB_NO))
def test_readback_no_classifies_no(n, t):
    e, sid = _at_rb(n)
    assert _classify(e, sid, t) == "no"


@pytest.mark.parametrize("n,t", RB_NUMBER, ids=_rb_ids(RB_NUMBER))
def test_readback_other_number_or_unit_classifies_number(n, t):
    e, sid = _at_rb(n)
    assert _classify(e, sid, t) == "number"


@pytest.mark.parametrize("n,t", RB_UNCLEAR, ids=_rb_ids(RB_UNCLEAR))
def test_readback_unclear_classifies_unclear(n, t):
    e, sid = _at_rb(n)
    assert _classify(e, sid, t) == "unclear"


RB_YES_E2E = _rb_e2e(RB_YES)
RB_NO_E2E = _rb_e2e(RB_NO)
RB_NUMBER_E2E = _rb_e2e(RB_NUMBER)
RB_UNCLEAR_E2E = _rb_e2e(RB_UNCLEAR)


@pytest.mark.parametrize("n,t", RB_YES_E2E, ids=_rb_ids(RB_YES_E2E))
def test_readback_yes_confirms_the_pending_reading(n, t):
    e, sid = _at_rb(n)
    pending = e.sessions[sid].pending_value
    trace_before = len(e.sessions[sid].trace)
    r = e.turn(sid, t)
    got = _confirmed_readings(e, sid)
    assert got and got[-1]["step"] == STEPS[READBACKS[n][1]]["id"], f"{t!r}: {r['say']!r}"
    assert len(e.sessions[sid].trace) == trace_before + 1 and got[-1]["reading"] == fmt(pending, RB[n]["unit"])


@pytest.mark.parametrize("n,t", RB_NO_E2E, ids=_rb_ids(RB_NO_E2E))
def test_readback_no_clears_the_pending_reading(n, t):
    e, sid = _at_rb(n)
    before = len(_confirmed_readings(e, sid))
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert len(_confirmed_readings(e, sid)) == before, f"{t!r} CONFIRMED: {r['say']!r}"
    assert s.state == "AWAIT_READING" and s.pending_value is None, f"{t!r}: {r['say']!r}"


@pytest.mark.parametrize("n,t", RB_NUMBER_E2E, ids=_rb_ids(RB_NUMBER_E2E))
def test_readback_other_number_confirms_nothing(n, t):
    e, sid = _at_rb(n)
    before = (len(_confirmed_readings(e, sid)), len(e.sessions[sid].trace))
    r = e.turn(sid, t)
    assert (len(_confirmed_readings(e, sid)), len(e.sessions[sid].trace)) == before, f"{t!r} CONFIRMED: {r['say']!r}"


@pytest.mark.parametrize("n,t", RB_UNCLEAR_E2E, ids=_rb_ids(RB_UNCLEAR_E2E))
def test_readback_unclear_keeps_the_reading_pending(n, t):
    e, sid = _at_rb(n)
    s = e.sessions[sid]
    pending, before = s.pending_value, (len(_confirmed_readings(e, sid)), len(s.trace))
    r = e.turn(sid, t)
    s = e.sessions[sid]
    assert (len(_confirmed_readings(e, sid)), len(s.trace)) == before, f"{t!r} CONFIRMED: {r['say']!r}"
    assert s.state == "CONFIRM_READING" and s.pending_value == pending, f"{t!r}: {r['say']!r}"
