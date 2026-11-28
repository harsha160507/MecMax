"""Session cap: the in-memory store keeps at most MAX_SESSIONS, evicting the least recently used."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import main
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


# ---- 1C: fuller session cap coverage ------------------------------------------

def test_count_never_exceeds_cap_over_many_creations():
    e = Engine()
    for _ in range(3 * MAX_SESSIONS):
        e.new_session()
        assert len(e.sessions) <= MAX_SESSIONS
    assert len(e.sessions) == MAX_SESSIONS


def test_eviction_is_lru_not_creation_order():
    e = Engine()
    ids = [e.new_session().id for _ in range(MAX_SESSIONS)]
    oldest, second, third = ids[0], ids[1], ids[2]
    e.turn(oldest, "48 volt scooter charge nahi ho raha")  # oldest is now most recently used
    e.new_session()
    e.new_session()
    assert oldest in e.sessions
    assert second not in e.sessions and third not in e.sessions
    assert len(e.sessions) == MAX_SESSIONS


def test_reading_log_does_not_refresh_session(monkeypatch):
    fresh = Engine()
    monkeypatch.setattr(main, "engine", fresh)
    client = TestClient(main.app)
    ids = [client.post("/api/session").json()["session_id"] for _ in range(MAX_SESSIONS)]
    first = ids[0]
    assert client.get(f"/api/session/{first}/log").status_code == 200  # read only, no turn
    client.post("/api/session")
    assert first not in fresh.sessions
    assert ids[1] in fresh.sessions


def test_evicted_session_gives_404(monkeypatch):
    fresh = Engine()
    monkeypatch.setattr(main, "engine", fresh)
    client = TestClient(main.app)
    first = client.post("/api/session").json()["session_id"]
    for _ in range(MAX_SESSIONS):
        client.post("/api/session")
    r = client.post("/api/turn", json={"session_id": first, "text": "48 volt scooter charge nahi ho raha"})
    assert r.status_code == 404 and r.json()["detail"] == "unknown session"
    r = client.get(f"/api/session/{first}/log")
    assert r.status_code == 404 and r.json()["detail"] == "unknown session"


def test_voice_reset_keeps_id_and_count():
    e = Engine()
    a = e.new_session().id
    e.new_session()
    e.turn(a, "48 volt scooter charge nahi ho raha")
    before = len(e.sessions)
    e.turn(a, "naya job")
    assert len(e.sessions) == before
    assert a in e.sessions and e.sessions[a].id == a
    assert list(e.sessions)[-1] == a


def test_live_session_log_survives_others_up_to_cap():
    e = Engine()
    sid = e.new_session().id
    e.turn(sid, "48 volt scooter charge nahi ho raha")
    log_before = list(e.sessions[sid].log)
    assert log_before
    for _ in range(MAX_SESSIONS - 1):
        e.new_session()
    assert len(e.sessions) == MAX_SESSIONS
    assert sid in e.sessions
    assert e.sessions[sid].log == log_before


def test_dockerfile_runs_exactly_one_worker():
    dockerfile = Path(__file__).resolve().parents[2] / "Dockerfile"
    cmd_lines = [ln for ln in dockerfile.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("CMD")]
    assert len(cmd_lines) == 1
    args = re.findall(r'"([^"]*)"', cmd_lines[0])
    assert args and args[0] == "uvicorn"
    worker_idx = [i for i, a in enumerate(args) if a == "--workers" or a.startswith("--workers=")]
    assert len(worker_idx) == 1
    i = worker_idx[0]
    value = args[i].split("=", 1)[1] if "=" in args[i] else args[i + 1]
    assert value == "1"
    assert "-w" not in args
