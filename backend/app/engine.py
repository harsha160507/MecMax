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

REFUSAL = ("Ye verified spec mere manual corpus mein nahi hai. Main andaza nahi lagaunga. "
           "Iske liye OEM manual ya authorised service se confirm karo.")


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
    state: str = "INTAKE"  # INTAKE | SAFETY | AWAIT_READING | CONFIRM_READING | DIAGNOSED
    safety_index: int = 0
    step_id: str | None = None
    pending_value: float | None = None
    diagnosis: str | None = None
    trace: list[dict] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)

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
        t = (text or "").strip().lower()
        s.record("heard", text=text)

        if _has_word(t, RESET_WORDS):
            self.sessions[session_id] = Session(id=session_id)
            return self._reply(self.sessions[session_id], "Theek hai, naya job shuru. Problem batao.", "free")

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
            spec = self.corpus.lookup(t)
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
        if not _has_word(t, self.tree["intake_keywords"]):
            return self._reply(s, "Abhi main sirf EV scooter charging problem ke liye trained hoon. "
                                  "Batao, kya scooter charge nahi ho raha?", "free")
        s.record("tree_selected", tree=self.tree["id"])
        if self.tree.get("high_voltage"):
            s.state, s.safety_index = "SAFETY", 0
            first = self.tree["safety_checklist"][0]["say"]
            return self._reply(s, "Ruko. Ye traction charging circuit hai, high voltage ho sakta hai. "
                                  "Controller ya battery abhi mat kholo. " + first, "yes_no")
        return self._start_step(s, self.tree["steps"][0]["id"])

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
        return self._start_step(s, self.tree["steps"][0]["id"], prefix="Shukriya, safety checklist complete. ")

    def _on_await_reading(self, s: Session, t: str) -> dict:
        step = self.steps[s.step_id]
        spec = self.corpus.specs[step["spec"]]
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
        spec = self.corpus.specs[step["spec"]]
        if not is_yes(t):
            s.pending_value = None
            s.state = "AWAIT_READING"
            return self._reply(s, "Theek hai, reading dobara bolo.", "reading")
        value = s.pending_value
        ok = spec["min"] <= value <= spec["max"]
        s.trace.append({"step": step["id"], "spec": spec["id"], "reading": fmt(value, spec["unit"]),
                        "range": spec["text"], "citation": spec["citation"], "pass": ok})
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
                           citation=citation or self.corpus.specs[step["spec"]]["citation"])

    def _diagnose(self, s: Session, diag: str, prefix: str = "", citation: str | None = None) -> dict:
        s.state, s.diagnosis = "DIAGNOSED", diag
        s.record("diagnosis", diagnosis=diag)
        msg = self.tree["diagnoses"][diag]["mechanic"]
        return self._reply(s, prefix + msg + " Customer ke liye note chahiye toh bolo.", "free",
                           citation=citation, diagnosis=diag)

    def _locked(self, s: Session) -> bool:
        return s.state == "SAFETY"

    def _locked_reply(self, s: Session) -> dict:
        item = self.tree["safety_checklist"][s.safety_index]["say"]
        return self._reply(s, "Diagnostic steps abhi locked hain. Pehle safety. " + item, "yes_no")

    def _awaiting(self, s: Session) -> str:
        return {"SAFETY": "yes_no", "AWAIT_READING": "reading", "CONFIRM_READING": "yes_no"}.get(s.state, "free")

    def _reply(self, s: Session, say: str, awaiting: str, **extra) -> dict:
        if s.state == "AWAIT_READING" and awaiting == "yes_no":
            s.state = "CONFIRM_READING"
        s.record("said", text=say)
        out = {"session_id": s.id, "say": say, "state": s.state, "locked": self._locked(s),
               "awaiting": awaiting, "step_id": s.step_id, "citation": None, "refused": False}
        out.update(extra)
        return out
