"""Session cap: the in-memory store keeps at most MAX_SESSIONS, evicting the least recently used."""
from app.engine import MAX_SESSIONS, Engine


def test_oldest_session_evicted_past_cap():
    e = Engine()
    first = e.new_session().id
    for _ in range(MAX_SESSIONS):
        e.new_session()
    assert first not in e.sessions and len(e.sessions) == MAX_SESSIONS


def test_turn_and_voice_reset_mark_session_recently_used():
    e = Engine()
    a, b = e.new_session().id, e.new_session().id
    e.turn(a, "48 volt scooter charge nahi ho raha")
    assert list(e.sessions)[-1] == a
    e.turn(b, "new job")
    assert list(e.sessions)[-1] == b
