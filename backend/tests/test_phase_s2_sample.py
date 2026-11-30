"""Phase S2: user-facing lines call the DS-1 corpus "sample", never "verified".

DS-1 is fictional sample data and its licence is not confirmed, so the refusal says "sample spec", the class refusal
and the BMS escalation say "sample data". Only the wording changes, not the logic.

Devanagari spelling the Fixer must add to data/spoken_hi.json "words": "sample": "सैंपल"
(so say_spoken has no Roman "sample" left over; unmapped words stay Latin in app/spoken.py).

Kept on purpose (not claims that the data is verified): "spoken self-declaration, not verification" in
engine.py's safety log note, main.py's JOB_LOG_DISCLAIMER and frontend/index.html, and the unused "verified"
entry of spoken_hi.json's word map.
"""
import json
import re
from pathlib import Path

from app import engine as eng
from app.engine import DATA_DIR, Engine
from app.spoken import to_spoken

ROOT = Path(__file__).resolve().parents[2]
TREE = json.loads((DATA_DIR / "tree_ev_not_charging.json").read_text(encoding="utf-8"))
CORPUS = json.loads((DATA_DIR / "corpus_demo_ds1.json").read_text(encoding="utf-8"))
SAMPLE_DEV = "सैंपल"
VERIFIED = re.compile(r"verified|वेरिफ़ाइड|वेरिफाइड|सत्यापित", re.I)
LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*")

SAFETY = ["haan key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan paanch minute ho gaya"]
INTAKE_48 = "Yaar, ye 48 volt ka EV scooter charge nahi le raha"
INTAKE_60 = "mera 60 volt scooter charge nahi ho raha"
TORQUE_Q = "aftermarket controller ka torque kitna hai?"
NOTE = "customer note bana do"
TO_S1 = [INTAKE_48, *SAFETY, "haan"]
BMS_FLOW = TO_S1 + ["56.2 volt", "haan", "0.2 ohm", "haan", "10.2 kilo ohm", "haan"]

FLOWS = [
    TO_S1 + [TORQUE_Q],
    TO_S1 + ["56.2 volt", "haan", "0.2 ohm", "haan", TORQUE_Q],
    ["72 volt ka scooter charge nahi ho raha", *SAFETY, "haan"],
    ["e-rickshaw charge nahi ho raha", *SAFETY, "haan"],
    ["scooter charge nahi ho raha", *SAFETY, "72", "48", "haan"],
    TO_S1 + ["bahattar volt scooter ka charger kitna hai?"],
    TO_S1 + ["40 volt", "haan", NOTE, "naya job"],
    TO_S1 + ["56.2 volt", "haan", "open hai", "haan", NOTE],
    TO_S1 + ["56.2 volt", "haan", "0.2 ohm", "haan", "OL aa raha hai", "haan", NOTE],
    BMS_FLOW + [NOTE],
    [INTAKE_60, *SAFETY, "haan", "66 volt", "haan", "0.5 ohm", "haan", "9.5 k", "haan", NOTE],
    [TORQUE_Q, INTAKE_48, TORQUE_Q, *SAFETY, TORQUE_Q, "haan", TORQUE_Q, "fuse kitna hona chahiye",
     "battery ka voltage kitna hai", "562 volt", "56.2 volt", "nahi", "phir se bolo"],
]


def drive(lines):
    e = Engine()
    sid = e.new_session().id
    outs = [e.turn(sid, line) for line in lines]
    return e, sid, outs


def no_roman_sample(spoken: str):
    assert "sample" not in [t.lower() for t in LATIN_TOKEN.findall(spoken)], spoken


# ---- the corpus refusal ------------------------------------------------------------------------------

def test_s2_refusal_constant_says_sample_spec():
    assert "sample spec" in eng.REFUSAL.lower()
    assert not VERIFIED.search(eng.REFUSAL)


def test_s2_corpus_refusal_at_reading_step_says_sample_spec():
    for lines in (TO_S1, TO_S1 + ["56.2 volt", "haan", "0.2 ohm", "haan"]):
        e, sid, outs = drive(lines)
        assert outs[-1]["state"] == "AWAIT_READING"
        out = e.turn(sid, TORQUE_Q)
        assert out["refused"] is True
        assert "sample spec" in out["say"].lower(), out["say"]
        assert not VERIFIED.search(out["say"]) and not VERIFIED.search(out["say_spoken"])
        assert SAMPLE_DEV in out["say_spoken"], out["say_spoken"]
        no_roman_sample(out["say_spoken"])
        assert out["state"] == "AWAIT_READING"  # logic unchanged: the job carries on


# ---- the class refusal -------------------------------------------------------------------------------

def test_s2_class_refusal_constant_says_sample_data():
    assert "sample data" in eng.CLASS_REFUSAL.lower()
    assert not VERIFIED.search(eng.CLASS_REFUSAL)


def test_s2_class_refusal_after_sop_72v_says_sample_data():
    _, _, outs = drive(["72 volt ka scooter charge nahi ho raha", *SAFETY])
    out = outs[-1]
    assert out["refused"] is True and out["awaiting"] == "class", out
    assert "is vehicle class ka sample data" in out["say"].lower(), out["say"]
    assert not VERIFIED.search(out["say"]) and not VERIFIED.search(out["say_spoken"])
    assert SAMPLE_DEV in out["say_spoken"], out["say_spoken"]
    no_roman_sample(out["say_spoken"])


def test_s2_class_refusal_mid_step_says_sample_data():
    e, sid, _ = drive(TO_S1)
    out = e.turn(sid, "bahattar volt scooter ka charger kitna hai?")
    assert out["refused"] is True
    assert "sample data" in out["say"].lower() and not VERIFIED.search(out["say"]), out["say"]
    assert SAMPLE_DEV in out["say_spoken"]


# ---- the BMS escalation (tree JSON "mechanic" text) -------------------------------------------------

def test_s2_bms_mechanic_text_in_tree_says_sample_data():
    text = TREE["diagnoses"]["escalate_bms"]["mechanic"]
    assert "sample data" in text.lower() and not VERIFIED.search(text), text


def test_s2_bms_escalation_reply_says_sample_data():
    _, _, outs = drive(BMS_FLOW)
    out = outs[-1]
    assert out["state"] == "DIAGNOSED" and out.get("diagnosis") == "escalate_bms", out
    assert "BMS diagnosis ke liye sample data" in out["say"], out["say"]
    assert not VERIFIED.search(out["say"]) and not VERIFIED.search(out["say_spoken"])
    assert SAMPLE_DEV in out["say_spoken"], out["say_spoken"]
    no_roman_sample(out["say_spoken"])


def test_s2_spoken_map_has_sample():
    words = json.loads((DATA_DIR / "spoken_hi.json").read_text(encoding="utf-8"))["words"]
    assert words.get("sample") == SAMPLE_DEV
    assert to_spoken("sample spec") == f"{SAMPLE_DEV} स्पेक"
    assert to_spoken("sample data") == f"{SAMPLE_DEV} डेटा"


# ---- sweeps ------------------------------------------------------------------------------------------

def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def test_s2_sweep_replies_and_notes_never_say_verified():
    seen = 0
    for lines in FLOWS:
        _, _, outs = drive(lines)
        for out in outs:
            seen += 1
            for key in ("say", "say_spoken"):
                assert not VERIFIED.search(out[key]), (key, out[key])
            note = out.get("customer_note")
            if note:
                for key in ("text", "text_spoken"):
                    assert not VERIFIED.search(note[key]), (key, note[key])
    assert seen > 50


def test_s2_sweep_tree_and_corpus_strings_never_say_verified():
    for s in list(_strings(TREE)) + list(_strings(CORPUS)):
        assert not VERIFIED.search(s), s
        assert not VERIFIED.search(to_spoken(s)), s


def test_s2_sweep_engine_string_constants_never_say_verified():
    for name, val in vars(eng).items():
        if name.isupper() and isinstance(val, str):
            assert not VERIFIED.search(val), (name, val)


def test_s2_sweep_frontend_never_says_verified():
    # "not verification" (index.html disclaimer) is allowed: the pattern only matches "verified".
    for rel in ("frontend/index.html", "frontend/app.js"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert not VERIFIED.search(text), rel


def test_s2_kept_disclaimers_still_say_not_verification():
    from app.main import JOB_LOG_DISCLAIMER
    assert "not verification" in JOB_LOG_DISCLAIMER
    assert "not verification" in (ROOT / "frontend/index.html").read_text(encoding="utf-8")
