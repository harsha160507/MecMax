"""Deterministic diagnostic state machine.

Hard rules (see the project notes, "Safety rules"):
  * Every number spoken to the mechanic comes from the corpus and carries a citation.
  * A spec that is not in the corpus is refused, never guessed.
  * High-voltage trees stay locked until every safety checklist item is confirmed.
  * Every heard reading is first checked against a plausible range (impossible values are rejected and
    re-measured), then read back and confirmed before it is compared.
The LLM (if any is ever added) may only rephrase `say` text; it must never produce numbers.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from .numbers import normalize_numbers

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MAX_SESSIONS = 200  # in-memory store, single worker; the oldest idle session is dropped past this

YES_WORDS = ["haan", "haa", "ha", "han", "yes", "yeah", "ho gaya", "hogaya", "done", "kar diya",
             "kiya", "sahi", "theek", "thik", "ok", "okay", "confirm", "bilkul", "pehne", "nikal diya",
             "हाँ", "हां", "सही", "ठीक", "बिल्कुल", "हो गया", "कर दिया", "ओके"]
NO_WORDS = ["nahi", "nahin", "nhi", "nai", "no", "galat", "not", "abhi nahi", "mat",
            "नहीं", "नही", "ना", "गलत", "मत"]
# Not a yes even if a yes word is in it: still doing it, asking to wait, or asking a question back.
# ("wait kiya" / "ruk gaya" are answers to the discharge-wait item, so bare "wait"/"ruk" are not here.)
HOLD_WORDS = ["ruko", "rukiye", "ruk jao", "wait karo", "ek minute", "kar raha", "kar rahi", "kar rahe", "karunga",
              "abhi karta", "रुको", "रुकिए", "रुक जाओ", "कर रहा", "कर रही", "करूंगा", "करता हूं"]
# A finished action. "haan kar diya, ab kya karna hai" is a yes with a follow-up question.
DONE_WORDS = ["ho gaya", "hogaya", "kar diya", "kar liya", "nikal diya", "pehen liya", "pehne hain", "pehna hai",
              "wait kiya", "wait kar liya", "ruk gaya", "हो गया", "कर दिया", "कर लिया", "निकाल दिया", "पहन लिए"]
ASK_WORDS = ["kaun", "kaunsa", "kaun sa", "kaise", "kahan", "kahaan", "kyun", "kyon", "kab", "kya", "how", "where",
             "which", "why", "what", "कौन", "कैसे", "कहाँ", "कहां", "क्यों", "कब", "क्या"]
OPEN_WORDS = ["open", "ol", "o l", "infinite", "infinity", "no continuity", "continuity nahi", "beep nahi",
              "ओपन", "ओएल"]
QUESTION_WORDS = ["kitna", "kitni", "spec", "torque", "tolerance", "value kya", "kya hona", "hona chahiye",
                  "range", "rating", "how much", "what is"]
NOTE_WORDS = ["voice note", "note", "customer", "grahak", "message bana", "नोट", "ग्राहक", "कस्टमर"]
# Only explicit job commands: "fuse reset kiya" or "charger restart karke" must not wipe the job log.
RESET_WORDS = ["naya job", "new job", "naya kaam", "नया जॉब", "नया काम"]
# Parts outside the corpus. A spec question naming one is refused even if a generic word ("fuse", "volt")
# matches a corpus entry: "headlight ka fuse" is not the charging-port fuse.
FOREIGN_PARTS = ["controller", "motor", "headlight", "light", "brake", "horn", "bms", "throttle", "display",
                 "hub", "converter", "aftermarket", "कंट्रोलर", "मोटर", "लाइट", "ब्रेक"]
RICKSHAW_WORDS = ["rickshaw", "erickshaw", "e rickshaw", "toto", "रिक्शा", "टोटो"]

REFUSAL = ("Ye verified spec mere manual corpus mein nahi hai. Main andaza nahi lagaunga. "
           "Iske liye OEM manual ya authorised service se confirm karo.")
IMPLAUSIBLE = "Ye reading possible nahi lagti. Probe aur meter ki setting check karke dobara measure karo. "


# A word boundary that also covers Devanagari letters, vowel signs and viramas (U+0900–U+097F), so "हाँ"
# never matches inside "कहाँ" and "जी" never matches inside "जीरो".
_B = r"[\w\u0900-\u097F]"


def _has_word(text: str, words: list[str]) -> bool:
    for w in words:
        if re.search(rf"(?<!{_B})" + re.escape(w) + rf"(?!{_B})", text):
            return True
    return False


def is_no(text: str) -> bool:
    return _has_word(text, NO_WORDS)


def is_question(text: str) -> bool:
    return "?" in text or _has_word(text, ASK_WORDS) or _has_word(text, QUESTION_WORDS)


def is_yes(text: str) -> bool:
    """A clear yes only. 'gloves kaun se pehne?' or 'ruko, kar raha hoon' are not a yes.

    A question mark always vetoes ("gloves pehne hain?" repeats the prompt). A question word only vetoes when
    no finished action was said ("haan kar diya, ab kya karna hai" is still a yes).
    """
    if is_no(text) or _has_word(text, HOLD_WORDS) or "?" in text:
        return False
    if is_question(text) and not _has_word(text, DONE_WORDS):
        return False
    return _has_word(text, YES_WORDS) or _has_word(text, DONE_WORDS)


# normalize_numbers lower-cases, so "Ω" arrives as "ω". Each word must end at a word boundary ("2 ke" is not 2 k).
_UNIT_RE = (r"(?:(kohm|kiloohm|kilo ohm|kilo|kω|k|किलो|lakh|लाख|mega|megaohm|मेगा|milli|mili|mohm|mω|मिली)"
            r"(?![a-z\u0900-\u097F]))?\s*(?:(ohms?|ω|ओम|volts?|v|वोल्ट)(?![a-z\u0900-\u097F]))?")
STRONG_QUESTION = ["kitna", "kitni", "hona chahiye", "kya hona", "how much", "what is", "कितना", "कितनी"]
_NUM_RE = r"(-?\d+(?:\.\d+)?)"


def parse_reading(text: str, unit: str) -> float | None:
    """Extract one measurement from transcribed speech, in the spec's unit.

    Returns None (ask again) when there is no number, more than one number ("teen chaar volt"), or a unit
    that doesn't fit the step ("10 volt" on an ohm step). Never guesses between candidates.
    """
    t = re.sub(r"\b([A-Za-z]+)\d+\b", r"\1", text)  # pin labels: "T1 T2 pe 10 kilo ohm" has one reading
    t = normalize_numbers(t)
    if _has_word(t, OPEN_WORDS):
        return math.inf
    matches = list(re.finditer(_NUM_RE + r"\s*" + _UNIT_RE, t))
    if len(matches) > 1:  # "pin 1 aur 2 ke beech 10 kilo ohm": use the one number said with a unit...
        back_to_back = any(not (a.group(2) or a.group(3)) and not t[a.end():b.start()].strip()
                           for a, b in zip(matches, matches[1:]))
        # ...but "teen chaar volt" (3 4 volt) is a range, not a reading: ask again.
        matches = [] if back_to_back else [m for m in matches if m.group(2) or m.group(3)]
    if len(matches) != 1:
        return None
    m = matches[0]
    value = float(m.group(1))
    prefix = m.group(2) or ""
    said_unit = m.group(3) or ""
    said_unit = {"ohms": "ohm", "ω": "ohm", "volts": "volt"}.get(said_unit, said_unit)
    if prefix in ("lakh", "लाख"):
        value *= 100_000
        prefix = ""
    elif prefix in ("mega", "megaohm", "मेगा"):
        value *= 1_000_000
        prefix = ""
        said_unit = said_unit or "ohm"
    elif prefix in ("milli", "mili", "mohm", "mω", "मिली"):  # meters show mΩ = milli-ohm
        if unit == "V" and said_unit not in ("volt", "v", "वोल्ट"):
            return None
        value /= 1000.0
        prefix = ""
        said_unit = said_unit or ("volt" if unit == "V" else "ohm")
    has_k = bool(prefix)
    if prefix in ("kohm", "kiloohm", "kilo ohm", "kω"):
        said_unit = "ohm"
    if said_unit and (said_unit in ("volt", "v", "वोल्ट")) != (unit == "V"):
        return None  # a volt reading on an ohm step, or the reverse
    if has_k and unit == "V":
        return None
    if unit == "kohm" and not has_k and said_unit in ("ohm", "ओम"):
        value = value / 1000.0  # "10200 ohm" -> 10.2 kohm; "50 ohm" -> 0.05 kohm (then rejected as implausible)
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

    def lookup(self, text: str, vehicle_class: str | None = None) -> dict | None:
        """Return the single spec whose keywords match the query, else None (-> refusal).

        Class-specific specs only match the session's vehicle class. With no class known yet they still
        match, so the caller can ask for the class instead of refusing.
        """
        t = text.lower()
        if _has_word(t, FOREIGN_PARTS):
            return None
        best, best_score = None, 0
        for spec in self.specs.values():
            if vehicle_class and spec.get("vehicle_class") not in (None, vehicle_class):
                continue
            if not _has_word(t, spec["subject"]):
                continue  # "battery ka voltage" must not get the charger spec just because it says "voltage"
            score = sum(len(k) for k in spec["keywords"] if _has_word(t, [k]))
            if score > best_score:
                best, best_score = spec, score
        return best


@dataclass
class Session:
    id: str
    state: str = "INTAKE"  # INTAKE | SAFETY | VEHICLE_CLASS | AWAIT_READING | CONFIRM_READING | DIAGNOSED
    vehicle_class: str | None = None
    turns: int = 0  # replies sent; the client echoes it so a double-tapped "haan" can't confirm twice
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
        self.sessions: OrderedDict[str, Session] = OrderedDict()
        self.max_sessions = MAX_SESSIONS
        self._lock = threading.Lock()  # FastAPI runs sync handlers in a threadpool
        self._check_data()

    def _check_data(self) -> None:
        """Fail at startup, not mid-job, if the tree and the corpus disagree."""
        classes = set(self.corpus.vehicle_classes)
        for step in self.tree["steps"]:
            ids = list(step.get("spec_by_class", {}).values()) or [step["spec"]]
            if "spec_by_class" in step and set(step["spec_by_class"]) != classes:
                raise ValueError(f"step {step['id']} spec_by_class must cover {sorted(classes)}")
            for spec_id in ids:
                if spec_id not in self.corpus.specs:
                    raise ValueError(f"step {step['id']} cites unknown spec {spec_id}")

    # ---- public API -------------------------------------------------------
    def new_session(self) -> Session:
        s = Session(id=uuid.uuid4().hex)
        with self._lock:
            self.sessions[s.id] = s
            while len(self.sessions) > self.max_sessions:
                self.sessions.popitem(last=False)  # drop the least recently used session
        s.record("session_start")
        return s

    def get(self, session_id: str) -> Session | None:
        with self._lock:
            s = self.sessions.get(session_id)
            if s is not None:
                self.sessions.move_to_end(session_id)
            return s

    def turn(self, session_id: str, text: str, seq: int | None = None) -> dict:
        """One utterance. `seq` is the number of replies the client has seen; a mismatch means a duplicate or
        stale request (double tap, retry) and is answered without changing state."""
        with self._lock:
            s = self.sessions.get(session_id)
            if s is None:
                raise KeyError(session_id)
            if seq is not None and seq != s.turns:
                s.record("stale_turn_ignored", text=text, seq=seq, expected=s.turns)
                return self._reply(s, "Ek baar mein ek hi jawab. Pichla sawaal phir se: " + self._last_said(s),
                                   self._awaiting(s), stale=True, count=False)
            return self._turn(s, text)

    def _turn(self, s: Session, text: str) -> dict:
        t = (text or "").strip().lower()
        s.record("heard", text=text)

        if _has_word(t, RESET_WORDS):
            old = s
            s = self.sessions[s.id] = Session(id=s.id, turns=old.turns)
            s.record("session_start", previous_log_entries=len(old.log))
            return self._reply(s, "Theek hai, naya job shuru. Problem batao.", "free")

        if s.state == "DIAGNOSED" and _has_word(t, NOTE_WORDS):
            s.record("customer_note", diagnosis=s.diagnosis)
            return self._reply(s, "Customer ke liye note taiyaar hai. Padh ke sunata hoon, ya WhatsApp par bhejo.",
                               "free", customer_note=self.customer_note(s))

        # Spec questions are answered only from the corpus, and never while HV is locked or before the job
        # has started. A question that contains a number ("48 volt scooter ka charger kitna?") is still a
        # question, never a reading to read back.
        intake_problem = s.state == "INTAKE" and _has_word(t, self.tree["intake_keywords"])
        reading_with_unit = (s.state == "AWAIT_READING" and "?" not in t and not _has_word(t, STRONG_QUESTION)
                             and parse_reading(t, self._spec(s, self.steps[s.step_id])["unit"]) is not None)
        if (s.state not in ("CONFIRM_READING",) and _has_word(t, QUESTION_WORDS) and not intake_problem
                and not reading_with_unit):
            if self._locked(s):
                return self._locked_reply(s)
            if s.state == "INTAKE":
                return self._reply(s, "Pehle problem batao. Charging problem mein specs safety checklist ke "
                                      "baad bataunga.", "free")
            spec = self.corpus.lookup(t, s.vehicle_class)
            if spec is None:
                s.record("refusal", query=text)
                return self._reply(s, REFUSAL, self._awaiting(s), refused=True)
            if spec.get("vehicle_class") and not s.vehicle_class:
                return self._reply(s, "Ye value gaadi par depend karti hai. " + self.tree["vehicle_question"],
                                   self._awaiting(s))
            s.record("spec_quoted", spec=spec["id"], citation=spec["citation"])
            return self._reply(s, spec["text"], self._awaiting(s), citation=spec["citation"])

        handler = getattr(self, f"_on_{s.state.lower()}")
        return handler(s, t)

    def customer_note(self, s: Session) -> dict:
        """Plain-Hindi note for the vehicle owner. Text in keyless mode (wa.me carries text only)."""
        d = self.tree["diagnoses"][s.diagnosis]
        return {"text": d["customer"], "lang": "hi-IN", "trace": s.trace}

    def job_log(self, s: Session) -> dict:
        """Downloadable record of the job: SOP checklist answers, readings, citations, refusals."""
        cls = self.corpus.vehicle_classes.get(s.vehicle_class or "")
        return {
            "session_id": s.id,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "tree": self.tree["id"],
            "vehicle_class": cls["name"] if cls else None,
            "corpus": self.corpus.document,
            "diagnosis": s.diagnosis,
            "trace": s.trace,
            "log": s.log,
            "disclaimer": ("Prototype. SOP checklist answers are the mechanic's spoken self-declaration, "
                           "logged with a timestamp; they are not verification. Demo corpus is fictional."),
        }

    def detect_class(self, t: str, bare_number_ok: bool = False) -> str | None:
        """'48 volt scooter' -> scooter_48v, 'e-rickshaw' -> erickshaw_48v. 'unknown' if a class was named
        that the corpus doesn't cover (e.g. '96 volt'), None if no class was named at all.

        Only a number said with "volt" counts ("60 km chalne ke baad" is not a 60 V scooter), except when
        answering the class question directly (`bare_number_ok`: "sixty wala").
        """
        n = normalize_numbers(t)
        unit = r"\s*(?:v|volt|वोल्ट)" + ("?" if bare_number_ok else "")
        volts = re.findall(r"(?<![\d.])(\d{2,3})(?![\d.])" + unit + rf"(?!{_B})", n)
        if _has_word(n, RICKSHAW_WORDS) or "rickshaw" in n:
            cls = "erickshaw_48v"
            if volts and volts[0] != "48":
                return "unknown"
        elif volts:
            cls = f"scooter_{volts[0]}v"
        else:
            return None
        return cls if cls in self.corpus.vehicle_classes else "unknown"

    # ---- state handlers ---------------------------------------------------
    def _on_intake(self, s: Session, t: str) -> dict:
        if not _has_word(t, self.tree["intake_keywords"]):
            return self._reply(s, "Abhi main sirf e-scooter aur e-rickshaw charging problem ke liye trained hoon. "
                                  "Batao, kya gaadi charge nahi ho rahi?", "free")
        s.record("tree_selected", tree=self.tree["id"])
        cls = self.detect_class(t)
        if cls and cls != "unknown":
            self._set_class(s, cls)
        if self.tree.get("high_voltage"):
            s.state, s.safety_index = "SAFETY", 0
            first = self.tree["safety_checklist"][0]["say"]
            return self._reply(s, "Ruko. Ye traction charging circuit hai, high voltage ho sakta hai. "
                                  "Controller ya battery abhi mat kholo. " + first, "yes_no")
        return self._after_checklist(s)

    def _on_safety(self, s: Session, t: str) -> dict:
        checklist = self.tree["safety_checklist"]
        item = checklist[s.safety_index]
        if not is_yes(t):
            s.record("safety_not_confirmed", item=item["id"])
            hint = "Pehle haan ya nahi bolo. " if (is_question(t) or _has_word(t, HOLD_WORDS)) and not is_no(t) else ""
            return self._reply(s, hint + "Jab tak ye confirm nahi hota, main aage ke steps nahi bataunga. "
                               + item["say"], "yes_no")
        s.record("safety_confirmed", item=item["id"], note="spoken self-declaration, not verification")
        s.safety_index += 1
        if s.safety_index < len(checklist):
            return self._reply(s, checklist[s.safety_index]["say"], "yes_no")
        s.record("safety_checklist_complete")
        return self._after_checklist(s, prefix="Shukriya, SOP checklist complete. ")

    def _after_checklist(self, s: Session, prefix: str = "") -> dict:
        if not s.vehicle_class:
            s.state = "VEHICLE_CLASS"
            return self._reply(s, prefix + self.tree["vehicle_question"], "free")
        # Class heard at intake: say it out loud so a misheard class is caught ("naya job" to restart).
        name = self.corpus.vehicle_classes[s.vehicle_class]["say"]
        return self._start_step(s, self.tree["steps"][0]["id"], prefix=prefix + f"Gaadi: {name}. ")

    def _class_list(self) -> str:
        return ", ".join(c["say"] for c in self.corpus.vehicle_classes.values())

    def _on_vehicle_class(self, s: Session, t: str) -> dict:
        cls = self.detect_class(t, bare_number_ok=True)
        if cls is None:
            return self._reply(s, "Samajh nahi aaya. " + self.tree["vehicle_question"], "free")
        if cls == "unknown":
            s.record("refusal", query=t, reason="vehicle class not in corpus")
            return self._reply(s, "Is gaadi ka verified data mere manual corpus mein nahi hai. Main andaza nahi "
                                  "lagaunga. Abhi sirf ye: " + self._class_list() + ".", "free", refused=True)
        self._set_class(s, cls)
        name = self.corpus.vehicle_classes[cls]["say"]
        return self._start_step(s, self.tree["steps"][0]["id"], prefix=f"Theek hai, {name}. ")

    def _on_await_reading(self, s: Session, t: str) -> dict:
        step = self.steps[s.step_id]
        spec = self._spec(s, step)
        value = parse_reading(t, spec["unit"])
        if value is None:
            return self._reply(s, "Reading samajh nahi aayi. Sirf number aur unit bolo. " + step["say"], "reading")
        if not self._plausible(spec, value):
            # Rejected before the read-back: an impossible value is never offered for confirmation.
            s.record("reading_rejected_implausible", step=step["id"], heard=t,
                     parsed=fmt(value, spec["unit"]))
            return self._reply(s, IMPLAUSIBLE + step["say"], "reading", rejected=True)
        s.pending_value = value
        return self._reply(s, f"Aapne {fmt(value, spec['unit'])} bola. Sahi hai?", "yes_no")

    def _on_confirm_reading(self, s: Session, t: str) -> dict:
        step = self.steps[s.step_id]
        spec = self._spec(s, step)
        heard = parse_reading(t, spec["unit"])
        if heard is not None and heard != s.pending_value:
            # "haan, waise 52 tha": a different number is a correction, never a confirmation of the old one.
            s.record("reading_corrected", step=step["id"], old=fmt(s.pending_value, spec["unit"]))
            s.pending_value, s.state = None, "AWAIT_READING"
            return self._on_await_reading(s, t)
        if not is_yes(t):
            s.record("reading_not_confirmed", step=step["id"], reading=fmt(s.pending_value, spec["unit"]))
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
        return self._reply(s, "Diagnosis ho gaya. Customer ke liye 'note bana do' bolo, ya 'naya job' bolo.",
                           "free")

    # ---- helpers ----------------------------------------------------------
    def _start_step(self, s: Session, step_id: str, prefix: str = "", citation: str | None = None) -> dict:
        s.state, s.step_id, s.pending_value = "AWAIT_READING", step_id, None
        step = self.steps[step_id]
        return self._reply(s, prefix + step["say"], "reading", citation=citation or self._spec(s, step)["citation"])

    def _spec(self, s: Session, step: dict) -> dict:
        if "spec_by_class" in step:
            return self.corpus.specs[step["spec_by_class"][s.vehicle_class]]
        return self.corpus.specs[step["spec"]]

    def _set_class(self, s: Session, cls: str) -> None:
        s.vehicle_class = cls
        s.record("vehicle_class", vehicle_class=cls)

    @staticmethod
    def _plausible(spec: dict, value: float) -> bool:
        b = spec.get("plausible")
        if not b:
            return True
        if math.isinf(value):
            return bool(b.get("open_ok"))
        return b["min"] <= value <= b["max"]

    def _diagnose(self, s: Session, diag: str, prefix: str = "", citation: str | None = None) -> dict:
        s.state, s.diagnosis = "DIAGNOSED", diag
        s.record("diagnosis", diagnosis=diag)
        msg = self.tree["diagnoses"][diag]["mechanic"]
        return self._reply(s, prefix + msg + " Customer ke liye note chahiye toh bolo.", "free",
                           citation=citation, diagnosis=diag)

    def _locked(self, s: Session) -> bool:
        return s.state == "SAFETY"

    @staticmethod
    def _last_said(s: Session) -> str:
        return next((e["text"] for e in reversed(s.log) if e["kind"] == "said"), "")

    def _locked_reply(self, s: Session) -> dict:
        item = self.tree["safety_checklist"][s.safety_index]["say"]
        return self._reply(s, "Diagnostic steps abhi locked hain. Pehle safety. " + item, "yes_no")

    def _awaiting(self, s: Session) -> str:
        return {"SAFETY": "yes_no", "AWAIT_READING": "reading", "CONFIRM_READING": "yes_no"}.get(s.state, "free")

    def _reply(self, s: Session, say: str, awaiting: str, count: bool = True, **extra) -> dict:
        if s.state == "AWAIT_READING" and awaiting == "yes_no":
            s.state = "CONFIRM_READING"
        if count:
            s.turns += 1
            s.record("said", text=say)
        out = {"session_id": s.id, "seq": s.turns, "say": say, "state": s.state, "locked": self._locked(s),
               "awaiting": awaiting, "step_id": s.step_id, "vehicle_class": s.vehicle_class,
               "citation": None, "refused": False, "rejected": False}
        out.update(extra)
        return out
