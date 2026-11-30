"""Phase T3 review nits.

1. The tail-only echo exemption is for a bare answer only: every token a yes/no answer word ("haan", "nahi",
   "haan ji", "हाँ"). A 1-2 token mid-prompt run with any other prompt word ("sirf haan", "haan ya", "confirm",
   "pehle confirm") stays an echo, so it never confirms anything.
"""
import pytest

from app.engine import ECHO_TAIL_TOKENS, Engine, _tokens, is_echo
from test_phase_t3_echo import INTAKE, REPLIES

BARE = {"haan", "haa", "ha", "han", "yes", "yeah", "haanji", "haanjee", "ji", "no", "nahi", "nahin", "nhi", "nai",
        "not", "हाँ", "हां", "हाँजी", "हांजी", "जी", "नहीं", "ना"}


def _mid_runs():
    """Every 1-2 token run of every SAFETY / read-back reply that lies outside its tail and holds a prompt word
    that is not a bare answer word: each must stay an echo."""
    out = set()
    for r in REPLIES:
        for text in (r["say"], r["say_spoken"]):
            toks = _tokens(text)
            body = toks[:-ECHO_TAIL_TOKENS]
            for n in (1, 2):
                for i in range(len(body) - n + 1):
                    run = body[i:i + n]
                    if not all(w in BARE for w in run):
                        out.add((" ".join(run), text))
    return sorted(out)


MID_RUNS = _mid_runs()


def test_mid_runs_include_the_reported_ones():
    runs = {r for r, _ in MID_RUNS}
    assert {"sirf haan", "haan ya", "confirm", "pehle confirm", "सिर्फ़ हाँ", "हाँ या"} <= runs, runs


@pytest.mark.parametrize("run,text", MID_RUNS)
def test_a_mid_prompt_run_with_a_prompt_word_is_an_echo(run, text):
    assert is_echo(run, text), (run, text)


def _engine_at(state):
    e = Engine()
    s = e.new_session()
    n = len(e.tree["safety_checklist"])
    lines = {"SAFETY": [INTAKE], "CONFIRM_CLASS": [INTAKE] + ["haan"] * n,
             "CONFIRM_READING": [INTAKE] + ["haan"] * (n + 1) + ["56.2 volt"]}[state]
    for t in lines:
        e.turn(s.id, t)
    assert e.sessions[s.id].state == state
    return e, s.id


def _snapshot(e, sid):
    x = e.sessions[sid]
    return (x.state, x.safety_index, x.class_confirmed, x.pending_value, len(x.trace))


@pytest.mark.parametrize("state", ["SAFETY", "CONFIRM_CLASS", "CONFIRM_READING"])
@pytest.mark.parametrize("t", ["sirf haan", "haan ya", "Sirf haan.", "सिर्फ़ हाँ", "हाँ या"])
def test_run_of_the_reask_never_confirms(state, t):
    e, sid = _engine_at(state)
    e.turn(sid, "hmm")  # the "Main samjha nahi. Sirf haan ya nahi bolo." re-ask
    before = _snapshot(e, sid)
    r = e.turn(sid, t)
    assert _snapshot(e, sid) == before, (t, r["say"])
    assert any(x["kind"] == "echo_ignored" for x in e.sessions[sid].log[-3:]), r["say"]


@pytest.mark.parametrize("t", ["confirm", "pehle confirm", "Confirm."])
def test_confirm_from_the_key_off_prompt_never_confirms(t):
    e, sid = _engine_at("SAFETY")
    r = e.turn(sid, t)
    assert e.sessions[sid].safety_index == 0, r["say"]


@pytest.mark.parametrize("t", ["confirm", "class confirm"])
def test_confirm_from_the_class_first_lead_never_confirms(t):
    e, sid = _engine_at("CONFIRM_CLASS")
    e.turn(sid, "charger kitna hona chahiye?")  # "Pehle vehicle class confirm karo. Aapne ... Sahi hai?"
    r = e.turn(sid, t)
    assert not e.sessions[sid].class_confirmed, r["say"]


@pytest.mark.parametrize("state", ["SAFETY", "CONFIRM_CLASS", "CONFIRM_READING"])
@pytest.mark.parametrize("t", ["haan", "haan ji", "हाँ"])
def test_bare_haan_after_the_reask_still_confirms(state, t):
    e, sid = _engine_at(state)
    e.turn(sid, "hmm")
    before = _snapshot(e, sid)
    e.turn(sid, t)
    assert _snapshot(e, sid) != before


# ---- 2. a correction at a read-back clears the value; only filler keeps it -----------------------------------
CORRECTIONS = ["wrong", "Wrong.", "galat", "dobara measure karta hoon", "dobara check karta hoon", "badlo", "ruko",
               "ek minute", "measure karunga", "phir se measure karo", "dubara naapta hoon"]
FILLER = ["hmm", "achha", "ji", "umm", "accha"]


@pytest.mark.parametrize("t", CORRECTIONS)
def test_correction_at_reading_readback_clears_the_reading(t):
    e, sid = _engine_at("CONFIRM_READING")
    r = e.turn(sid, t)
    x = e.sessions[sid]
    assert x.state == "AWAIT_READING" and x.pending_value is None and not x.trace, (t, r["say"])
    assert r["say"] == "Theek hai, reading dobara bolo.", r["say"]


@pytest.mark.parametrize("t", CORRECTIONS)
def test_correction_at_class_readback_asks_the_class_again(t):
    e, sid = _engine_at("CONFIRM_CLASS")
    r = e.turn(sid, t)
    x = e.sessions[sid]
    assert x.state == "ASK_CLASS" and x.vehicle_class is None and not x.class_confirmed, (t, r["say"])


@pytest.mark.parametrize("state", ["CONFIRM_CLASS", "CONFIRM_READING"])
@pytest.mark.parametrize("t", FILLER + ["ok?"])
def test_filler_keeps_the_pending_value(state, t):
    e, sid = _engine_at(state)
    before = _snapshot(e, sid)
    e.turn(sid, t)
    assert _snapshot(e, sid) == before, t


def test_wrong_is_a_no_like_galat():
    from app.engine import is_no
    assert is_no("wrong") and is_no("galat")


# ---- 3. the read-back re-ask never repeats an earlier lead (refusal, out-of-scope, class-first) ---------------
REASK = "Main samjha nahi. Sirf haan ya nahi bolo. "


@pytest.mark.parametrize("before", ["controller ka voltage kitna hai?", "aaj mausam kaisa hai",
                                    "charger kitna hona chahiye?", "phir se bolo"])
def test_reading_reask_is_the_lead_and_the_readback_only(before):
    e, sid = _engine_at("CONFIRM_READING")
    first = e.turn(sid, before)
    assert first["say"].endswith("Aapne 56.2 volt bola. Sahi hai?"), first["say"]
    r = e.turn(sid, "hmm")
    assert r["say"] == REASK + "Aapne 56.2 volt bola. Sahi hai?", r["say"]


@pytest.mark.parametrize("before", ["controller ka voltage kitna hai?", "aaj mausam kaisa hai",
                                    "charger kitna hona chahiye?"])
def test_class_reask_is_the_lead_and_the_readback_only(before):
    e, sid = _engine_at("CONFIRM_CLASS")
    first = e.turn(sid, before)
    assert first["say"].endswith("Aapne 48 volt scooter bola. Sahi hai?"), first["say"]
    r = e.turn(sid, "hmm")
    assert r["say"] == REASK + "Aapne 48 volt scooter bola. Sahi hai?", r["say"]
