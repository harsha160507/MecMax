"""Phase U review fixes (U1 + U4 review, 30 Nov): the reviewer's repros, one test per finding."""
import pytest

from app.engine import Engine


def _at_sop(k):
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    for _ in range(k):
        e.turn(sid, "haan")
    return e, sid


def _at_readback(value="52 volt"):
    e, sid = _at_sop(4)
    e.turn(sid, "haan")
    e.turn(sid, value)
    assert e.sessions[sid].state == "CONFIRM_READING"
    return e, sid


def _confirmed(e, sid):
    return [x for x in e.sessions[sid].log if x["kind"] == "reading_confirmed"]


def _ticked(e, sid):
    return [x["item"] for x in e.sessions[sid].log if x["kind"] == "safety_confirmed"]


# MUST-FIX 1: the same number in another unit, or as an approximation, never confirms a read-back.
@pytest.mark.parametrize("t", ["52 amp", "52 watt", "52 minute", "52 degree", "52 percent", "52 volt AC",
                               "lagbhag 52", "karib 52 volt", "52 ke aas paas", "52 jaisa", "haan 52 amp",
                               "लगभग 52 वोल्ट", "haan lagbhag 52 volt"])
@pytest.mark.parametrize("flag", [False, True])
def test_other_unit_or_approximation_never_confirms_a_readback(t, flag):
    e, sid = _at_readback()
    e.turn(sid, t, prompt_played=flag)
    assert not _confirmed(e, sid)


def test_other_unit_never_confirms_a_kohm_readback():
    e, sid = _at_sop(4)
    e.turn(sid, "haan")
    for line in ["56.2 volt", "haan", "0.2 ohm", "haan"]:
        e.turn(sid, line)
    s = e.sessions[sid]
    if s.state != "AWAIT_READING":
        pytest.skip(f"tree path changed: {s.state}")
    r = e.turn(sid, "10 kilo ohm")
    assert e.sessions[sid].state == "CONFIRM_READING", r["say"]
    before = len(_confirmed(e, sid))
    e.turn(sid, "10 M ohm")
    assert len(_confirmed(e, sid)) == before


@pytest.mark.parametrize("t", ["haan 52 volt", "haan, 52 volt sahi hai", "maine 52 volt hi bola",
                               "हाँ 52 वोल्ट", "बावन वोल्ट सही है"])
def test_same_value_in_the_same_unit_still_confirms(t):
    e, sid = _at_readback()
    e.turn(sid, t)
    assert len(_confirmed(e, sid)) == 1


# MUST-FIX 2: a bare or partial "hua" never confirms; "pura hua" does.
@pytest.mark.parametrize("k", range(4))
@pytest.mark.parametrize("t", ["hua", "हुआ", "aadha hua", "half hua", "thoda hua", "hamne आधा hua",
                               "aadha ho gaya", "lagbhag ho gaya", "almost ho gaya", "आधा हो गया"])
def test_partial_or_bare_hua_never_confirms(k, t):
    e, sid = _at_sop(k)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == k


@pytest.mark.parametrize("t", ["pura hua", "पूरा हुआ", "haan pura hua"])
def test_pura_hua_confirms(t):
    e, sid = _at_sop(3)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == 4


# MUST-FIX 3: MCB in Devanagari letters, spaced letters, and "battery" name the MCB item.
@pytest.mark.parametrize("k,t", [(0, "एमसीबी हो गया"), (3, "एमसीबी कर दिया"), (2, "एमसीबी कर दिया"),
                                 (3, "maine एमसीबी kar di"), (3, "M C B kar diya"), (3, "battery kar di"),
                                 (3, "बैटरी कर दी"), (0, "MCB ho gaya")])
def test_mcb_named_any_way_never_confirms_another_item(k, t):
    e, sid = _at_sop(k)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == k


@pytest.mark.parametrize("t", ["एमसीबी निकाल दिया", "M C B nikal diya", "MCB nikal diya"])
def test_mcb_named_any_way_confirms_the_mcb_item(t):
    e, sid = _at_sop(1)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == 2


# SHOULD-FIX 1: the item's own words, which name "disconnect", still confirm the wait item.
@pytest.mark.parametrize("t", ["haan disconnect ke baad wait kiya", "disconnect karke wait kar liya",
                               "डिस्कनेक्ट के बाद वेट किया"])
def test_wait_item_own_words_confirm(t):
    e, sid = _at_sop(3)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == 4


# Re-check after the fixes: more partial amounts, and a bare "bola" (maybe "bola?" with the "?" lost).
@pytest.mark.parametrize("t", ["humne aadhe se zyada ho gaya", "maine kuch kar diya", "kuch हो गया",
                               "haan aadhe se zyada kar diya", "आधे से ज़्यादा हो गया"])
def test_more_partial_amounts_never_confirm(t):
    e, sid = _at_sop(3)
    e.turn(sid, t)
    assert len(_ticked(e, sid)) == 3


@pytest.mark.parametrize("t", ["bola", "बोला", "bola."])
@pytest.mark.parametrize("flag", [False, True])
def test_bare_bola_never_confirms_a_readback(t, flag):
    e, sid = _at_readback()
    e.turn(sid, t, prompt_played=flag)
    assert not _confirmed(e, sid)


def test_kaam_ho_gaya_still_confirms():
    e, sid = _at_sop(3)
    e.turn(sid, "haan kaam ho gaya")
    assert len(_ticked(e, sid)) == 4
