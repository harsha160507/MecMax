"""Phase T2 review, nit: a negation joined to a word is a no ("pehennahai", "keynot", "notdiya"). Real words that
merely contain the letters ("note kar liya", "notebook") are not a negation.
"""
import pytest

from test_phase_t2 import CHECKLIST, IDS, PRED, _assert_not_yes, _assert_yes, _kind


def _main(item_id):
    pred, _ = PRED[item_id]
    return pred[0][:-1] if _kind(pred) == "participle" else pred[0]


def joined_neg_cases():
    out = []
    for k, c in enumerate(CHECKLIST):
        pred, obj = PRED[c["id"]]
        main = _main(c["id"])
        out += [(k, f"{main}nahai"), (k, f"{main}nahi hai"), (k, f"{obj}not"), (k, f"{obj}not {' '.join(pred)}"),
                (k, f"not{pred[-1]}"), (k, f"haan {main}nahai")]
    out += [(IDS.index("gloves"), "pehennahai"), (IDS.index("key_off"), "keynot"), (IDS.index("mcb_off"), "notdiya")]
    return list(dict.fromkeys(out))


NEG_CASES = joined_neg_cases()


@pytest.mark.parametrize("k,t", NEG_CASES, ids=[f"{IDS[k]}:{t!r}" for k, t in NEG_CASES])
def test_joined_negation_never_confirms(k, t):
    _assert_not_yes(k, t)


@pytest.mark.parametrize("k", range(len(CHECKLIST)), ids=IDS)
@pytest.mark.parametrize("t", ["haan note kar liya", "notebook mein likh liya, kar diya"])
def test_words_containing_not_are_not_a_negation(k, t):
    _assert_yes(k, t)


# ---- reviewer fuzzer follow-up: "nahi" joined inside a token ("intezaarnahikiya") -----------------------------
INNER_NEG = [(k, f"{_main(c['id'])}nahi{PRED[c['id']][0][-1]}") for k, c in enumerate(CHECKLIST)]
INNER_NEG += [(k, t) for k in range(len(CHECKLIST)) for t in ("ok intezaarnahikiya", "theek waitnahinkiya")]


@pytest.mark.parametrize("k,t", INNER_NEG, ids=[f"{IDS[k]}:{t!r}" for k, t in INNER_NEG])
def test_negation_inside_a_joined_token_never_confirms(k, t):
    _assert_not_yes(k, t)
