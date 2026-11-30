"""Phase U4: the frontend closes the mic while Mecmax speaks and tells the server the prompt finished playing.

Bug seen in real Chrome (30 Nov): at "Aapne 52 volt bola. Sahi hai?" the real reply "सही है" was refused with
"Ye meri apni awaaz lagti hai": a short reply that is the tail of the prompt was taken for the mic hearing Mecmax.

Contract:
  * POST /api/turn takes an optional `prompt_played` (bool, default false); Engine.turn(sid, text,
    prompt_played=False) passes it on.
  * prompt_played=True: the mic was closed while the last prompt played, so a SHORT reply (at most
    ECHO_TAIL_TOKENS tokens) that is a run of the prompt's tail is the mechanic's answer, not an echo. It then goes
    through the U1 classifier like any reply (a bare "hai" still never confirms).
  * Without the flag the echo guard is unchanged: the same tail reply is an echo and ticks / confirms nothing.
  * A long run of the prompt is an echo even with the flag.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine import ECHO_REPLY, Engine
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
APP_JS = ROOT / "frontend" / "app.js"
HARNESS = Path(__file__).resolve().parent / "js" / "mic_harness.mjs"


def _at_sop(k):
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    for _ in range(k):
        e.turn(sid, "haan")
    assert k == 4 or (e.sessions[sid].state == "SAFETY" and e.sessions[sid].safety_index == k)
    return e, sid


def _at_readback(value="52 volt"):
    e, sid = _at_sop(4)
    s = e.sessions[sid]
    assert s.state == "CONFIRM_CLASS", s.state
    e.turn(sid, "haan")
    r = e.turn(sid, value)
    assert e.sessions[sid].state == "CONFIRM_READING", r["say"]
    return e, sid, r


def _confirmed_readings(e, sid):
    return [x for x in e.sessions[sid].log if x["kind"] == "reading_confirmed"]


def _ticked(e, sid):
    return [x["item"] for x in e.sessions[sid].log if x["kind"] == "safety_confirmed"]


# ---- the reported bug -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("t", ["सही है", "sahi hai", "सही है।", "Sahi hai.", "sahi"])
def test_readback_tail_reply_confirms_when_the_prompt_finished_playing(t):
    e, sid, r = _at_readback()
    assert "Sahi hai?" in r["say"]
    out = e.turn(sid, t, prompt_played=True)
    assert len(_confirmed_readings(e, sid)) == 1, out["say"]
    assert not out["say"].startswith(ECHO_REPLY)


@pytest.mark.parametrize("t", ["सही है", "sahi hai"])
def test_readback_tail_reply_without_the_flag_is_still_echo(t):
    e, sid, _ = _at_readback()
    out = e.turn(sid, t)
    assert out["say"].startswith(ECHO_REPLY)
    assert not _confirmed_readings(e, sid) and e.sessions[sid].state == "CONFIRM_READING"


@pytest.mark.parametrize("t", ["है", "hai"])
def test_bare_copula_never_confirms_a_readback_even_with_the_flag(t):
    e, sid, _ = _at_readback()
    e.turn(sid, t, prompt_played=True)
    assert not _confirmed_readings(e, sid) and e.sessions[sid].state == "CONFIRM_READING"


@pytest.mark.parametrize("t", ["sahi hai kya", "सही है क्या", "nahi"])
def test_flagged_tail_replies_still_go_through_the_classifier(t):
    e, sid, _ = _at_readback()
    e.turn(sid, t, prompt_played=True)
    assert not _confirmed_readings(e, sid)


# ---- SOP items: a tail reply with the flag is an answer, without it an echo ---------------------------------------
TAILS = {0: ["off hai", "ऑफ़ है"], 1: ["diya hai", "nikal diya hai"], 2: ["pehne hain", "पहने हैं"],
         3: ["kiya hai", "wait kiya hai", "किया है"]}


@pytest.mark.parametrize("k,t", [(k, t) for k, ts in TAILS.items() for t in ts])
def test_sop_tail_reply_with_the_flag_ticks_the_item(k, t):
    e, sid = _at_sop(k)
    out = e.turn(sid, t, prompt_played=True)
    assert len(_ticked(e, sid)) == k + 1, out["say"]


@pytest.mark.parametrize("k", range(4))
@pytest.mark.parametrize("t", ["hai", "है", "hain", "kiya hai?", "kya kiya", "nahi"])
def test_sop_unsafe_replies_never_tick_even_with_the_flag(k, t):
    e, sid = _at_sop(k)
    e.turn(sid, t, prompt_played=True)
    assert len(_ticked(e, sid)) == k


@pytest.mark.parametrize("k", range(4))
def test_whole_prompt_is_still_an_echo_with_the_flag(k):
    e, sid = _at_sop(k)
    prompt = next(x["text"] for x in reversed(e.sessions[sid].log) if x["kind"] == "said")
    out = e.turn(sid, prompt, prompt_played=True)
    assert out["say"].startswith(ECHO_REPLY) and len(_ticked(e, sid)) == k


@pytest.mark.parametrize("t", ["sahi hai?", "nikal diya hai?", "wait kiya hai?"])
def test_tail_echoes_without_the_flag_still_tick_nothing(t):
    """The review_1b CR-1 rule, unchanged for the no-flag case."""
    for k in range(4):
        e, sid = _at_sop(k)
        e.turn(sid, t)
        assert len(_ticked(e, sid)) == k


# ---- API ---------------------------------------------------------------------------------------------------------
def test_api_turn_accepts_prompt_played_and_defaults_to_false():
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    for line in ["48 volt scooter charge nahi ho raha", "haan", "haan", "haan", "haan", "haan", "52 volt"]:
        assert c.post("/api/turn", json={"session_id": sid, "text": line}).status_code == 200
    r = c.post("/api/turn", json={"session_id": sid, "text": "सही है"}).json()
    assert r["say"].startswith(ECHO_REPLY)
    r = c.post("/api/turn", json={"session_id": sid, "text": "सही है", "prompt_played": True}).json()
    assert not r["say"].startswith(ECHO_REPLY) and "spec" in r["say"]


def test_api_rejects_a_non_bool_flag():
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    r = c.post("/api/turn", json={"session_id": sid, "text": "haan", "prompt_played": "maybe"})
    assert r.status_code == 422


# ---- frontend (Node harness) -------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    names = ["u4_rec_stopped_before_tts", "u4_restart_400ms_after_reply", "u4_tts_end_never_fires",
             "u4_played_flag_sent", "u4_play_note_stops_rec"]
    out = subprocess.run([node, str(HARNESS), str(APP_JS), *names], capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    data = json.loads(out.stdout.decode("utf-8"))
    for name in names:
        assert name in data, f"missing scenario {name}"
        assert "exception" not in data[name], f"{name}: {data[name]['exception']}"
    return data


def test_recognition_is_stopped_before_any_tts_starts(runs):
    r = runs["u4_rec_stopped_before_tts"]
    assert r["spokenWhileRecRunning"] == 0, r


def test_play_note_while_listening_stops_recognition_first(runs):
    r = runs["u4_play_note_stops_rec"]
    assert r["spokenWhileRecRunning"] == 0 and r["aborts"] >= 1, r
    assert r["listening"], "the one-tap listening session stays on"


def test_mic_restarts_about_400ms_after_the_audio_ends(runs):
    r = runs["u4_restart_400ms_after_reply"]
    assert r["at300"]["starts"] == 1, "the mic reopened before ~400 ms after the reply ended"
    assert r["at600"]["starts"] == 2 and r["at600"]["listening"]


def test_mic_restarts_even_if_the_tts_end_event_never_fires(runs):
    r = runs["u4_tts_end_never_fires"]
    assert r["starts"] == 2 and r["listening"], r


def test_turn_sends_the_prompt_played_flag(runs):
    r = runs["u4_played_flag_sent"]
    assert r["turns"][0].get("prompt_played") is False, r["turns"]
    assert r["turns"][1].get("prompt_played") is True, r["turns"]


def test_watchdog_and_plain_messages_kept():
    js = APP_JS.read_text(encoding="utf-8")
    assert "MIC_START_TIMEOUT_MS = 4000" in js
    assert "No internet: Chrome voice recognition needs internet" in js
