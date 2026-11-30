"""T4: the mic button gives feedback and never fails silently.

Behaviour tests: frontend/app.js runs under Node (tests/js/mic_harness.mjs) with a fake DOM, fake timers,
fake speechSynthesis and a fake webkitSpeechRecognition driven by hand. Skipped if node is not installed.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP_JS = ROOT / "frontend" / "app.js"
HARNESS = Path(__file__).resolve().parent / "js" / "mic_harness.mjs"
JS = APP_JS.read_text(encoding="utf-8")

NO_SPEECH = "Kuch sunai nahi diya. Mic ke paas bolo."
SELECTED_MIC = "Check the selected mic in Chrome settings."


@pytest.fixture(scope="module")
def runs():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    out = subprocess.run([node, str(HARNESS), str(APP_JS)], capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    data = json.loads(out.stdout.decode("utf-8"))
    for name, r in data.items():
        assert "exception" not in r, f"{name}: {r['exception']}"
    return data


# ---- cause 1: feedback between tap and result ----

def test_onstart_shows_mic_on(runs):
    r = runs["onstart_shows_mic_on"]
    assert r["starts"] == 1 and r["listening"]
    assert "Mic on" in r["heard"] and "Mic on" not in r["before"]


def test_audiostart_shows_mic_on(runs):
    assert "Mic on" in runs["audiostart_shows_mic_on"]["heard"]


def test_first_no_speech_turn_shows_a_message_right_away(runs):
    r = runs["no_speech_first_turn"]
    e = r["afterError"]
    assert NO_SPEECH in e["heard"] and SELECTED_MIC in e["heard"]
    assert e["listening"], "one silent turn must not stop the mic"
    assert r["afterEnd"]["starts"] == 2, "the mic reopens after the first silent turn"
    # The hint stays visible next to the status on the next turn.
    assert NO_SPEECH in r["nextTurn"]["heard"] and "Mic on" in r["nextTurn"]["heard"]


def test_silent_end_without_error_also_shows_the_message(runs):
    r = runs["silent_end_without_error"]
    assert NO_SPEECH in r["heard"] and r["listening"] and r["starts"] == 2


def test_two_silent_turns_stop_the_mic(runs):
    r = runs["two_silent_turns_stop"]
    assert not r["listening"] and r["starts"] == 2
    assert "Kuch sunai nahi diya" in r["heard"] and "Mic band" in r["heard"]


def test_aborted_not_caused_by_us_is_shown_and_does_not_loop(runs):
    r = runs["aborted_not_ours"]
    assert not r["listening"] and r["starts"] == 1
    assert "aborted" in r["heard"]


def test_our_own_stop_stays_quiet(runs):
    r = runs["own_stop_is_quiet"]
    assert r["heard"] == "Mic band." and not r["listening"] and r["starts"] == 1


def test_start_watchdog_fires_when_the_mic_never_starts(runs):
    r = runs["watchdog_fires"]
    assert r["at3s"]["listening"] and "Mic start nahi hua" not in r["at3s"]["heard"]
    a = r["at45s"]
    assert not a["listening"] and a["aborts"] >= 1
    assert "Mic start nahi hua" in a["heard"] and "text box" in a["heard"]


def test_start_watchdog_quiet_once_started(runs):
    r = runs["watchdog_quiet_after_start"]
    assert r["listening"] and "Mic start nahi hua" not in r["heard"]


def test_result_then_mic_reopens_after_the_reply(runs):
    r = runs["result_then_relisten"]
    assert r["afterReply"]["heard"].startswith("🗣️ haan key off hai")
    assert r["afterReply"]["starts"] == 2 and r["afterReply"]["listening"]
    assert "haan key off hai" in r["relistened"]["heard"] and "Mic on" in r["relistened"]["heard"]
    assert NO_SPEECH not in r["relistened"]["heard"]


def test_watchdog_timeout_is_a_named_constant():
    assert "MIC_START_TIMEOUT_MS" in JS
