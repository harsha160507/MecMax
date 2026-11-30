"""Phase T3 echo fix: a 1-2 token "haan" / "nahi" is an echo only from the tail of Mecmax's last prompt.

The mic opens after the TTS ends, so a late earpiece picks up the prompt's last words. A yes/no word in the middle
of a prompt (a safety instruction, a "haan ya nahi" re-ask, the old "Jab tak ye confirm nahi hota ..." line) is
never the mic hearing Mecmax: it is the mechanic's own answer.
"""
import pytest

from app.engine import ECHO_TAIL_TOKENS, Engine, is_echo

GLOVES = "Insulated gloves pehne hain?"
OLD_NOT_CONFIRMED = "Jab tak ye confirm nahi hota, main aage ke steps nahi bataunga. " + GLOVES


@pytest.mark.parametrize("heard", ["nahi", "haan", "Nahi.", "नहीं", "हाँ"])
@pytest.mark.parametrize("prompt", [OLD_NOT_CONFIRMED, "Main samjha nahi. Sirf haan ya nahi bolo. " + GLOVES,
                                    "Sirf haan ya nahi bolo. Aapne 56.2 volt bola. Sahi hai?",
                                    "हाँ या नहीं में जवाब दो। इंसुलेटेड ग्लव्स पहने हैं?"])
def test_mid_prompt_yes_no_is_not_an_echo(heard, prompt):
    assert not is_echo(heard, prompt)


@pytest.mark.parametrize("heard,prompt", [
    ("sahi hai", "Aapne 56.2 volt bola. Sahi hai?"),
    ("sahi", "Aapne 56.2 volt bola. Sahi hai?"),
    ("kiya hai", "Disconnect ke baad paanch minute wait kiya hai?"),
    ("kiya", "Disconnect ke baad paanch minute wait kiya hai?"),
    ("nahi", "Ye kaam abhi hua ya nahi?"),          # a yes/no word in the tail is still an echo
    ("5 minute", "Disconnect ke baad paanch minute wait kiya hai?"),  # no yes/no word: anywhere in the prompt
    ("ignition", "Pehle confirm karo: ignition key off hai?"),
])
def test_tail_and_non_yes_no_echoes_unchanged(heard, prompt):
    assert is_echo(heard, prompt)


def test_tail_window_is_small():
    assert ECHO_TAIL_TOKENS <= 3


def test_real_nahi_after_a_mid_prompt_no_word_reaches_the_checklist():
    e = Engine()
    s = e.new_session()
    e.turn(s.id, "48 volt scooter charge nahi le raha")
    e.sessions[s.id].record("said", text="Jab tak ye confirm nahi hota, main aage ke steps nahi bataunga. "
                                         "Pehle confirm karo: ignition key off hai?", spoken=None)
    n = len(e.sessions[s.id].log)
    e.turn(s.id, "nahi")
    log = e.sessions[s.id].log[n:]
    assert not any(x["kind"] == "echo_ignored" for x in log)
    assert any(x["kind"] == "safety_not_confirmed" for x in log)
