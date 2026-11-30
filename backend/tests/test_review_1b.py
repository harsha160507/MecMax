"""Regression tests for the critical findings of the 1B review (docs/REVIEW_1B.md, CR-1 to CR-5)."""
from app.engine import Engine

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def run(e: Engine, lines: list[str]):
    s = e.new_session()
    r = None
    for line in lines:
        r = e.turn(s.id, line)
    return s.id, r


# ---- CR-1: a short echo tail of Mecmax's own prompt must never confirm anything ----------------

def test_cr1_short_echo_tails_do_not_tick_sop_items():
    e = Engine()
    sid, r = run(e, ["scooter charge nahi ho raha", "haan"])
    assert e.sessions[sid].safety_index == 1  # prompt now: "... MCB ya disconnect nikal diya hai?"
    # Changed by user decision in Phase T2 ("accept tail, keep guard"): the item's own done form said alone
    # ("nikal diya", "pehne hain") is the mechanic's answer and confirms the item, though it is a run of the prompt
    # tail. A tail without the item's own verb ("kiya hai") is still an echo and ticks nothing.
    r = e.turn(sid, "nikal diya")
    assert e.sessions[sid].safety_index == 2  # -> prompt: "Insulated gloves pehne hain?"
    r = e.turn(sid, "pehne hain")
    assert e.sessions[sid].safety_index == 3  # -> "Disconnect ke baad paanch minute wait kiya hai?"
    r = e.turn(sid, "kiya hai")
    assert e.sessions[sid].safety_index == 3 and r["state"] == "SAFETY"
    assert sum(1 for x in e.sessions[sid].log if x["kind"] == "echo_ignored") == 1


def test_cr1_echo_of_class_readback_does_not_confirm_class():
    e = Engine()
    sid, r = run(e, ["scooter charge nahi ho raha", *SAFETY, "48"])
    assert r["state"] == "CONFIRM_CLASS"
    for tail in ["sahi hai", "sahi"]:
        r = e.turn(sid, tail)
        assert r["state"] == "CONFIRM_CLASS" and not e.sessions[sid].class_confirmed
    r = e.turn(sid, "haan")
    assert r["state"] == "AWAIT_READING" and e.sessions[sid].class_confirmed


def test_cr1_echo_of_reading_readback_does_not_confirm_reading():
    e = Engine()
    sid, r = run(e, ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "40 volt"])
    assert r["state"] == "CONFIRM_READING"
    r = e.turn(sid, "sahi hai")
    assert r["state"] == "CONFIRM_READING" and e.sessions[sid].diagnosis is None
    r = e.turn(sid, "haan")
    assert r["state"] == "DIAGNOSED"


def test_cr1_echo_of_step_prompt_is_not_a_reading():
    e = Engine()
    sid, r = run(e, ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan", "0.2 ohm",
                     "haan"])
    assert e.sessions[sid].step_id == "s3_thermistor" and r["state"] == "AWAIT_READING"
    r = e.turn(sid, "T2 pin")  # tail of "... T1 aur T2 pin ke beech ..."
    assert r["state"] == "AWAIT_READING" and e.sessions[sid].pending_value is None


def _tail(say: str, n: int) -> str:
    return " ".join(say.replace("?", "").replace(".", "").split()[-n:])


def test_cr1_echo_tails_alone_never_progress():
    """A mic that only hears the last 1 or 2 words of each prompt can never move the job forward."""
    start = {"SAFETY": ["scooter charge nahi ho raha", "haan"],
             "CONFIRM_CLASS": ["scooter charge nahi ho raha", *SAFETY, "48"],
             "AWAIT_READING": ["48 volt scooter charge nahi ho raha", *SAFETY, "haan"],
             "CONFIRM_READING": ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "40 volt"]}
    for state, lines in start.items():
        for n in (1, 2):
            e = Engine()
            sid, r = run(e, lines)
            before = (r["state"], e.sessions[sid].safety_index, e.sessions[sid].class_confirmed)
            for _ in range(6):
                r = e.turn(sid, _tail(r["say"], n))
            s = e.sessions[sid]
            assert (r["state"], s.safety_index, s.class_confirmed) == before, (state, n)
            assert s.diagnosis is None and not s.trace


def test_cr1_genuine_short_answers_still_work():
    e = Engine()
    sid, r = run(e, ["scooter charge nahi ho raha", "haan", "haan", "haan", "haan", "48", "haan", "56.2 volt",
                     "haan"])
    assert r["state"] == "AWAIT_READING" and e.sessions[sid].step_id == "s2_fuse"


# ---- CR-2: no spec number before the SOP checklist is complete ----------------------------------

SPEC_QS = ["fuse kitna hona chahiye", "thermistor ka resistance kitna hai", "aux kitna hai",
           "charger output kitna hona chahiye"]
NUMBERS = ["1.0 ohm", "9.0", "11.0", "12.0", "14.4", "54.0", "58.8", "67.5", "73.0"]


def _no_number(r: dict):
    assert r["citation"] is None and not any(n in r["say"] for n in NUMBERS), r["say"]


def test_cr2_spec_questions_at_intake_give_no_number():
    for q in SPEC_QS:
        e = Engine()
        sid, r = run(e, [q])
        _no_number(r)
        assert r["state"] == "INTAKE"
        if "charger" not in q:  # the class-specific charger spec gets the class question instead
            assert any(x["kind"] == "spec_withheld" for x in e.sessions[sid].log)


def test_cr2_spec_questions_after_voice_reset_give_no_number():
    for q in SPEC_QS:
        e = Engine()
        sid, r = run(e, ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "naya job", q])
        _no_number(r)
        assert r["state"] == "INTAKE"


# ---- CR-3: no spec number for an unsupported or unconfirmed vehicle class ------------------------

ERICK_REFUSED = ["e-rickshaw charge nahi ho raha", "haan", "haan", "haan", "haan"]


def test_cr3_repro_a_erickshaw_at_intake_gets_no_fuse_number():
    e = Engine()
    sid, r = run(e, ["mera e-rickshaw hai", "fuse kitna hona chahiye"])
    _no_number(r)


def test_cr3_repro_b_after_class_refusal_no_number():
    e = Engine()
    sid, r = run(e, ERICK_REFUSED)
    assert r["state"] == "ASK_CLASS" and r["refused"]
    for q in SPEC_QS:
        r = e.turn(sid, q)
        _no_number(r)
        assert r["state"] == "ASK_CLASS"


def test_cr3_no_number_in_ask_class_or_confirm_class():
    e = Engine()
    sid, r = run(e, ["scooter charge nahi ho raha", *SAFETY])
    assert r["state"] == "ASK_CLASS"
    _no_number(e.turn(sid, "fuse kitna hona chahiye"))
    e.turn(sid, "48")
    assert e.sessions[sid].state == "CONFIRM_CLASS"
    _no_number(e.turn(sid, "fuse kitna hona chahiye"))


def test_cr3_class_independent_spec_answered_once_class_confirmed():
    e = Engine()
    sid, r = run(e, ["scooter charge nahi ho raha", *SAFETY, "48", "haan", "fuse kitna hona chahiye"])
    assert r["state"] == "AWAIT_READING" and "1.0 ohm" in r["say"] and r["citation"]


# ---- CR-4: a negated verb must not hide an unsupported vehicle -----------------------------------

def test_cr4_negation_after_unsupported_vehicle_still_refuses():
    e = Engine()
    for text in ["mera e-rickshaw nahi chal raha, charge nahi hota", "toto nahi chal raha",
                 "rickshaw nahi charge ho raha"]:
        assert e.corpus.detect_class(text) == "UNSUPPORTED", text
        assert e.corpus.detect_class(text, bare_number=True) == "UNSUPPORTED", text


def test_cr4_repro_refuses_after_sop():
    e = Engine()
    sid, r = run(e, ["mera e-rickshaw nahi chal raha, charge nahi hota", "haan", "haan", "haan", "haan"])
    assert r["state"] == "ASK_CLASS" and r["refused"] and e.sessions[sid].vehicle_class is None
    assert [x["at"] for x in e.sessions[sid].log if x["kind"] == "class_refused"] == ["intake"]


def test_cr4_negated_supported_class_is_still_dropped():
    e = Engine()
    assert e.corpus.detect_class("48 volt nahi, 60 volt scooter hai") == "60V"


# ---- CR-5: one bad character must not break the job log -----------------------------------------

def test_cr5_lone_surrogate_does_not_break_job_log_api():
    import json

    from fastapi.testclient import TestClient

    from app.main import app
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    body = r'{"session_id": "%s", "text": "\ud800 charge"}' % sid  # a lone UTF-16 surrogate, JSON-escaped
    assert c.post("/api/turn", content=body, headers={"content-type": "application/json"}).status_code == 200
    r = c.get(f"/api/session/{sid}/log")
    assert r.status_code == 200
    assert c.post("/api/turn", json={"session_id": sid, "text": "scooter charge nahi ho raha"}).status_code == 200
    r = c.get(f"/api/session/{sid}/log")
    assert r.status_code == 200
    json.dumps(r.json(), ensure_ascii=False).encode("utf-8")


def test_cr5_engine_stores_only_utf8_safe_text_and_caps_length():
    import json
    e = Engine()
    s = e.new_session()
    e.turn(s.id, "\ud800 scooter \udfff charge nahi ho raha")
    e.turn(s.id, "a" * 100_000)
    blob = json.dumps(e.sessions[s.id].log, ensure_ascii=False)
    blob.encode("utf-8")  # raises on a lone surrogate
    assert max(len(x.get("text", "")) for x in e.sessions[s.id].log if x["kind"] == "heard") <= 500
    assert e.sessions[s.id].state == "SAFETY"  # the rest of the text still works
