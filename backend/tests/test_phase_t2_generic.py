"""Phase T2 review, cause 2: an item-specific verb in YES_WORDS is never a generic yes at an SOP item.

Reviewer finding: YES_WORDS holds "pehne", "nikal diya" and "kiya", and is_generic_yes accepted them at any item,
so "pehne ja raha hoon", "nikal diya jayega", "kiya tha" or bare "kiya" confirmed. At an SOP item an item's verb
goes through the item / cross-item logic only. Bare "kiya" / "kiya tha" names no item's action: not a yes (a re-ask).
"kar diya", "ho gaya", "kar liya" stay generic done forms.
"""
import random

import pytest

from test_phase_t2 import CHECKLIST, IDS, _assert_not_yes, _assert_yes

SEED = 20261130
LEAK = ["pehne ja raha hoon", "nikal diya jayega", "nikal diya ja raha hai", "kiya tha", "पहने होंगे",
        "wait kar liya hoga"]


def _variants(rnd, s, lead=True):
    out = [s, s.upper(), s.title(), s + rnd.choice([".", "।", "!"])]
    if lead:  # a "haan" with a not-done verb is still not a yes (cause 1); bare "kiya tha" gets no lead
        out.append(rnd.choice(["haan ", "ok ", "theek hai "]) + s)
    return out


def leak_cases():
    rnd = random.Random(f"{SEED}:leak")
    out = [(k, v) for k in range(len(CHECKLIST)) for t in LEAK for v in _variants(rnd, t, lead=t != "kiya tha")]
    out += [(k, v) for k in range(3) for v in ["kiya", "Kiya", "kiya.", "किया", "kiya tha bhai"]]
    return list(dict.fromkeys(out))


CASES = leak_cases()
GENERIC = ["kar diya", "ho gaya", "kar liya", "haan kar diya", "हो गया", "karliya"]


@pytest.mark.parametrize("k,t", CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in CASES])
def test_item_verb_in_yes_words_is_not_a_generic_yes(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", GENERIC)
def test_light_verb_done_forms_stay_generic(k, t):
    _assert_yes(k, t)
