"""Phase T2 review, nit: feminine/plural done forms confirm.

* "ho gayi", "ho gai", "हो गई", "हो गए", "kar di", "कर दी" are done forms (feminine / plural agreement) and confirm
  every item. Devanagari: a consonant keeps its inherent "a" before an independent vowel (गई -> gai, गए -> gae).
"""
import random

import pytest

from app.spoken import to_spoken
from test_phase_t2 import CHECKLIST, IDS, _assert_yes

SEED = 20261130
FEM = ["ho gayi", "ho gai", "हो गई", "हो गए", "kar di", "कर दी", "ho gaye", "hogayi", "हो गयी"]


def fem_cases():
    rnd = random.Random(f"{SEED}:fem")
    out = []
    for k in range(len(CHECKLIST)):
        for f in FEM:
            out += [(k, f), (k, rnd.choice(["haan ", "हाँ ", "haanji "]) + f + rnd.choice(["", ".", "।"]))]
    return list(dict.fromkeys(out))


FEM_CASES = fem_cases()


@pytest.mark.parametrize("k,t", FEM_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in FEM_CASES])
def test_feminine_plural_done_forms_confirm(k, t):
    _assert_yes(k, t)


def test_own_feminine_done_form_confirms():
    _assert_yes(IDS.index("key_off"), "off ho gayi")
    _assert_yes(IDS.index("key_off"), to_spoken("off") + " हो गई")
