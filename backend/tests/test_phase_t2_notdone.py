"""Phase T2 review, cause 1: a not-done aspect or a hedge anywhere in the reply never confirms an SOP item.

Reviewer finding: "off dunga", "key off hoga", "off hoga shayad", "haan karunga", "haan kar raha hoon",
"theek hai ruko", "nikal diya hoga", "kar diya shayad" confirmed an item. A state word ("off") is done by itself,
and a generic yes ("haan", "done", "theek hai") said with a verb that is not done yet (future, progressive,
habitual, presumptive, passive future, imperative) or with a hedge / delay word still confirmed.

The rule: the reply carries a done meaning only when nothing in it says "not yet". Forms are generated per item
from the item's own verb (derived from its text, as in test_phase_t2), with seeded leads, objects and spellings.
"""
import random
import unicodedata

import pytest

from app.spoken import to_spoken
from test_phase_t2 import CHECKLIST, IDS, PRED, _assert_not_yes, _assert_yes, _kind

SEED = 20261130
# Hindi aspect morphology (grammar, not a list of accepted replies): forms that say the action is not done yet.
FUTURE = ["dunga", "lunga", "denge", "karunga", "kar dunga", "kar lenge", "karenge", "kar doonga", "kardunga"]
PROGRESSIVE = ["kar raha hoon", "raha hoon", "kar rahe hain", "kr rha hu", "kar rahi hoon"]
HABITUAL = ["karta hoon", "karte hain", "abhi karta hoon"]
IMPERATIVE = ["karo", "kar do", "kar lo", "dijiye", "kar dijiye"]
DEV_NOT_DONE = ["दूँगा", "करूँगा", "कर दूँगा", "कर रहा हूँ", "करो", "कर दो"]
HEDGES = ["shayad", "baad mein", "thodi der mein", "lekin", "ruko", "शायद", "बाद में"]


def _main(item_id):
    """The verb a mechanic would inflect: 'off', 'nikal', 'pehen', 'wait'."""
    pred, _ = PRED[item_id]
    if _kind(pred) == "participle":
        stem = pred[0][:-1]
        return stem[:-1] + "e" + stem[-1]
    return pred[0]


def _done(item_id):
    """A done form of the item's own action that confirms on its own (checked in test_controls_confirm)."""
    pred, _ = PRED[item_id]
    kind = _kind(pred)
    main = _main(item_id)
    if kind == "light":
        return f"{main} {pred[1]}"
    return f"{main} liya" if kind == "participle" else f"{main} kar diya"


def _dress(rnd, s):
    s = rnd.choice(["", "", "haan ", "haanji ", "theek hai ", "ok ", "हाँ "]) + s
    if not any("ऀ" <= c <= "ॿ" for c in s):
        s = rnd.choice([str.lower, str.upper, str.title, lambda x: x])(s)
    s += rnd.choice(["", ".", "।", "!", " "])
    return unicodedata.normalize(rnd.choice(["NFC", "NFD"]), s)


PRED_OBJ = {i: PRED[i][1] for i in IDS}


def not_done_forms(item):
    iid = item["id"]
    rnd = random.Random(f"{SEED}:notdone:{iid}")
    main, obj, done = _main(iid), PRED_OBJ[iid], _done(iid)
    base = []
    for aux in FUTURE + PROGRESSIVE + HABITUAL + IMPERATIVE:
        base += [f"{main} {aux}", f"{obj} {main} {aux}"]
    base += [f"{main}{aux}" for aux in ("dunga", "karo", "kardo", "karlo", "lo")]  # joined
    dmain = to_spoken(main)
    base += [f"{dmain} {aux}" for aux in DEV_NOT_DONE]
    base += [f"{done} hoga", f"{done} hogi", f"{done} jayega", f"{done} ja raha hai", f"{main} hoga",
             f"{main} hi hoga", f"{main} ho jayega", f"{main} ho raha hai", f"{main} karne wala hoon"]
    for h in HEDGES:
        base += [f"{h} {done}", f"{done} {h}"]
    out = []
    for b in base:
        out += [b, _dress(rnd, b)]
    return list(dict.fromkeys(out))


REVIEW_ITEM_FORMS = {
    "key_off": ["off dunga", "key off dunga", "off lunga", "key off denge", "off hoga", "ऑफ़ होगा", "off hi hoga",
                "off hoga shayad", "shayad off hai", "key off abhi karta hoon", "key off baad mein",
                "off thodi der mein", "off hai lekin"],
    "mcb_off": ["MCB off dunga", "MCB off hoga"],
}
GENERIC_NOT_DONE = ["haan abhi karta hoon", "haan karunga", "haan kar raha hoon", "ha kar dunga", "theek hai ruko",
                    "haan wait karo", "haan pehen raha hoon", "done karunga", "nikal diya hoga", "wait kiya hoga",
                    "wait kiya jayega", "kar diya shayad"]


def generic_not_done_forms():
    rnd = random.Random(f"{SEED}:generic")
    out = list(GENERIC_NOT_DONE)
    for aux in FUTURE + PROGRESSIVE + HABITUAL + IMPERATIVE + DEV_NOT_DONE:
        for lead in ("haan", "ok", "theek hai", "bilkul", "done", "हाँ", "haanji"):
            out.append(f"{lead} {aux}")
    for h in HEDGES:
        out += [f"kar diya {h}", f"{h} ho gaya", f"haan {h}"]
    out += ["kar diya hoga", "ho gaya hoga", "kar liya hoga", "ho jayega", "haan ho jayega"]
    return list(dict.fromkeys(out + [_dress(rnd, o) for o in out[:40]]))


CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in not_done_forms(c)]
CASES += [(IDS.index(i), t) for i, ts in REVIEW_ITEM_FORMS.items() for t in ts]
GENERIC_CASES = [(k, t) for k in range(len(CHECKLIST)) for t in generic_not_done_forms()]


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
def test_controls_confirm(k):
    """Keeps the cases meaningful: the done form used above confirms by itself."""
    _assert_yes(k, _done(IDS[k]))


@pytest.mark.parametrize("k,t", CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in CASES])
def test_not_done_or_hedged_own_action_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k,t", GENERIC_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in GENERIC_CASES])
def test_generic_yes_with_not_done_verb_never_confirms(k, t):
    _assert_not_yes(k, t)


# ---- reviewer fuzzer follow-up: an obligation ("X karna hai", "करना है", "intezaarna hai") or "ruk" is not done ----
def obligation_forms(item):
    rnd = random.Random(f"{SEED}:oblig:{item['id']}")
    main = _main(item["id"])
    base = [f"{main} karna hai", f"{to_spoken(main)} करना है", f"करना है {main}", "intezaar karna hai",
            "intezaarna hai", "इंतज़ार करना है", "ruk", "ruk ruk", "bas ruk", f"{main} karna hain"]
    return list(dict.fromkeys(base + [rnd.choice(["ok ", "theek ", "bilkul ", "हाँ ", "ji "]) + b for b in base]))


OBLIG_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in obligation_forms(c)]


@pytest.mark.parametrize("k,t", OBLIG_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in OBLIG_CASES])
def test_obligation_or_stop_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("t", ["haan pehna hai", "pehna hai"])
def test_worn_participle_with_copula_still_confirms(t):
    """'pehna hai' is the masculine done form at the gloves item, not an obligation."""
    _assert_yes(IDS.index("gloves"), t)


# ---- joined not-done forms (fuzzer: the first space dropped) -----------------------------------------------------
def joined_not_done_forms(item):
    main = _main(item["id"])
    return [f"{main} karrahahoon", f"rahahoon {main}", f"रहाहूँ {main}", f"lagtahai {_done(item['id'])}",
            f"karnewala hoon {main}", f"{main} karnewala", f"haan {main} kartahoon", f"{main}karrahe hain"]


JOINED_CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in joined_not_done_forms(c)]


@pytest.mark.parametrize("k,t", JOINED_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in JOINED_CASES])
def test_joined_not_done_forms_never_confirm(k, t):
    _assert_not_yes(k, t)
