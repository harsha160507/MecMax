"""Extra tester checks for C3 (job log, SOP wording) and the fields auto re-listen relies on."""
import copy
import json
import re
from collections import deque
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.engine import Engine
from app.main import app

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]
FULL = ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan",
        "open hai", "haan"]
LOG_KEYS = {"session_id", "vehicle_class", "diagnosis", "trace", "log", "previous_jobs", "disclaimer"}
STATES = {"INTAKE", "SAFETY", "ASK_CLASS", "CONFIRM_CLASS", "AWAIT_READING", "CONFIRM_READING", "DIAGNOSED"}
AWAITING = {"free", "yes_no", "class", "reading"}

# Utterances the walker tries in every reachable state.
VOCAB = [
    "48 volt scooter charge nahi ho raha", "60 volt scooter charge nahi ho raha", "scooter charge nahi ho raha",
    "e-rickshaw charge nahi ho raha", "hello", *SAFETY, "haan", "nahi", "48", "60", "72", "pata nahi",
    "56.2 volt", "40 volt", "999 volt", "-5 volt", "0.2 ohm", "5 ohm", "OL hai", "open hai", "10 kilo ohm",
    "chhappan dashamlav do volt", "56..2 volt", "kuch bhi", "aftermarket controller ka torque kitna hai?",
    "fuse kitna hona chahiye", "72 volt scooter ka charger kitna hai", "charger output kitna hona chahiye",
    "customer note bana do", "naya job",
]

c = TestClient(app)


def safety_called_verified(say: str) -> bool:
    """'verified spec' / 'verified data' are about the corpus; anything else 'verif*' is the safety step."""
    rest = re.sub(r"verified (spec|data)", "", say.lower())
    return "verif" in rest


def check_reply(r: dict):
    json.dumps(r, allow_nan=False)
    assert not safety_called_verified(r["say"]), r["say"]
    assert r["state"] in STATES and r["awaiting"] in AWAITING
    if r["state"] == "DIAGNOSED":  # app.js stops the mic on exactly this pair
        assert r["awaiting"] == "free", r


def check_log_body(body: dict, sid: str):
    assert set(body) == LOG_KEYS and body["session_id"] == sid
    json.dumps(body, allow_nan=False)
    for e in body["log"]:
        ts = datetime.fromisoformat(e["t"])
        assert ts.tzinfo is not None, e["t"]
    for row in body["trace"]:
        assert row["citation"] and isinstance(row["citation"], str), row


def api_run(lines):
    sid = c.post("/api/session").json()["session_id"]
    replies = [c.post("/api/turn", json={"session_id": sid, "text": x}).json() for x in lines]
    return sid, replies


def get_log(sid):
    res = c.get(f"/api/session/{sid}/log")
    assert res.status_code == 200
    return res.json()


# ---- /log endpoint --------------------------------------------------------
def test_full_flow_reaches_diagnosis_and_log_is_complete():
    sid, replies = api_run(FULL)
    for r in replies:
        check_reply(r)
    assert replies[-1]["state"] == "DIAGNOSED" and replies[-1]["awaiting"] == "free"
    assert replies[-1]["diagnosis"] == "port_thermistor_harness"
    body = get_log(sid)
    check_log_body(body, sid)
    assert body["vehicle_class"] == "48V" and body["diagnosis"] == "port_thermistor_harness"
    assert [t["step"] for t in body["trace"]] == ["s1_charger", "s2_fuse", "s3_thermistor"]
    assert body["trace"][-1]["reading"] == "open circuit" and body["trace"][-1]["pass"] is False
    kinds = [e["kind"] for e in body["log"]]
    assert kinds[0] == "session_start" and kinds.count("safety_confirmed") == 4
    assert all(e.get("note") == "spoken self-declaration, not verification"
               for e in body["log"] if e["kind"] == "safety_confirmed")
    assert "not verification" in body["disclaimer"]


@pytest.mark.parametrize("lines", [
    [],                                                             # fresh session
    ["48 volt scooter charge nahi ho raha"],                        # SAFETY, locked
    ["48 volt scooter charge nahi ho raha", "charger kitna hona chahiye"],  # locked question
    ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "999 volt"],   # rejected reading
    ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "OL hai"],     # pending OL (inf) read-back
    ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "OL hai", "haan"],  # OL confirmed
    ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "aftermarket controller ka torque kitna hai?"],
    ["e-rickshaw charge nahi ho raha", *SAFETY],                    # class refusal after SOP
    ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "72 volt scooter ka charger kitna hai"],
    ["scooter charge nahi ho raha", *SAFETY, "72"],                 # class refusal in ASK_CLASS
    [*FULL, "customer note bana do"],
    [*FULL, "naya job"],
])
def test_log_json_safe_in_every_state(lines):
    sid, replies = api_run(lines)
    for r in replies:
        check_reply(r)
    check_log_body(get_log(sid), sid)


def test_log_records_refusals_and_rejections():
    sid, _ = api_run(["e-rickshaw charge nahi ho raha", *SAFETY, "48", "haan", "999 volt",
                      "aftermarket controller ka torque kitna hai?"])
    kinds = [e["kind"] for e in get_log(sid)["log"]]
    assert kinds.count("class_refused") == 1 and "reading_rejected" in kinds and kinds.count("refusal") == 1


def test_question_with_digits_in_await_reading_is_read_back_not_compared():
    """RISK (by design): a spec question with digits is taken as a reading, but only after a read-back."""
    sid, replies = api_run(["48 volt scooter charge nahi ho raha", *SAFETY, "haan",
                            "72 volt scooter ka charger kitna hai"])
    assert replies[-1]["state"] == "CONFIRM_READING" and "72 volt" in replies[-1]["say"]
    assert get_log(sid)["trace"] == []


@pytest.mark.parametrize("bad", ["nope", "..", "%2E%2E", "..%2F..%2Fetc", "x" * 5000, "सत्र", "😀",
                                 "' OR 1=1 --", "%00"])
def test_log_unknown_or_garbage_id_is_404(bad):
    res = c.get(f"/api/session/{bad}/log")
    assert res.status_code == 404


def test_log_path_traversal_is_not_served():
    for path in ["/api/session/../log", "/api/session/..%2F..%2Fmain.py/log", "/api/session/a/b/log"]:
        res = c.get(path)
        assert res.status_code == 404, path


def test_turn_unknown_session_is_404():
    res = c.post("/api/turn", json={"session_id": "nope", "text": "haan"})
    assert res.status_code == 404 and "state" not in res.json()  # app.js gets no say/state here


# ---- exhaustive walk of the engine --------------------------------------
def _key(s):
    return (s.state, s.safety_index, s.vehicle_class, s.class_confirmed, s.class_hint, s.step_id,
            s.pending_value, s.diagnosis, tuple(t["step"] for t in s.trace))


def test_walk_every_reachable_state():
    """BFS over every distinct engine state x VOCAB: every reply and every log stays within the rules."""
    e = Engine()
    root = e.new_session()
    seen, queue, diagnoses, turns = {_key(root)}, deque([root]), set(), 0
    while queue:
        s = queue.popleft()
        for line in VOCAB:
            cur = copy.deepcopy(s)
            e.sessions[cur.id] = cur
            r = e.turn(cur.id, line)
            turns += 1
            check_reply(r)
            nxt = e.sessions[cur.id]
            assert r["state"] == nxt.state
            assert r["locked"] == (nxt.state == "SAFETY")
            if nxt.state in ("AWAIT_READING", "CONFIRM_READING", "DIAGNOSED") and nxt.trace or nxt.step_id:
                assert nxt.class_confirmed, "a class-specific step started without a confirmed class"
            json.dumps(nxt.log, allow_nan=False)
            json.dumps(nxt.trace, allow_nan=False)
            assert all(t["citation"] for t in nxt.trace)
            if nxt.diagnosis:
                diagnoses.add(nxt.diagnosis)
            k = _key(nxt)
            if k not in seen:
                seen.add(k)
                queue.append(copy.deepcopy(nxt))
    assert diagnoses == {"charger_faulty", "port_fuse_blown", "port_thermistor_harness", "escalate_bms"}
    assert turns > 1000


def test_safety_never_complete_without_all_four_items():
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    for line in ["haan", "haan", "haan"]:
        r = e.turn(sid, line)
        assert r["locked"]
    r = e.turn(sid, "56.2 volt")  # a reading during SAFETY is not an answer
    assert r["locked"] and r["state"] == "SAFETY"


# ---- backend bugs / defence gaps found ------------------------------------
def test_reading_mentioning_restart_does_not_reset_job():
    sid, replies = api_run(["48 volt scooter charge nahi ho raha", *SAFETY, "haan",
                            "charger restart karke 56.2 volt aaya"])
    assert replies[-1]["state"] == "CONFIRM_READING"


def test_reset_keeps_audit_trail():
    sid, _ = api_run(["48 volt scooter charge nahi ho raha", *SAFETY, "naya job"])
    kinds = [e["kind"] for e in get_log(sid)["log"]]
    assert kinds.count("safety_confirmed") == 4


def test_own_prompt_echo_is_not_a_confirmation():
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    e.turn(sid, "haan key off hai")
    r = e.turn(sid, "haan MCB nikal diya")
    assert "gloves" in r["say"].lower()
    r = e.turn(sid, r["say"])  # the mic hears the TTS of the question itself
    assert "gloves" in r["say"].lower(), "the echoed question was accepted as a yes"


# ---- echo defence (auto re-listen) ------------------------------------------
def _to_safety_gloves(e):
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    e.turn(sid, "haan key off hai")
    r = e.turn(sid, "haan MCB nikal diya")
    return sid, r


@pytest.mark.parametrize("answer", ["haan", "haan gloves pehne hain", "haan pehne hain", "ji haan pehne hain"])
def test_real_answers_are_not_echo(answer):
    e = Engine()
    sid, r = _to_safety_gloves(e)
    assert "gloves" in r["say"].lower()
    r = e.turn(sid, answer)
    assert "gloves" not in r["say"].lower() and "apni awaaz" not in r["say"]


def test_echo_is_logged_and_prompt_repeated():
    e = Engine()
    sid, r = _to_safety_gloves(e)
    r2 = e.turn(sid, r["say"])
    assert r2["say"].startswith("Ye meri apni awaaz lagti hai") and r["say"] in r2["say"]
    r3 = e.turn(sid, r2["say"])  # echo of the echo reply is also ignored, prompt not doubled
    assert r3["say"].count("apni awaaz") == 1 and r3["state"] == "SAFETY"
    assert [x["kind"] for x in e.sessions[sid].log].count("echo_ignored") == 2


def test_readback_echo_does_not_confirm_reading():
    e = Engine()
    sid = e.new_session().id
    for line in ["48 volt scooter charge nahi ho raha", *SAFETY, "haan"]:
        e.turn(sid, line)
    r = e.turn(sid, "56.2 volt")
    assert r["state"] == "CONFIRM_READING"
    r = e.turn(sid, r["say"])  # "Aapne 56.2 volt bola. Sahi hai?" heard back
    assert r["state"] == "CONFIRM_READING" and e.sessions[sid].trace == []
    r = e.turn(sid, "haan sahi hai")
    assert e.sessions[sid].trace and e.sessions[sid].trace[0]["pass"]


@pytest.mark.parametrize("cmd", ["naya job", "new job", "reset", "shuru se karo", "naya job shuru karo", "restart karo"])
def test_short_reset_commands_still_reset(cmd):
    e = Engine()
    sid = e.new_session().id
    for line in ["48 volt scooter charge nahi ho raha", *SAFETY[:2]]:
        e.turn(sid, line)
    r = e.turn(sid, cmd)
    assert r["state"] == "INTAKE" and "naya job" in r["say"].lower()


@pytest.mark.parametrize("line", ["charger restart karke 56.2 volt aaya", "reset ke baad bhi charger se 56 volt aa raha hai",
                                  "maine scooter ko reset kiya phir bhi charge nahi ho raha"])
def test_reset_word_inside_a_sentence_keeps_the_job(line):
    e = Engine()
    sid = e.new_session().id
    for x in ["48 volt scooter charge nahi ho raha", *SAFETY, "haan"]:
        e.turn(sid, x)
    r = e.turn(sid, line)
    assert r["state"] != "INTAKE" and e.sessions[sid].vehicle_class == "48V"


def test_reset_keeps_previous_job_result_and_logs_reset():
    full = ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm", "haan",
            "open hai", "haan"]
    sid, _ = api_run([*full, "naya job"])
    body = get_log(sid)
    assert body["diagnosis"] is None and body["vehicle_class"] is None and body["trace"] == []
    assert len(body["previous_jobs"]) == 1
    prev = body["previous_jobs"][0]
    assert prev["diagnosis"] == "port_thermistor_harness" and prev["vehicle_class"] == "48V" and len(prev["trace"]) == 3
    assert any(x["kind"] == "job_reset" for x in body["log"])
    json.dumps(body, allow_nan=False)


def test_previous_jobs_capped_at_five():
    e = Engine()
    sid = e.new_session().id
    for _ in range(8):
        e.turn(sid, "naya job")
    assert len(e.sessions[sid].previous_jobs) == 5
