"""1G piece 3: Devanagari spoken text (`say_spoken`, `text_spoken`) for TTS, and the echo guard in Devanagari.

For every reply: `say` stays Roman (shown on screen); `say_spoken` is non-empty Devanagari, keeps only allowlisted
Latin tokens, and keeps every digit run of `say` unchanged and in order (no number may be invented or dropped).
"""
import json
import re
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import engine as eng
from app.engine import CLASS_QUESTION, CLASS_REFUSAL, ECHO_REPLY, REFUSAL, SPEC_BEFORE_SOP, Engine

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "backend" / "data"
SPOKEN_JSON = DATA / "spoken_hi.json"
APP_JS = ROOT / "frontend" / "app.js"
TREE = json.loads((DATA / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
CORPUS = json.loads((DATA / "corpus_demo_ds1.json").read_text(encoding="utf-8"))

HARD_LATIN_CEILING = {"DS-1", "DS", "T1", "T2", "MCB", "BMS", "OEM", "EV", "DC", "OL", "SOP"}
DIGIT_RUN = re.compile(r"\d+(?:\.\d+)?")
LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

SAFETY = ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya"]
INTAKE_48 = "Yaar, ye 48 volt ka EV scooter charge nahi le raha"
INTAKE_60 = "mera 60 volt scooter charge nahi ho raha"
TORQUE_Q = "aftermarket controller ka torque kitna hai?"
NOTE = "customer ke liye note bana do"


def _no_network(*a, **k):
    pytest.fail("un-patched urlopen called: a 1G test tried to reach the network")


@pytest.fixture(autouse=True)
def _guard(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _no_network)
    yield


def latin_allowlist() -> set[str]:
    raw = json.loads(SPOKEN_JSON.read_text(encoding="utf-8"))
    allow = set(raw["latin_allowlist"])
    assert allow <= HARD_LATIN_CEILING, f"allowlist widened beyond the agreed set: {allow - HARD_LATIN_CEILING}"
    return allow


def check_pair(roman: str, spoken, where=""):
    """The rules every (Roman, Devanagari) pair must meet."""
    assert isinstance(spoken, str) and spoken.strip(), f"empty spoken text {where}: {roman!r}"
    assert DEVANAGARI.search(spoken), f"no Devanagari {where}: {spoken!r}"
    bad = [t for t in LATIN_TOKEN.findall(spoken) if t not in latin_allowlist()]
    assert not bad, f"Latin left in spoken text {where}: {bad} in {spoken!r}"
    assert DIGIT_RUN.findall(roman) == DIGIT_RUN.findall(spoken), \
        f"digit runs differ {where}: {roman!r} -> {spoken!r}"


def check_reply(r: dict, where=""):
    assert "say" in r and "say_spoken" in r, f"reply has no say_spoken {where}"
    assert not DEVANAGARI.search(r["say"]), f"`say` must stay Roman Hinglish on screen {where}: {r['say']!r}"
    check_pair(r["say"], r["say_spoken"], where)
    note = r.get("customer_note")
    if note:
        assert "text_spoken" in note, "customer note has no text_spoken"
        check_pair(note["text"], note["text_spoken"], where + " (customer note)")


def drive(lines):
    e = Engine()
    sid = e.new_session().id
    replies = []
    for line in lines:
        r = e.turn(sid, line)
        check_reply(r, f"after {line!r} in {r['state']}")
        replies.append(r)
    return e, sid, replies


def demo_script_lines() -> list[str]:
    js = APP_JS.read_text(encoding="utf-8")
    m = re.search(r"const\s+DEMO_SCRIPT\s*=\s*\[(.*?)\];", js, re.DOTALL)
    assert m, "DEMO_SCRIPT not found in app.js"
    body = re.sub(r"//[^\n]*", "", m.group(1))
    return [json.loads(f'"{s}"') for s in re.findall(r'"((?:[^"\\]|\\.)*)"', body)]


# ---------- data file and to_spoken ----------

def test_spoken_json_allowlist_is_within_ceiling():
    allow = latin_allowlist()
    assert allow, "latin_allowlist is empty"
    assert all(isinstance(x, str) for x in allow)


def test_to_spoken_exists():
    from app.spoken import to_spoken
    assert callable(to_spoken)


@pytest.mark.parametrize("roman, piece", [
    ("56.2 volt", "56.2 वोल्ट"),
    ("0.2 ohm", "0.2 ओम"),
    ("10.2 kilo-ohm", "10.2 किलो-ओम"),
    ("open circuit", "ओपन सर्किट"),
    ("Aapne 56.2 volt bola. Sahi hai?", "56.2 वोल्ट"),
    ("Aapne 0.2 ohm bola. Sahi hai?", "0.2 ओम"),
    ("Aapne 10.2 kilo-ohm bola. Sahi hai?", "10.2 किलो-ओम"),
    ("Aapne open circuit bola. Sahi hai?", "ओपन सर्किट"),
    ("Aapne 48 volt scooter bola. Sahi hai?", "48 वोल्ट"),
])
def test_to_spoken_units(roman, piece):
    from app.spoken import to_spoken
    out = to_spoken(roman)
    assert piece in out, out
    check_pair(roman, out)


def test_to_spoken_keeps_digits_as_digits():
    from app.spoken import to_spoken
    out = to_spoken("56.2 volt")
    assert "56.2" in out
    assert not re.search(r"[०-९]", out), "digits must stay ASCII digits, not Devanagari digits"


def test_to_spoken_is_deterministic_and_pure():
    from app.spoken import to_spoken
    s = "Aapne 56.2 volt bola. Sahi hai?"
    assert to_spoken(s) == to_spoken(s)
    assert s == "Aapne 56.2 volt bola. Sahi hai?"


def _all_static_texts():
    texts = {"REFUSAL": REFUSAL, "SPEC_BEFORE_SOP": SPEC_BEFORE_SOP, "CLASS_QUESTION": CLASS_QUESTION,
             "CLASS_REFUSAL": CLASS_REFUSAL, "ECHO_REPLY": ECHO_REPLY}
    for item in TREE["safety_checklist"]:
        texts["safety:" + item["id"]] = item["say"]
    for step in TREE["steps"]:
        texts["step:" + step["id"]] = step["say"]
    for name, d in TREE["diagnoses"].items():
        texts["mechanic:" + name] = d["mechanic"]
        texts["customer:" + name] = d["customer"]
    for spec in CORPUS["specs"]:
        texts["spec:" + spec["id"]] = spec["text"]
    for c in CORPUS.get("vehicle_classes", []):
        texts["class:" + c["id"]] = c["say"]
    return texts


@pytest.mark.parametrize("name, roman", sorted(_all_static_texts().items()))
def test_to_spoken_every_static_text(name, roman):
    from app.spoken import to_spoken
    check_pair(roman, to_spoken(roman), name)


# ---------- reply sweep through the Engine ----------

FLOWS = {
    "demo_script": None,  # filled from app.js at run time
    "charger_faulty": [INTAKE_48, *SAFETY, "haan", "40 volt", "haan", NOTE, "kuch aur", "naya job"],
    "port_fuse_blown": [INTAKE_48, *SAFETY, "haan", "56.2 volt", "haan", "open hai", "haan", NOTE],
    "thermistor": [INTAKE_48, *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan", "OL aa raha hai", "haan", NOTE],
    "escalate_bms": [INTAKE_48, *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan", "10.2 kilo ohm", "haan",
                     NOTE],
    "sixty_volt": [INTAKE_60, *SAFETY, "haan", "66 volt", "haan", "0.5 ohm", "haan", "9.5 k", "haan", NOTE],
    "rejections_and_redo": [INTAKE_48, *SAFETY, "haan", "562 volt", "kuch nahi", "56.2 volt", "nahi", "56.2 volt",
                            "haan", "-3 ohm", "0.2 ohm", "haan"],
    "refusals": [TORQUE_Q, INTAKE_48, TORQUE_Q, *SAFETY, TORQUE_Q, "haan", TORQUE_Q,
                 "bahattar volt scooter ka charger kitna hai?", "saath volt scooter ka charger output kitna hai?"],
    "withheld": ["fuse ka resistance kitna hona chahiye?", "charger output kitna hona chahiye?",
                 "scooter charge nahi ho raha", SAFETY[0], "fuse ka resistance kitna hona chahiye?",
                 SAFETY[1], SAFETY[2], SAFETY[3], "fuse ka resistance kitna hona chahiye?",
                 "charger output kitna hona chahiye?"],
    "withheld_confirm_class": [INTAKE_48, *SAFETY, "fuse ka resistance kitna hona chahiye?", "haan"],
    "spec_answers": [INTAKE_48, *SAFETY, "haan", "fuse ka resistance kitna hona chahiye?",
                     "charger output kitna hona chahiye?", "thermistor ka resistance kitna hona chahiye?",
                     "auxiliary supply kitna hona chahiye?"],
    "spec_answers_60": [INTAKE_60, *SAFETY, "haan", "charger output kitna hona chahiye?"],
    "class_refusal_intake": ["e-rickshaw charge nahi ho raha", *SAFETY, "pata nahi", "48", "nahi", "60 volt",
                             "nahi, 48 volt hai", "haan"],
    "ask_class_paths": ["scooter charge nahi ho raha", *SAFETY, "kya?", "48 ya 60", "48", "nahi"],
    "n1_class_cleared_72": [INTAKE_48, *SAFETY, "bahattar volt scooter ka charger kitna hai?", "haan"],
    "n1_class_cleared_60": [INTAKE_48, *SAFETY, "saath volt scooter ka charger output kitna hai?", "60 volt", "haan"],
    "n1_erickshaw": [INTAKE_48, *SAFETY, "e-rickshaw ka charger output kitna hota hai?"],
    "intake_misc": ["hello", "60 volt scooter hai", "kuch nahi", "charge nahi ho raha"],
    "safety_no": ["scooter charge nahi ho raha", "nahi", "haan", "nahi abhi nahi", "haan", "haan", "haan"],
    "reset_mid_job": [INTAKE_48, *SAFETY, "haan", "56.2 volt", "naya job", INTAKE_60, "reset"],
    "diagnosed_other": [INTAKE_48, *SAFETY, "haan", "40 volt", "haan", "aur kuch", NOTE, NOTE],
}


@pytest.mark.parametrize("name", sorted(FLOWS))
def test_every_reply_has_valid_say_spoken(name):
    lines = FLOWS[name] if FLOWS[name] is not None else demo_script_lines()
    drive(lines)


def test_demo_script_ends_with_customer_note_text_spoken():
    _, _, replies = drive(demo_script_lines())
    note = replies[-1].get("customer_note")
    assert note and note["text_spoken"]
    assert note["text"] == TREE["diagnoses"]["port_thermistor_harness"]["customer"]


@pytest.mark.parametrize("diagnosis", sorted(TREE["diagnoses"]))
def test_every_customer_note_has_text_spoken(diagnosis):
    e = Engine()
    s = eng.Session(id="t")
    s.state, s.diagnosis = "DIAGNOSED", diagnosis
    note = e.customer_note(s)
    assert note["text"] == TREE["diagnoses"][diagnosis]["customer"]  # Roman text unchanged (wa.me share)
    check_pair(note["text"], note.get("text_spoken"), diagnosis)


def test_every_diagnosis_reached_and_checked():
    seen = set()
    for name in ("charger_faulty", "port_fuse_blown", "thermistor", "escalate_bms"):
        _, _, replies = drive(FLOWS[name])
        seen |= {r.get("diagnosis") for r in replies if r.get("diagnosis")}
    assert seen == set(TREE["diagnoses"])


def test_refusal_and_rejection_replies_are_marked_and_spoken():
    _, _, replies = drive(FLOWS["refusals"])
    assert any(r["refused"] for r in replies)
    _, _, replies = drive(FLOWS["rejections_and_redo"])
    assert any(r["notice"] == "rejected" for r in replies)
    _, _, replies = drive(FLOWS["withheld"])
    assert sum(r["notice"] == "withheld" for r in replies) >= 4


def test_spec_answer_spoken_keeps_every_number():
    _, _, replies = drive(FLOWS["spec_answers"])
    # Phase R c: spec answers now end with the current prompt.
    cited = [r for r in replies if r.get("citation") and any(r["say"].startswith(s["text"]) for s in CORPUS["specs"])]
    assert len(cited) == 4, [r["say"] for r in replies]
    for r in cited:
        assert DIGIT_RUN.findall(r["say"]) == DIGIT_RUN.findall(r["say_spoken"])


def test_echo_reply_is_spoken():
    e, sid, _ = drive([INTAKE_48, *SAFETY])
    r = e.turn(sid, "sahi hai")  # Roman echo tail of the class read-back
    assert r["say"].startswith(ECHO_REPLY)
    check_reply(r, "echo reply")


def test_reply_say_still_roman_and_unchanged():
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt"])
    assert replies[-1]["say"] == "Aapne 56.2 volt bola. Sahi hai?"
    assert "56.2 वोल्ट" in replies[-1]["say_spoken"]


def test_said_log_stores_spoken():
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt", "haan", TORQUE_Q])
    said = [x for x in e.sessions[sid].log if x["kind"] == "said"]
    assert len(said) == len(replies)
    for rec, r in zip(said, replies):
        assert rec["text"] == r["say"]
        assert rec.get("spoken") == r["say_spoken"]


# ---------- API ----------

def test_api_session_and_turn_have_say_spoken():
    from app.main import app as main_app
    c = TestClient(main_app)
    s = c.post("/api/session").json()
    check_reply(s, "/api/session")
    sid = s["session_id"]
    last = None
    for line in demo_script_lines():
        last = c.post("/api/turn", json={"session_id": sid, "text": line}).json()
        check_reply(last, f"/api/turn {line!r}")
    assert last["customer_note"]["text_spoken"]
    log = c.get(f"/api/session/{sid}/log").json()["log"]
    assert all("spoken" in x for x in log if x["kind"] == "said")


# ---------- echo guard in Devanagari (CR-1 must hold) ----------

def _tail(spoken: str, n=2) -> str:
    return " ".join(spoken.split()[-n:])


def _echo_count(e, sid):
    return sum(1 for x in e.sessions[sid].log if x["kind"] == "echo_ignored")


def test_devanagari_echo_tail_in_safety_ticks_nothing():
    e, sid, replies = drive(["scooter charge nahi ho raha", "haan"])
    s = e.sessions[sid]
    assert s.state == "SAFETY" and s.safety_index == 1
    tail = _tail(replies[-1]["say_spoken"])
    assert DEVANAGARI.search(tail), tail
    before = _echo_count(e, sid)
    r = e.turn(sid, tail)
    assert _echo_count(e, sid) == before + 1, f"Devanagari tail {tail!r} not treated as an echo"
    assert e.sessions[sid].safety_index == 1 and r["state"] == "SAFETY"
    assert not any(x["kind"] == "safety_not_confirmed" for x in e.sessions[sid].log[-3:])
    check_reply(r, "devanagari-input echo in SAFETY")


@pytest.mark.parametrize("answered", [0, 1, 2, 3])
def test_devanagari_echo_of_whole_safety_prompt_ticks_nothing(answered):
    e, sid, replies = drive(["scooter charge nahi ho raha", *SAFETY[:answered]])
    s = e.sessions[sid]
    assert s.state == "SAFETY" and s.safety_index == answered
    spoken = replies[-1]["say_spoken"]
    before = _echo_count(e, sid)
    r = e.turn(sid, spoken)
    assert _echo_count(e, sid) == before + 1, f"long Devanagari echo {spoken!r} not ignored"
    assert e.sessions[sid].safety_index == answered and r["state"] == "SAFETY"


def test_devanagari_echo_tail_in_confirm_class_confirms_nothing():
    e, sid, replies = drive([INTAKE_48, *SAFETY])
    s = e.sessions[sid]
    assert s.state == "CONFIRM_CLASS"
    tail = _tail(replies[-1]["say_spoken"])
    before = _echo_count(e, sid)
    r = e.turn(sid, tail)
    s = e.sessions[sid]
    assert _echo_count(e, sid) == before + 1, f"Devanagari tail {tail!r} not treated as an echo"
    assert r["state"] == "CONFIRM_CLASS" and s.vehicle_class == "48V" and s.class_confirmed is False
    assert not any(x["kind"] in ("vehicle_class_confirmed", "vehicle_class_rejected") for x in s.log)
    r = e.turn(sid, "haan")  # a genuine answer still works afterwards
    assert r["state"] == "AWAIT_READING" and e.sessions[sid].class_confirmed


def test_devanagari_echo_of_whole_class_readback_confirms_nothing():
    e, sid, replies = drive([INTAKE_48, *SAFETY])
    r = e.turn(sid, replies[-1]["say_spoken"])
    s = e.sessions[sid]
    assert r["state"] == "CONFIRM_CLASS" and s.class_confirmed is False and s.vehicle_class == "48V"


def test_devanagari_echo_tail_in_confirm_reading_confirms_nothing():
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt"])
    s = e.sessions[sid]
    assert s.state == "CONFIRM_READING" and s.pending_value == 56.2
    tail = _tail(replies[-1]["say_spoken"])
    before = _echo_count(e, sid)
    r = e.turn(sid, tail)
    s = e.sessions[sid]
    assert _echo_count(e, sid) == before + 1, f"Devanagari tail {tail!r} not treated as an echo"
    assert r["state"] == "CONFIRM_READING" and s.pending_value == 56.2
    assert not any(x["kind"] == "reading_confirmed" for x in s.log)
    r = e.turn(sid, "haan")
    assert any(x["kind"] == "reading_confirmed" for x in e.sessions[sid].log)


def test_devanagari_echo_of_whole_reading_readback_confirms_nothing():
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt"])
    r = e.turn(sid, replies[-1]["say_spoken"])
    s = e.sessions[sid]
    assert r["state"] == "CONFIRM_READING" and s.pending_value == 56.2
    assert not any(x["kind"] == "reading_confirmed" for x in s.log)


def test_devanagari_echo_of_step_prompt_is_not_a_reading():
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan"])
    s = e.sessions[sid]
    assert s.state == "AWAIT_READING" and s.step_id == "s3_thermistor"
    r = e.turn(sid, replies[-1]["say_spoken"])
    s = e.sessions[sid]
    assert r["state"] == "AWAIT_READING" and s.pending_value is None


def test_echo_still_guarded_on_roman():
    """The Roman echo guard (CR-1) still holds after 1G."""
    e, sid, _ = drive([INTAKE_48, *SAFETY, "haan", "56.2 volt"])
    r = e.turn(sid, "sahi hai")
    assert r["state"] == "CONFIRM_READING" and e.sessions[sid].pending_value == 56.2


def test_devanagari_answer_with_new_info_is_not_an_echo():
    """A Devanagari echo match must not swallow a real reading that adds a number."""
    e, sid, replies = drive([INTAKE_48, *SAFETY, "haan"])
    assert e.sessions[sid].state == "AWAIT_READING"
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING"
