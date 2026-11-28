import math

import pytest

from app.engine import parse_reading
from app.numbers import normalize_numbers


@pytest.mark.parametrize("spoken, unit, expected", [
    ("56.2 volt", "V", 56.2),
    ("56 point 2 volt", "V", 56.2),               # was 56.0 before the normaliser
    ("56 दशमलव 2", "V", 56.2),                    # was 56.0
    ("छप्पन दशमलव दो", "V", 56.2),                # was None
    ("छप्पन दशमलव दो वोल्ट", "V", 56.2),
    ("५६.२ वोल्ट", "V", 56.2),
    ("chhappan point do volt", "V", 56.2),
    ("fifty six point two volts", "V", 56.2),
    ("fifty-six point two", "V", 56.2),
    ("bahattar volt", "V", 72.0),
    ("ek sau bees volt", "V", 120.0),
    ("zero point two ohm", "ohm", 0.2),
    ("point five ohm", "ohm", 0.5),
    ("das point do kilo ohm", "kohm", 10.2),
    ("दस दशमलव दो किलो ओम", "kohm", 10.2),
    ("10.2 k", "kohm", 10.2),
    ("10200 ohm", "kohm", 10.2),
    ("56,2 volt", "V", 56.2),
])
def test_spoken_readings(spoken, unit, expected):
    assert parse_reading(spoken, unit) == pytest.approx(expected)


def test_open_circuit_words():
    assert math.isinf(parse_reading("OL aa raha", "ohm"))
    assert math.isinf(parse_reading("ओपन है", "kohm"))


def test_everyday_words_are_not_numbers():
    # "do", "ek", "saat" are ordinary Hinglish words unless they sit next to a number or a unit.
    assert normalize_numbers("voice note bana do") == "voice note bana do"
    assert normalize_numbers("ek baar aur") == "ek baar aur"
    assert normalize_numbers("saat mein dekho") == "saat mein dekho"
    assert parse_reading("kuch nahi pata", "V") is None
    assert parse_reading("bata do", "V") is None


def test_two_separate_numbers_stay_separate():
    assert normalize_numbers("56 2") == "56 2"
