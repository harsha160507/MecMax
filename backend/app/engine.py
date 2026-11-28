"""Deterministic diagnostic state machine.

Hard rules (see the project notes, "Safety rules"):
  * Every number spoken to the mechanic comes from the corpus and carries a citation.
  * A spec that is not in the corpus is refused, never guessed.
  * High-voltage trees stay locked until every safety checklist item is confirmed.
  * Every heard reading is first checked against a sanity bound (impossible values are rejected and
    re-measured), then read back and confirmed before it is compared.
The LLM (if any is ever added) may only rephrase `say` text; it must never produce numbers.
"""
from __future__ import annotations

import json
import math
import re
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

YES_WORDS = ["haan", "haa", "ha", "han", "yes", "yeah", "ho gaya", "hogaya", "done", "kar diya",
             "kiya", "sahi", "theek", "thik", "ok", "okay", "confirm", "bilkul", "pehne", "nikal diya"]
NO_WORDS = ["nahi", "nahin", "nhi", "nai", "no", "galat", "not", "abhi nahi", "mat"]
OPEN_WORDS = ["open", "ol", "o l", "infinite", "infinity", "no continuity", "continuity nahi", "beep nahi"]
QUESTION_WORDS = ["kitna", "kitni", "spec", "torque", "tolerance", "value kya", "kya hona", "hona chahiye",
                  "range", "rating", "how much", "what is"]
NOTE_WORDS = ["customer note", "note bana", "voice note", "customer", "grahak", "message bana"]
RESET_WORDS = ["reset", "shuru se", "naya job", "new job", "restart"]
ECHO_REPLY = "Ye meri apni awaaz lagti hai. Kripya khud jawab do. "
MAX_PREVIOUS_JOBS = 5
MAX_HEARD_CHARS = 500  # one spoken turn; longer text is cut before it is parsed or logged
ECHO_GUARDED_STATES = {"SAFETY", "CONFIRM_CLASS", "AWAIT_READING", "CONFIRM_READING"}
REFUSAL = ("Ye verified spec mere manual corpus mein nahi hai. Main andaza nahi lagaunga. "
           "Iske liye OEM manual ya authorised service se confirm karo.")
SPEC_BEFORE_SOP = ("Spec ki value main SOP safety checklist ke baad hi bataunga. "
                   "Pehle problem batao: kya scooter charge nahi ho raha?")
CLASS_QUESTION ="Scooter kitne volt ka hai: 48 volt ya 60 volt?"
CLASS_REFUSAL = ("Is vehicle class ka verified data mere corpus mein nahi hai. Main andaza nahi lagaunga. "
                 "Abhi sirf 48 volt aur 60 volt scooter supported hain.")
UNSUPPORTED_CLASS_WORDS = ["e-rickshaw", "erickshaw", "e rickshaw", "rickshaw", "auto", "toto"]
# "Don't know" is only a class answer when Mecmax asked for the class ("pata nahi kyun charge nahi ho raha" is not).
DONT_KNOW_WORDS = ["pata nahi", "nahi pata", "maloom nahi", "pata nhi"]
# Words that make "<n> volt" at intake describe the vehicle rather than a meter reading.
CLASS_CONTEXT_WORDS = ["scooter", "battery", "gaadi", "gadi", "vehicle", "wala", "wali", "model", "system", "pack",
                       "bike", "स्कूटर", "गाड़ी", "बैटरी"]
# "mera scooter 60 volt hai": a vehicle noun just before "<n> volt ka/ki/ke/hai" also makes it the class.
VEHICLE_NOUNS = {"scooter", "gaadi", "gadi", "bike", "vehicle", "स्कूटर", "गाड़ी"}
NEGATION_WORDS = {"nahi", "nahin", "nhi", "nai", "not", "no", "नहीं"}


def _tokens(text: str) -> list[str]:
    return [w.strip(".") for w in re.findall(r"[\w.]+", (text or "").lower()) if w.strip(".")]


def is_echo(heard: str, last_said: str | None) -> bool:
    """True when the mic most likely picked up Mecmax's own TTS instead of the mechanic.

    Short text (1-2 tokens) is an echo when all of it is a contiguous run of the last prompt: prompt tails
    hold yes words ("Sahi hai?", "nikal diya hai?", "wait kiya hai?"), and a late earpiece picks up the tail.
    Longer text: a contiguous run of at least 70% of it (and at least 3 tokens) appears in the last prompt.
    Not an echo if the heard text adds a yes/no word or a number the prompt did not contain
    ("haan gloves pehne hain" answers "gloves pehne hain?"; "72 volt scooter..." adds new information).
    """
    if not last_said:
        return False
    heard_toks, said_toks = _tokens(heard), _tokens(last_said)
    if not heard_toks:
        return False
    if len(heard_toks) < 3:
        return _contains_run(said_toks, heard_toks)
    best = 0
    for i in range(len(heard_toks)):
        for j in range(len(said_toks)):
            k = 0
            while i + k < len(heard_toks) and j + k < len(said_toks) and heard_toks[i + k] == said_toks[j + k]:
                k += 1
            best = max(best, k)
    if best < max(3, 0.7 * len(heard_toks)):
        return False
    said_set = set(said_toks)
    extra = [w for w in heard_toks if w not in said_set]
    if any(re.search(r"\d", w) for w in extra):
        return False
    return not (_has_word(" ".join(extra), YES_WORDS) or _has_word(" ".join(extra), NO_WORDS))


def clean_heard(text: str | None) -> str:
    """Make heard text safe to store in the job log: valid UTF-8 (a lone surrogate becomes '?', so the log
    always encodes) and at most MAX_HEARD_CHARS long."""
    return (text or "").encode("utf-8", "replace").decode("utf-8")[:MAX_HEARD_CHARS]


def _contains_run(haystack: list[str], needle: list[str]) -> bool:
    return any(haystack[i:i + len(needle)] == needle for i in range(len(haystack) - len(needle) + 1))


def is_reset_command(text: str) -> bool:
    """A new job only on a short command ("naya job", "reset karo"), never on a reading that mentions a reset
    word ("charger restart karke 56.2 volt aaya")."""
    t = (text or "").strip().lower()
    return _has_word(t, RESET_WORDS) and not has_literal_digits(t) and len(_tokens(t)) <= 4


def _has_word(text: str, words: list[str]) -> bool:
    for w in words:
        if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
            return True
    return False


def is_no(text: str) -> bool:
    return _has_word(text, NO_WORDS)


def is_yes(text: str) -> bool:
    return not is_no(text) and _has_word(text, YES_WORDS)


def _load_number_words() -> tuple[dict[str, int], set[str], set[str], set[str]]:
    raw = json.loads((DATA_DIR / "hindi_numbers.json").read_text(encoding="utf-8"))
    nfc = lambda w: unicodedata.normalize("NFC", w.lower())  # noqa: E731
    words = {nfc(w): int(v) for v, ws in raw["words"].items() for w in ws}
    return (words, {nfc(w) for w in raw["decimal_words"]}, {nfc(w) for w in raw["hundred_words"]},
            {nfc(w) for w in raw["thousand_words"]})


NUMBER_WORDS, DECIMAL_WORDS, HUNDRED_WORDS, THOUSAND_WORDS = _load_number_words()
# Devanagari unit words Chrome's hi-IN recogniser may emit -> the Latin forms parse_reading knows.
UNIT_WORDS = {"वोल्ट": "volt", "ओम": "ohm", "किलो": "kilo", "किलोओम": "kohm"}
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_LITERAL_NUM = re.compile(r"^\d+(?:[.,]\d+)?$")
_STRIP = ",;:!?।\"'()"
# "56..2", "56 . 2", "56. 2", "56।2", "56.2.3": ambiguous, so ask again instead of guessing 56 or 56.2.
_MALFORMED_DECIMAL = re.compile(r"\d\s*[.।]{2,}\s*\d|\d\s+[.।]\s*\d|\d[.।]\s+\d|\d।\d|\d\.\d+\.\d")


def has_literal_digits(text: str) -> bool:
    return bool(re.search(r"[0-9०-९]", text or ""))


def normalize_number_speech(text: str) -> str:
    """Rewrite spoken numbers as digits: '56 point 2' / 'chhappan dashamlav do' / '५६.२' -> '56.2'.

    Number words ('do', 'ek', ...) are also ordinary words, so when the text already contains literal
    digits, a number word is converted only next to a decimal word or in the digits after it.
    Whatever comes out is still range-checked and read back before it is compared with a spec.
    """
    t = unicodedata.normalize("NFC", (text or "").lower()).translate(_DEV_DIGITS)
    toks = [UNIT_WORDS.get(w, w) for w in (x.strip(_STRIP).rstrip(".") for x in t.split()) if w]
    n = len(toks)
    literal = any(re.search(r"\d", w) for w in toks)

    def is_dec(i: int) -> bool:
        return 0 <= i < n and toks[i] in DECIMAL_WORDS

    def word(i: int) -> int | None:
        return NUMBER_WORDS.get(toks[i]) if 0 <= i < n else None

    def is_scale(i: int) -> bool:
        return 0 <= i < n and (toks[i] in HUNDRED_WORDS or toks[i] in THOUSAND_WORDS)

    def atom(i: int) -> tuple[int, int] | None:
        """A whole number token: plain digits or one number word."""
        if 0 <= i < n and re.fullmatch(r"\d+", toks[i]):
            return int(toks[i]), i + 1
        v = word(i)
        return (v, i + 1) if v is not None else None

    def integer_at(i: int) -> tuple[str, int] | None:
        if _LITERAL_NUM.match(toks[i]) and not is_scale(i + 1):
            return toks[i], i + 1
        if literal and not re.fullmatch(r"\d+", toks[i]) and not (is_dec(i + 1) or is_dec(i - 1) or is_scale(i + 1)):
            return None
        first = atom(i)
        if first is None:
            return None
        v, j = first
        total = 0
        if 1 <= v <= 99 and j < n and toks[j] in THOUSAND_WORDS:  # "das hazaar" -> 10000
            total, j = v * 1000, j + 1
            nxt = atom(j)
            if nxt is None:
                return str(total), j
            v, j = nxt
        if 1 <= v <= 9 and j < n and toks[j] in HUNDRED_WORDS:  # "do sau" -> 200
            total, j = total + v * 100, j + 1
            nxt = atom(j)
            if nxt is None or not 0 < nxt[0] < 100:  # "ek sau das" -> 110
                return str(total), j
            v, j = nxt
        return str(total + v), j

    def fraction_at(i: int) -> tuple[str, int] | None:
        """Digits after a decimal word: 'do paanch' -> '25', '2' -> '2', 'pachees' -> '25'."""
        if i >= n:
            return None
        if re.fullmatch(r"\d+", toks[i]):
            acc, j = toks[i], i + 1
        elif (v := word(i)) is not None:
            acc, j = str(v), i + 1
            if v > 9:
                return acc, j
        else:
            return None
        while j < n:
            if re.fullmatch(r"\d", toks[j]):
                acc += toks[j]
            elif (v := word(j)) is not None and v <= 9:
                acc += str(v)
            else:
                break
            j += 1
        return acc, j

    out: list[str] = []
    i = 0
    while i < n:
        if is_dec(i):  # "point do" with no whole part -> 0.2; a stray "point" is dropped
            frac = fraction_at(i + 1)
            if frac:
                out.append("0." + frac[0])
                i = frac[1]
            else:
                i += 1
            continue
        whole = integer_at(i)
        if whole is None:
            out.append(toks[i])
            i += 1
            continue
        num, j = whole
        if is_dec(j) and "." not in num and "," not in num:
            frac = fraction_at(j + 1)
            if frac:
                num, j = num + "." + frac[0], frac[1]
            else:
                j += 1  # dangling decimal word: keep the whole part
        out.append(num)
        i = j
    return " ".join(out)


def parse_reading(text: str, unit: str) -> float | None:
    """Extract a measurement from transcribed speech, in the spec's unit."""
    t = (text or "").lower()
    # Open circuit only when no literal number was said: "open karke 10.2 k aaya" is 10.2, not OL.
    # Spelled-out words don't override it, so "open hai, do baar dekha" stays open circuit.
    if _has_word(t, OPEN_WORDS) and not has_literal_digits(t):
        return math.inf
    if _MALFORMED_DECIMAL.search(t.translate(_DEV_DIGITS)):
        return None
    t = normalize_number_speech(t)
    # Grouping commas ("1,000", "10,200", "1,00,000") are dropped; a comma is a decimal mark only
    # when it is not followed by exactly three digits ("56,2" -> 56.2).
    t = re.sub(r"\d{1,3}(?:,\d{2})*,\d{3}(?![\d,])", lambda g: g.group(0).replace(",", ""), t)
    m = re.search(r"(?:(-|−|minus|ऋण)\s*)?(\d+(?:[.,]\d+)?)\s*(k|kilo|kohm|kiloohm|kilo-ohm|kΩ)?\s*(ohm|Ω|volt|v)?", t)
    if not m:
        return None
    value = float(m.group(2).replace(",", "."))
    if m.group(1):  # keep the sign: a negative reading falls below plausible_min and is rejected
        value = -value
    has_k = bool(m.group(3))
    said_unit = m.group(4) or ""
    if unit == "kohm" and not has_k and said_unit.startswith(("ohm", "Ω")):
        value = value / 1000.0  # an explicit plain ohm is always ohm: "10200 ohm" -> 10.2, "99 ohm" -> 0.099
    if unit == "ohm" and has_k:
        value = value * 1000.0
    return value


def fmt(value: float, unit: str) -> str:
    if math.isinf(value):
        return "open circuit"
    words = {"V": "volt", "ohm": "ohm", "kohm": "kilo-ohm"}
    return f"{value:g} {words.get(unit, unit)}"


class Corpus:
    def __init__(self, path: Path):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.document = raw["document"]
        self.specs = {s["id"]: s for s in raw["specs"]}
        self.vehicle_classes = {c["id"]: c for c in raw.get("vehicle_classes", [])}

    def for_class(self, group: str, vehicle_class: str) -> dict | None:
        """The spec of `group` for this vehicle class; never another class's numbers."""
        for spec in self.specs.values():
            if spec.get("group") == group and spec.get("vehicle_class") == vehicle_class:
                return spec
        return None

    def detect_class(self, text: str, bare_number: bool = False) -> str | None:
        """Return a supported class id ("48V"), "UNSUPPORTED", or None if no class was named.

        At intake (bare_number=False) another '<n> volt' only counts as a class when a vehicle word
        follows it ("72 volt scooter"), so a reading said early ("charger 56 volt de raha") is not a class.
        In ASK_CLASS (bare_number=True) a bare number is the answer ("48", "72").
        """
        toks = normalize_number_speech((text or "").lower()).split()
        cands = self._class_candidates(toks, bare_number)
        # "48 volt nahi, 60 volt hai": a supported candidate directly followed by a negation is dropped.
        # Hindi also negates the verb after the noun ("e-rickshaw nahi chal raha"), so the unsupported marker
        # is dropped only for a correction, where a supported class comes right after the negation
        # ("e-rickshaw nahi, 48 volt scooter"). Otherwise refusing is the safe side.
        supported_starts = {start for c, start, _ in cands if c != "UNSUPPORTED"}

        def negated(c: str, end: int) -> bool:
            if not (end < len(toks) and toks[end] in NEGATION_WORDS):
                return False
            return c != "UNSUPPORTED" or end + 1 in supported_starts

        live = {c for c, _, end in cands if not negated(c, end)}
        if "UNSUPPORTED" in live:  # an unsupported vehicle anywhere wins: refusing is the safe side
            return "UNSUPPORTED"
        if len(live) == 1:
            return live.pop()
        return None  # nothing named, or ambiguous ("48 ya 60"): ask again rather than guess

    def _class_candidates(self, toks: list[str], bare_number: bool) -> list[tuple[str, int, int]]:
        """Every class named in the tokens, as (class id or "UNSUPPORTED", start index, index just after it)."""
        out: list[tuple[str, int, int]] = []
        used: set[int] = set()

        def phrase_at(i: int, phrase: str) -> int | None:
            p = phrase.split()
            return i + len(p) if toks[i:i + len(p)] == p else None

        def about_vehicle(start: int, end: int) -> bool:
            """At intake '<n> volt' is a class only when it describes the vehicle ('48 volt scooter',
            'scooter 60 volt hai'), not a meter reading ('charger 60 volt de raha')."""
            if bare_number or any(w in CLASS_CONTEXT_WORDS for w in toks[end:end + 3]):
                return True
            return (end < len(toks) and toks[end] in ("ka", "ki", "ke", "hai")
                    and any(w in VEHICLE_NOUNS for w in toks[max(0, start - 3):start]))

        for i in range(len(toks)):
            for w in UNSUPPORTED_CLASS_WORDS + (DONT_KNOW_WORDS if bare_number else []):
                if (end := phrase_at(i, w)) is not None:
                    out.append(("UNSUPPORTED", i, end))
                    used.update(range(i, end))
            for c in self.vehicle_classes.values():
                for w in c["match"]:
                    if i not in used and (end := phrase_at(i, w)) is not None:
                        used.update(range(i, end))
                        if about_vehicle(i, end):
                            out.append((c["id"], i, end))
        by_volts = {str(c["volts"]): c["id"] for c in self.vehicle_classes.values()}
        for i, tok in enumerate(toks):
            if i in used:
                continue
            num = re.fullmatch(r"-?\d+(?:\.\d+)?", tok)
            num_v = re.fullmatch(r"(-?\d+(?:\.\d+)?)v", tok)
            if not (num or num_v):
                continue
            value = num_v.group(1) if num_v else tok
            volt_word = not num_v and i + 1 < len(toks) and toks[i + 1] in ("v", "volt", "volts")
            end = i + 2 if volt_word else i + 1
            if bare_number or ((num_v or volt_word) and about_vehicle(i, end)):
                out.append((by_volts.get(value, "UNSUPPORTED"), i, end))
        return out

    def lookup(self, text: str) -> dict | None:
        """Return the single spec whose keywords match the query, else None (-> refusal)."""
        t = text.lower()
        best, best_score = None, 0
        for spec in self.specs.values():
            score = sum(len(k) for k in spec["keywords"] if _has_word(t, [k]))
            if score > best_score:
                best, best_score = spec, score
        return best


@dataclass
class Session:
    id: str
    state: str = "INTAKE"  # INTAKE | SAFETY | ASK_CLASS | CONFIRM_CLASS | AWAIT_READING | CONFIRM_READING | DIAGNOSED
    safety_index: int = 0
    vehicle_class: str | None = None  # "48V" / "60V" once known
    class_confirmed: bool = False  # read back and confirmed with "haan" before any class-specific step
    class_hint: str | None = None  # "UNSUPPORTED" if intake named a class we have no data for
    class_hint_text: str | None = None
    step_id: str | None = None
    pending_value: float | None = None
    diagnosis: str | None = None
    trace: list[dict] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)
    previous_jobs: list[dict] = field(default_factory=list)  # jobs ended by a voice reset (newest last, max 5)

    def record(self, kind: str, **data):
        self.log.append({"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind, **data})


class Engine:
    def __init__(self, tree_path: Path | None = None, corpus_path: Path | None = None):
        self.tree = json.loads((tree_path or DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
        self.corpus = Corpus(corpus_path or DATA_DIR / "corpus_demo_ds1.json")
        self.steps = {s["id"]: s for s in self.tree["steps"]}
        self.sessions: dict[str, Session] = {}

    # ---- public API -------------------------------------------------------
    def new_session(self) -> Session:
        s = Session(id=uuid.uuid4().hex[:12])
        self.sessions[s.id] = s
        s.record("session_start")
        return s

    def turn(self, session_id: str, text: str) -> dict:
        s = self.sessions[session_id]
        text = clean_heard(text)
        t = text.strip().lower()
        last_said = next((e["text"] for e in reversed(s.log) if e["kind"] == "said"), None)
        s.record("heard", text=text)

        # Echo defence: with auto re-listen the mic can hear Mecmax's own prompt. Never let it count as a
        # confirmation or a reading. (INTAKE and ASK_CLASS are left out: genuine answers there repeat the prompt's
        # words, and an echo there cannot confirm anything; the SOP checklist and read-backs still follow.)
        if s.state in ECHO_GUARDED_STATES and is_echo(t, last_said):
            s.record("echo_ignored", heard=text)
            say = ECHO_REPLY + (last_said if not last_said.startswith(ECHO_REPLY) else last_said[len(ECHO_REPLY):])
            return self._reply(s, say, self._awaiting(s))

        if is_reset_command(t):
            # The audit trail survives a reset: the log keeps running, and the old job's result is kept.
            ended = {"vehicle_class": s.vehicle_class, "diagnosis": s.diagnosis, "trace": s.trace,
                     "ended_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            fresh = Session(id=session_id, log=s.log, previous_jobs=(s.previous_jobs + [ended])[-MAX_PREVIOUS_JOBS:])
            fresh.record("job_reset", previous_diagnosis=s.diagnosis, previous_vehicle_class=s.vehicle_class)
            self.sessions[session_id] = fresh
            return self._reply(fresh, "Theek hai, naya job shuru. Problem batao.", "free")

        if s.state == "DIAGNOSED" and _has_word(t, NOTE_WORDS):
            return self._reply(s, "Customer ke liye note taiyaar hai.", "free",
                               customer_note=self.customer_note(s))

        # Spec questions are answered only from the corpus, and never while HV is locked.
        # A message is a reading (not a question) only if it has literal digits or an open-circuit word;
        # spelled-out number words don't count, so "fuse kitna hai, bata do" stays a question.
        looks_like_reading = has_literal_digits(t) or _has_word(t, OPEN_WORDS)
        if s.state not in ("CONFIRM_READING",) and _has_word(t, QUESTION_WORDS) and not looks_like_reading:
            if self._locked(s):
                return self._locked_reply(s)
            asked_class = self.corpus.detect_class(t)  # "bahattar volt scooter ka charger kitna" names 72 V
            if asked_class == "UNSUPPORTED":
                s.record("class_refused", heard=text, at="question")
                return self._reply(s, CLASS_REFUSAL, self._awaiting(s), refused=True)
            spec = self.corpus.lookup(t)
            if spec is None:
                s.record("refusal", query=text)
                return self._reply(s, REFUSAL, self._awaiting(s), refused=True)
            # Every DS-1 number is for a supported scooter, so none is spoken before the class is confirmed,
            # including the class-independent fuse/thermistor/aux values (never for an e-rickshaw).
            if s.state == "CONFIRM_CLASS":
                return self._reply(s, "Pehle vehicle class confirm karo. " + self._class_readback(s), "yes_no")
            if not s.class_confirmed:
                if spec.get("vehicle_class"):
                    return self._reply(s, "Ye value vehicle class par depend karti hai. " + CLASS_QUESTION,
                                       self._awaiting(s))
                if not self._sop_complete(s):  # no spec number before this job's SOP checklist is complete
                    s.record("spec_withheld", query=text, reason="sop_checklist_not_done")
                    return self._reply(s, SPEC_BEFORE_SOP, self._awaiting(s))
                s.record("spec_withheld", query=text, reason="vehicle_class_not_confirmed")
                return self._reply(s, "Spec ki value vehicle class confirm hone ke baad hi bataunga. "
                                      + CLASS_QUESTION, self._awaiting(s))
            if spec.get("vehicle_class"):  # class-specific number: only ever the session's own, confirmed class
                if asked_class and asked_class != s.vehicle_class:  # never the session's number for another class
                    s.record("refusal", query=text, reason="other_vehicle_class")
                    return self._reply(s, f"Is job mein {self._class_say(s)} hai. Dusri class ka spec main is job "
                                          f"mein nahi bataunga.", self._awaiting(s), refused=True)
                spec = self.corpus.for_class(spec["group"], s.vehicle_class)
                if spec is None:
                    s.record("refusal", query=text)
                    return self._reply(s, REFUSAL, self._awaiting(s), refused=True)
            return self._reply(s, spec["text"], self._awaiting(s), citation=spec["citation"])

        handler = getattr(self, f"_on_{s.state.lower()}")
        return handler(s, t)

    def customer_note(self, s: Session) -> dict:
        d = self.tree["diagnoses"][s.diagnosis]
        return {"text": d["customer"], "lang": "hi-IN", "trace": s.trace}

    # ---- state handlers ---------------------------------------------------
    def _on_intake(self, s: Session, t: str) -> dict:
        cls = self.corpus.detect_class(t)
        if cls == "UNSUPPORTED":  # refused after the safety checklist, never before it
            s.class_hint, s.class_hint_text = cls, t
            s.vehicle_class = None  # the latest statement wins: no earlier class carries into this job
        elif cls:
            self._set_class(s, cls, source="intake")
        if not _has_word(t, self.tree["intake_keywords"]):
            if s.vehicle_class:
                return self._reply(s, f"Theek hai, {self._class_say(s)}. Batao, kya scooter charge nahi ho raha?",
                                   "free")
            return self._reply(s, "Abhi main sirf EV scooter charging problem ke liye trained hoon. "
                                  "Batao, kya scooter charge nahi ho raha?", "free")
        s.record("tree_selected", tree=self.tree["id"])
        if self.tree.get("high_voltage"):
            s.state, s.safety_index = "SAFETY", 0
            first = self.tree["safety_checklist"][0]["say"]
            return self._reply(s, "Ruko. Ye traction charging circuit hai, high voltage ho sakta hai. "
                                  "Controller ya battery abhi mat kholo. " + first, "yes_no")
        return self._after_safety(s)

    def _on_safety(self, s: Session, t: str) -> dict:
        checklist = self.tree["safety_checklist"]
        item = checklist[s.safety_index]
        if not is_yes(t):
            s.record("safety_not_confirmed", item=item["id"])
            return self._reply(s, "Jab tak ye confirm nahi hota, main aage ke steps nahi bataunga. " + item["say"],
                               "yes_no")
        s.record("safety_confirmed", item=item["id"], note="spoken self-declaration, not verification")
        s.safety_index += 1
        if s.safety_index < len(checklist):
            return self._reply(s, checklist[s.safety_index]["say"], "yes_no")
        s.record("safety_checklist_complete")
        return self._after_safety(s, prefix="Shukriya, SOP checklist complete. ")

    def _after_safety(self, s: Session, prefix: str = "") -> dict:
        """Safety is done; diagnosis needs a supported, read-back vehicle class first."""
        if s.vehicle_class:
            s.state = "CONFIRM_CLASS"
            return self._reply(s, prefix + self._class_readback(s), "yes_no")
        s.state = "ASK_CLASS"
        if s.class_hint == "UNSUPPORTED":
            s.record("class_refused", heard=s.class_hint_text, at="intake")
            s.class_hint = s.class_hint_text = None
            return self._reply(s, prefix + CLASS_REFUSAL, "class", refused=True)
        return self._reply(s, prefix + CLASS_QUESTION, "class")

    def _on_ask_class(self, s: Session, t: str) -> dict:
        cls = self.corpus.detect_class(t, bare_number=True)
        if cls == "UNSUPPORTED":
            s.record("class_refused", heard=t, at="ask_class")
            return self._reply(s, CLASS_REFUSAL, "class", refused=True)
        if cls is None:
            return self._reply(s, "Samajh nahi aaya. " + CLASS_QUESTION, "class")
        self._set_class(s, cls, source="ask_class")
        s.state = "CONFIRM_CLASS"
        return self._reply(s, self._class_readback(s), "yes_no")

    def _on_confirm_class(self, s: Session, t: str) -> dict:
        """Read-back of the class, like readings: only 'haan' starts the class-specific steps."""
        if is_yes(t):
            s.class_confirmed = True
            s.record("vehicle_class_confirmed", vehicle_class=s.vehicle_class)
            return self._start_step(s, self.tree["steps"][0]["id"], prefix=f"Theek hai, {self._class_say(s)}. ")
        s.record("vehicle_class_rejected", vehicle_class=s.vehicle_class, heard=t)
        s.vehicle_class, s.state = None, "ASK_CLASS"
        cls = self.corpus.detect_class(t, bare_number=True)  # "nahi, 60 volt hai" names the right class
        if cls == "UNSUPPORTED":
            s.record("class_refused", heard=t, at="confirm_class")
            return self._reply(s, CLASS_REFUSAL, "class", refused=True)
        if cls:
            self._set_class(s, cls, source="confirm_class")
            s.state = "CONFIRM_CLASS"
            return self._reply(s, self._class_readback(s), "yes_no")
        return self._reply(s, "Theek hai. " + CLASS_QUESTION, "class")

    def _on_await_reading(self, s: Session, t: str) -> dict:
        step = self.steps[s.step_id]
        spec = self._step_spec(s, step)
        value = parse_reading(t, spec["unit"])
        if value is None:
            return self._reply(s, "Reading samajh nahi aayi. Sirf number aur unit bolo. " + step["say"], "reading")
        lo, hi, unit = spec["plausible_min"], spec["plausible_max"], spec["unit"]
        if not math.isinf(value) and not (lo <= value <= hi):  # open circuit (OL) is always a valid result
            s.record("reading_rejected", step=step["id"], heard=t, reading=fmt(value, unit),
                     bound=f"{fmt(lo, unit)} to {fmt(hi, unit)}", note=spec["plausible_note"])
            return self._reply(s, "Ye reading possible nahi lagti, dobara measure karo. " + step["say"], "reading")
        s.pending_value = value
        return self._reply(s, f"Aapne {fmt(value, spec['unit'])} bola. Sahi hai?", "yes_no")

    def _on_confirm_reading(self, s: Session, t: str) -> dict:
        step = self.steps[s.step_id]
        spec = self._step_spec(s, step)
        if not is_yes(t):
            s.pending_value = None
            s.state = "AWAIT_READING"
            return self._reply(s, "Theek hai, reading dobara bolo.", "reading")
        value = s.pending_value
        ok = spec["min"] <= value <= spec["max"]
        entry = {"step": step["id"], "spec": spec["id"], "reading": fmt(value, spec["unit"]),
                 "range": spec["text"], "citation": spec["citation"], "pass": ok}
        if spec.get("vehicle_class"):
            entry["vehicle_class"] = spec["vehicle_class"]
        s.trace.append(entry)
        s.record("reading_confirmed", step=step["id"], reading=fmt(value, spec["unit"]), passed=ok)
        verdict = (f"{fmt(value, spec['unit'])} spec ke andar hai." if ok
                   else f"{fmt(value, spec['unit'])} spec se bahar hai.")
        nxt = step["on_pass"] if ok else step["on_fail"]
        if isinstance(nxt, dict):
            return self._diagnose(s, nxt["diagnosis"], prefix=verdict + " ", citation=spec["citation"])
        return self._start_step(s, nxt, prefix=verdict + " ", citation=spec["citation"])

    def _on_diagnosed(self, s: Session, t: str) -> dict:
        return self._reply(s, "Diagnosis ho gaya. Customer ke liye 'customer note bana do' bolo, ya 'naya job' bolo.",
                           "free")

    # ---- helpers ----------------------------------------------------------
    def _start_step(self, s: Session, step_id: str, prefix: str = "", citation: str | None = None) -> dict:
        s.state, s.step_id, s.pending_value = "AWAIT_READING", step_id, None
        step = self.steps[step_id]
        return self._reply(s, prefix + step["say"], "reading",
                           citation=citation or self._step_spec(s, step)["citation"])

    def _step_spec(self, s: Session, step: dict) -> dict:
        """A step's spec; a per-class map resolves to the session's class (set before any step starts)."""
        ref = step["spec"]
        if isinstance(ref, dict):
            return self.corpus.specs[ref[s.vehicle_class]]
        return self.corpus.specs[ref]

    def _set_class(self, s: Session, cls: str, source: str) -> None:
        s.vehicle_class, s.class_confirmed = cls, False
        s.class_hint = s.class_hint_text = None
        s.record("vehicle_class_set", vehicle_class=cls, source=source)

    def _class_say(self, s: Session) -> str:
        return self.corpus.vehicle_classes[s.vehicle_class]["say"]

    def _class_readback(self, s: Session) -> str:
        return f"Aapne {self._class_say(s)} bola. Sahi hai?"

    def _diagnose(self, s: Session, diag: str, prefix: str = "", citation: str | None = None) -> dict:
        s.state, s.diagnosis = "DIAGNOSED", diag
        s.record("diagnosis", diagnosis=diag)
        msg = self.tree["diagnoses"][diag]["mechanic"]
        return self._reply(s, prefix + msg + " Customer ke liye note chahiye toh bolo.", "free",
                           citation=citation, diagnosis=diag)

    def _locked(self, s: Session) -> bool:
        return s.state == "SAFETY"

    def _sop_complete(self, s: Session) -> bool:
        """The SOP checklist is done for this job: every state after SAFETY (a reset starts at INTAKE again)."""
        return s.state not in ("INTAKE", "SAFETY")

    def _locked_reply(self, s: Session) -> dict:
        item = self.tree["safety_checklist"][s.safety_index]["say"]
        return self._reply(s, "Diagnostic steps abhi locked hain. Pehle safety. " + item, "yes_no")

    def _awaiting(self, s: Session) -> str:
        return {"SAFETY": "yes_no", "ASK_CLASS": "class", "CONFIRM_CLASS": "yes_no", "AWAIT_READING": "reading",
                "CONFIRM_READING": "yes_no"}.get(s.state, "free")

    def _reply(self, s: Session, say: str, awaiting: str, **extra) -> dict:
        if s.state == "AWAIT_READING" and awaiting == "yes_no":
            s.state = "CONFIRM_READING"
        s.record("said", text=say)
        out = {"session_id": s.id, "say": say, "state": s.state, "locked": self._locked(s),
               "awaiting": awaiting, "step_id": s.step_id, "citation": None, "refused": False}
        out.update(extra)
        return out
