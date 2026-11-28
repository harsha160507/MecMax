"""Deterministic diagnostic state machine.

Hard rules (see the project notes, "Safety rules"):
  * Every number spoken to the mechanic comes from the corpus and carries a citation.
  * A spec that is not in the corpus is refused, never guessed.
  * High-voltage trees stay locked until every safety checklist item is confirmed.
  * Every heard reading is read back and confirmed before it is compared.
The LLM (if any is ever added) may only rephrase `say` text; it must never produce numbers.
"""
from __future__ import annotations

import json
import math
import re
import time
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


def parse_reading(text: str, unit: str) -> float | None:
    """Extract a measurement from transcribed speech, in the spec's unit."""
    t = text.lower()
    if _has_word(t, OPEN_WORDS):
        return math.inf
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(k|kilo|kohm|kiloohm|kilo-ohm|kΩ)?\s*(ohm|Ω|volt|v)?", t)
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    has_k = bool(m.group(2))
    said_unit = m.group(3) or ""
    if unit == "kohm" and not has_k and said_unit.startswith(("ohm", "Ω")) and value >= 100:
        value = value / 1000.0  # "10200 ohm" -> 10.2 kohm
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
        if s.state not in ("CONFIRM_READING",) and _has_word(t, QUESTION_WORDS) and parse_reading(t, "V") is None:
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
