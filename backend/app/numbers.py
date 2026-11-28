"""Turn spoken numbers into digits before a reading is parsed.

Browser and Sarvam ASR both return numbers in many shapes for the same reading:
"56.2", "56 point 2", "fifty six point two", "56 दशमलव 2", "छप्पन दशमलव दो", "chhappan point do",
"५६.२". `normalize_numbers` rewrites all of them to "56.2" so `parse_reading` only has to handle digits.

Plain Python, no dependencies. Every value it produces is still read back to the mechanic and
confirmed before it is compared with a spec, so a wrong guess here is caught by the human.
"""
from __future__ import annotations

import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

DECIMAL_WORDS = {"point", "pt", "dashamlav", "dashamalav", "dashmlav", "dashmalav", "दशमलव", "प्वाइंट", "पॉइंट", "पॉइन्ट"}

# Hindi 0..100, Devanagari, with the common spelling variants Chrome's hi-IN recognizer returns.
_HINDI_DEVANAGARI = [
    "शून्य", "एक", "दो", "तीन", "चार", "पांच", "छह", "सात", "आठ", "नौ",
    "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस",
    "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस",
    "तीस", "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस",
    "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास",
    "पचास", "इक्यावन", "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ",
    "साठ", "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर",
    "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उन्यासी",
    "अस्सी", "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी",
    "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे",
]
_HINDI_DEVANAGARI_VARIANTS = {
    "पाँच": 5, "छः": 6, "छे": 6, "छै": 6, "पन्द्रह": 15, "अट्ठारह": 18, "उन्नतीस": 29, "बाइस": 22, "तेइस": 23,
    "सौ": 100, "हज़ार": 1000, "हजार": 1000, "जीरो": 0, "ज़ीरो": 0,
}

# Hindi 0..100 in Roman script (how Hinglish speakers type it and how some ASR returns it).
_HINDI_ROMAN = {
    "shunya": 0, "shoonya": 0, "zero": 0, "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4,
    "paanch": 5, "panch": 5, "paach": 5, "chhah": 6, "chhe": 6, "chah": 6, "che": 6, "chhey": 6, "saat": 7, "sat": 7,
    "aath": 8, "aat": 8, "nau": 9, "das": 10, "dus": 10, "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12,
    "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "attharah": 18,
    "unnis": 19, "bees": 20, "bis": 20, "ikkis": 21, "bais": 22, "baais": 22, "teis": 23, "tees": 30,
    "chaubis": 24, "chaubees": 24, "pachchis": 25, "pachis": 25, "pachees": 25, "chhabbis": 26, "chabbis": 26,
    "sattais": 27, "satais": 27, "atthais": 28, "athais": 28, "untis": 29, "iktis": 31, "ikattis": 31,
    "battis": 32, "taintis": 33, "tetis": 33, "chauntis": 34, "chautis": 34, "paintis": 35, "pentis": 35,
    "chhattis": 36, "chattis": 36, "saintis": 37, "sentis": 37, "adtis": 38, "artis": 38, "untalis": 39,
    "chalis": 40, "chaalis": 40, "iktalis": 41, "bayalis": 42, "byalis": 42, "taintalis": 43, "tetalis": 43,
    "chavalis": 44, "chawalis": 44, "paintalis": 45, "pentalis": 45, "chhiyalis": 46, "chiyalis": 46,
    "saintalis": 47, "sentalis": 47, "adtalis": 48, "artalis": 48, "unchas": 49, "pachas": 50, "pachaas": 50,
    "ikyavan": 51, "ikyawan": 51, "baavan": 52, "bavan": 52, "bawan": 52, "tirpan": 53, "trepan": 53,
    "chauvan": 54, "chauwan": 54, "pachpan": 55, "chhappan": 56, "chappan": 56, "sattavan": 57, "sattawan": 57,
    "atthavan": 58, "athawan": 58, "atthawan": 58, "unsath": 59, "saath": 60, "sath": 60, "iksath": 61,
    "basath": 62, "baasath": 62, "tirsath": 63, "chaunsath": 64, "chausath": 64, "painsath": 65, "pensath": 65,
    "chhiyasath": 66, "chiyasath": 66, "sadsath": 67, "sarsath": 67, "adsath": 68, "arsath": 68,
    "unhattar": 69, "sattar": 70, "ikhattar": 71, "bahattar": 72, "behattar": 72, "tihattar": 73,
    "chauhattar": 74, "pachhattar": 75, "pachattar": 75, "chhihattar": 76, "chihattar": 76, "satattar": 77,
    "sathattar": 77, "athattar": 78, "athhattar": 78, "unyasi": 79, "unasi": 79, "assi": 80, "ikyasi": 81,
    "bayasi": 82, "tirasi": 83, "chaurasi": 84, "pachasi": 85, "chhiyasi": 86, "chiyasi": 86, "sattasi": 87,
    "atthasi": 88, "athasi": 88, "navasi": 89, "nawasi": 89, "nabbe": 90, "sau": 100, "hazaar": 1000, "hazar": 1000,
}

_ENGLISH = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000, "oh": 0,
}

NUMBER_WORDS: dict[str, int] = {w: i for i, w in enumerate(_HINDI_DEVANAGARI)}
NUMBER_WORDS.update(_HINDI_DEVANAGARI_VARIANTS)
NUMBER_WORDS.update(_HINDI_ROMAN)
NUMBER_WORDS.update(_ENGLISH)

# Words that are also everyday Hinglish ("bata do", "ek baar", "saat mein", "oh"). They only count as
# numbers next to another number, a decimal word or a unit.
AMBIGUOUS = {"do", "ek", "sat", "saat", "sath", "saath", "tin", "che", "chah", "das", "bis", "oh", "nau", "aat",
             "दो", "एक", "सात", "साथ"}
UNIT_HINTS = {"v", "volt", "volts", "ohm", "ohms", "k", "kilo", "kohm", "Ω", "kΩ", "वोल्ट", "ओम", "किलो"}

# Words include Devanagari vowel signs and viramas (combining marks, which `\w` does not match).
_TOKEN = re.compile(r"-?\d+(?:\.\d+)?|[^\s\d.,;:!?।()\"'-]+|\S")


def _is_numeric(tok: str) -> bool:
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?", tok))


def _value(tok: str) -> float:
    return float(tok) if _is_numeric(tok) else NUMBER_WORDS[tok]


def _can_follow(prev: str, nxt: str) -> bool:
    """Can `nxt` continue the whole-number part after `prev`? ("fifty six", "ek sau", "five six")."""
    if _is_numeric(prev) and _is_numeric(nxt):
        return False  # "56 2" is two numbers
    a, b = _value(prev), _value(nxt)
    if b in (100, 1000):
        return a < 100
    if a in (100, 1000):
        return b < 100
    if a in (20, 30, 40, 50, 60, 70, 80, 90) and not _is_numeric(prev) and prev in _ENGLISH:
        return 0 < b < 10
    return False  # "teen chaar" is two numbers ("3 or 4"), never 34: the caller then asks again


def _combine(values: list[int]) -> int:
    """'fifty six' -> 56, 'ek sau bees' -> 120."""
    total, cur = 0, 0
    for v in values:
        if v == 1000:
            total += max(cur, 1) * 1000
            cur = 0
        elif v == 100:
            cur = max(cur, 1) * 100
        else:
            cur += v
    return total + cur


def _run_to_number(parts: list[str]) -> str:
    """parts: tokens of one spoken number, each a digit string, a number word or a decimal word."""
    if any(p in DECIMAL_WORDS for p in parts):
        i = next(i for i, p in enumerate(parts) if p in DECIMAL_WORDS)
        whole, frac = parts[:i], parts[i + 1:]
    else:
        whole, frac = parts, []
    if len(whole) == 1 and _is_numeric(whole[0]):
        whole_str = whole[0]
    else:
        whole_str = str(_combine([int(p) if _is_numeric(p) else NUMBER_WORDS[p] for p in whole])) if whole else "0"
    if not frac:
        return whole_str
    # After "point": single digits are read one by one ("point two five" -> .25); a bigger number word is
    # read whole ("point pachchis" -> .25, "point fifty six" -> .56).
    vals = [int(p) if _is_numeric(p) else NUMBER_WORDS[p] for p in frac]
    if all(_is_numeric(p) for p in frac) or all(v < 10 for v in vals):
        frac_str = "".join(p if _is_numeric(p) else str(NUMBER_WORDS[p]) for p in frac)
    else:
        frac_str = str(_combine(vals))
    return f"{whole_str}.{frac_str}"


def normalize_numbers(text: str) -> str:
    """Rewrite spoken numbers in `text` as digits. Non-number words are kept, lower-cased."""
    t = text.translate(DEVANAGARI_DIGITS).lower()
    t = re.sub(r"(?<=\d),(?=\d\d,\d)|(?<=\d),(?=\d{3}(?!\d))", "", t)  # 1,00,000 / 100,000: digit grouping
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)  # a comma left between digits is a decimal comma: "56,2"
    t = re.sub(r"(?<![\w.])(minus|negative|माइनस)\s+(?=\d)", "-", t)
    t = re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])", " ", t)  # "fifty-six" (but keep "-56")
    toks = _TOKEN.findall(t)

    def kind(i: int) -> str | None:
        tok = toks[i]
        if _is_numeric(tok):
            return "num"
        if tok in DECIMAL_WORDS:
            return "dec"
        if tok in NUMBER_WORDS:
            return "word"
        return None

    def near_number(i: int) -> bool:
        for j in (i - 1, i + 1):
            # A digit next to it doesn't count: "bata do 56 volt" is "tell me: 56 volt", not "2 56".
            if 0 <= j < len(toks) and (kind(j) == "dec" or (kind(j) == "word" and toks[j] not in AMBIGUOUS)
                                       or toks[j] in UNIT_HINTS):
                return True
        return False

    out: list[str] = []
    i = 0
    while i < len(toks):
        k = kind(i)
        leading_dec = k == "dec" and i + 1 < len(toks) and kind(i + 1) in ("num", "word")  # "point five"
        if k is None or (k == "word" and toks[i] in AMBIGUOUS and not near_number(i)) or (k == "dec" and not leading_dec):
            out.append(toks[i])
            i += 1
            continue
        run = [toks[i]]
        seen_dec = leading_dec
        j = i + 1
        while j < len(toks):
            kj = kind(j)
            if kj == "dec" and not seen_dec and j + 1 < len(toks) and kind(j + 1) in ("num", "word"):
                seen_dec = True
            elif seen_dec and kj in ("num", "word"):
                pass  # digits after the decimal word
            elif not seen_dec and kj in ("num", "word") and _can_follow(run[-1], toks[j]):
                pass
            else:
                break
            run.append(toks[j])
            j += 1
        out.append(_run_to_number(run))
        i = j
    return " ".join(out)
