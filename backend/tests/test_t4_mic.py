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


# ---- cause 2: a stuck speechSynthesis.speaking never blocks the mic forever ----

def test_stuck_tts_speaking_is_cancelled_and_the_mic_opens(runs):
    r = runs["tts_stuck_speaking_does_not_block_forever"]
    assert r["at3s"]["starts"] == 0, "the mic still waits a few seconds for browser TTS"
    assert r["at6s"]["starts"] == 1 and r["at6s"]["listening"]
    assert r["at6s"]["cancels"] > r["at3s"]["cancels"], "the stuck utterance is cancelled before the mic opens"


def test_tap_works_without_speech_synthesis(runs):
    r = runs["no_speech_synthesis_tap_works"]
    assert r["starts"] == 1 and "Mic on" in r["heard"] and not r["errors"]


def test_every_speech_synthesis_cancel_is_guarded():
    import re
    for m in re.finditer(r"speechSynthesis\.cancel\(\)", JS):
        line = JS[JS.rfind("\n", 0, m.start()) + 1: JS.find("\n", m.end())]
        guarded = '"speechSynthesis" in window' in line
        # speak() and listen() return early / branch on speechSynthesis first.
        fn_start = JS.rfind("\nfunction ", 0, m.start())
        fn_start = max(fn_start, JS.rfind("\nasync function ", 0, m.start()))
        guarded = guarded or '"speechSynthesis" in window' in JS[fn_start: m.start()]
        assert guarded, f"unguarded speechSynthesis.cancel(): {line.strip()}"


# ---- cause 3: a clear on-screen message for each failure ----

ERROR_TEXT = {
    "not-allowed": ["Mic permission blocked", "🔒", "Microphone", "Allow", "reload", "text box"],
    "service-not-allowed": ["Chrome speech service blocked", "🔒", "Allow", "text box"],
    "network": ["No internet", "Google speech service", "text box"],
    "audio-capture": ["No mic found", "another app", "Windows mic settings"],
    "language-not-supported": ["Hindi (hi-IN)", "not available", "Use Chrome", "type below"],
    "bad-grammar": ["Mic error: bad-grammar", "Tap to talk", "text box"],
}


@pytest.mark.parametrize("code", sorted(ERROR_TEXT))
def test_each_error_code_shows_its_message_and_stops(runs, code):
    r = runs["error_codes"][code]
    for part in ERROR_TEXT[code]:
        assert part in r["heard"], f"{code}: {part!r} missing from {r['heard']!r}"
    assert not r["listening"] and r["starts"] == 1, f"{code}: the mic must stop, not retry in a loop"
    assert "error" in r["heardClass"].split()


def test_unsupported_browser_message(runs):
    r = runs["unsupported_browser"]
    assert r["talkDisabled"]
    assert "Voice not supported in this browser. Use Chrome or Edge, or type below." in r["heard"]


def test_insecure_context_message(runs):
    r = runs["insecure_context"]
    for s in (r["onLoad"], r["afterTap"]):
        assert "https" in s["heard"] and "localhost" in s["heard"]
    assert r["afterTap"]["starts"] == 0 and not r["afterTap"]["listening"]


def test_start_exception_shows_name_and_message(runs):
    r = runs["start_throws"]
    assert "NotAllowedError" in r["heard"] and "Permission dismissed" in r["heard"]
    assert not r["listening"]


def test_invalid_state_on_start_is_quiet_but_watched(runs):
    r = runs["start_invalid_state_is_quiet"]
    assert r["quiet"]["heard"] == "" and r["quiet"]["listening"]
    assert "Mic start nahi hua" in r["stuck"]["heard"] and not r["stuck"]["listening"]


def test_heard_line_clears_the_error_style(runs):
    r = runs["heard_line_clears_error_style"]
    assert "error" in r["hint"]["heardClass"].split()
    assert r["heardLine"]["heard"] == "🗣️ haan" and "error" not in r["heardLine"]["heardClass"].split()


def test_error_style_exists():
    css = (ROOT / "frontend" / "style.css").read_text(encoding="utf-8")
    assert ".heard.error" in css


# ---- review fix 1: our own late "aborted" never kills a quick re-tap ----

def test_stop_then_quick_retap_ignores_our_stale_abort_and_opens_the_mic(runs):
    r = runs["stop_then_quick_retap"]
    assert r["beforeStale"]["listening"] and r["beforeStale"]["starts"] == 1  # start() hit InvalidStateError
    a = r["afterStale"]
    assert "aborted" not in a["heard"] and "error" not in a["heardClass"].split()
    assert a["listening"] and a["starts"] == 2, "the stale end must open the mic for the new session"
    assert "Mic on" in r["opened"]["heard"]


def test_typed_input_then_quick_retap_ignores_our_stale_abort(runs):
    r = runs["typed_then_quick_retap"]
    assert "aborted" not in r["heard"] and r["listening"] and r["starts"] == 2


# ---- review fix 2: the stuck-flag cap never cuts our own speech ----

def test_long_note_played_while_listening_is_not_cut_and_the_mic_waits(runs):
    r = runs["play_long_note_while_listening"]
    assert r["at8s"]["interrupted"] == 0, "the 5 s stuck-flag cap cut the note mid-sentence"
    assert r["at8s"]["starts"] == 1, "the mic opened while Mecmax was reading the note"
    assert r["at14s"]["interrupted"] == 0 and r["at14s"]["starts"] == 2 and r["at14s"]["listening"]


# ---- review fix 3: Chrome's permission prompt is not a dead mic ----

def test_open_permission_prompt_does_not_trip_the_watchdog(runs):
    r = runs["perm_prompt_open_long"]
    for s in (r["atTap"], r["at6s"]):
        assert "Chrome is asking for mic permission: click Allow." in s["heard"]
        assert s["listening"] and "Mic start nahi hua" not in s["heard"]
    assert "Mic on" in r["allowed"]["heard"] and r["allowed"]["listening"]


@pytest.mark.parametrize("name", ["perm_granted_keeps_watchdog", "perm_query_throws_keeps_watchdog"])
def test_watchdog_kept_when_no_prompt_is_open(runs, name):
    r = runs[name]
    assert "Mic start nahi hua" in r["heard"] and not r["listening"]


# ---- review fix 4: "Mic on" only once audio flows ----

def test_onstart_says_opening_and_audiostart_says_mic_on(runs):
    r = runs["onstart_shows_mic_on"]
    assert "Mic khul raha hai" in r["opening"] and "Mic on" not in r["opening"]
    assert "Mic on" in r["heard"]


def test_onstart_without_audiostart_still_trips_the_watchdog(runs):
    r = runs["onstart_without_audiostart"]
    assert "Mic on" not in r["afterStart"]["heard"]
    a = r["at45s"]
    assert "Mic start nahi hua" in a["heard"] and not a["listening"]
