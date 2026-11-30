"""Phase T2 re-review: the feminine infinitive / obligation "-ni (hai / chahiye)" is not done; "chahiye" is not done.

Reviewer finding: "key off karni hai", "ऑफ़ करनी है", "haan off karni chahiye", "haan MCB nikalni hai",
"haan wait karni hai", "haan karni hai" confirmed: is_not_done checked only -na / -ne. Done forms that also end in
-ni / -li / -yi ("pehni hai" = worn, feminine; "nikali hai"; "ho gayi") must still confirm.
Nits: "ho ga" / "हो गा" / "off ho gaa" are not "ho gaya"; "ruk gaya" / "ruka" is a done wait, only an imperative
("ruko", "ruk jao") is a hedge.
"""
import random

import pytest

from app.spoken import to_spoken
from test_phase_t2 import CHECKLIST, IDS, PRED, _assert_not_yes, _assert_yes, _kind

SEED = 20261130
REVIEW = {
    "key_off": ["key off karni hai", "off karni hai", "ऑफ़ करनी है", "haan off karni chahiye", "haan band karni hai"],
    "mcb_off": ["haan MCB nikalni hai", "haan nikalni", "haan hatani hai"],
    "discharge_wait": ["haan wait karni hai"],
}


def _main(item_id):
    pred, _ = PRED[item_id]
    if _kind(pred) == "participle":
        stem = pred[0][:-1]
        return stem[:-1] + "e" + stem[-1]
    return pred[0]


def ni_forms(item):
    rnd = random.Random(f"{SEED}:ni:{item['id']}")
    main, obj = _main(item["id"]), PRED[item["id"]][1]
    base = [f"{main} karni hai", f"{main} karni chahiye", f"{obj} {main} karni hai", f"{main} karna chahiye",
            f"{to_spoken(main)} करनी है", f"{to_spoken(main)} करनी चाहिए", "haan karni hai", "karni hai",
            "करनी है", "haan chahiye", f"{main} kar lena chahiye", f"{main}karni hai"]
    if _kind(PRED[item["id"]][0]) == "light":
        base += [f"{main}ni hai", f"haan {main}ni", f"{main}ni chahiye"]
    out = list(base) + [rnd.choice(["haan ", "ok ", "हाँ ", "theek hai "]) + b for b in base]
    return list(dict.fromkeys(out))


CASES = [(k, t) for k, c in enumerate(CHECKLIST) for t in ni_forms(c)]
CASES += [(IDS.index(i), t) for i, ts in REVIEW.items() for t in ts]
CASES += [(k, t) for k in range(len(CHECKLIST)) for t in ("ho ga", "हो गा", "haan nahi... ho ga")]
CASES += [(IDS.index("key_off"), t) for t in ("off ho gaa", "off ho ga", "ऑफ़ हो गा")]
CASES += [(k, t) for k in range(len(CHECKLIST)) for t in ("ok ruko", "haan ruk jao", "theek hai ruk ja", "हाँ रुको")]
CASES = list(dict.fromkeys(CASES))


@pytest.mark.parametrize("k,t", CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in CASES])
def test_feminine_infinitive_obligation_or_should_never_confirms(k, t):
    _assert_not_yes(k, t)


DONE = [("gloves", "pehni hai"), ("gloves", "haan pehni hai"), ("gloves", "पहनी है"), ("mcb_off", "haan nikali hai"),
        ("key_off", "ho gayi"), ("key_off", "हो गए"), ("key_off", "ho gaye"), ("discharge_wait", "haan ruk gaya"),
        ("discharge_wait", "haan paanch minute ruk gaya"), ("discharge_wait", "haan ruka tha"),
        ("discharge_wait", "haan paanch minute ruka")]


@pytest.mark.parametrize("item_id,t", DONE, ids=[f"{i}:{t!r}" for i, t in DONE])
def test_done_forms_ending_like_an_infinitive_still_confirm(item_id, t):
    _assert_yes(IDS.index(item_id), t)
