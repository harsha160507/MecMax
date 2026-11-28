import json

from fastapi.testclient import TestClient

from app.main import app, engine

SAFETY = ["haan, key off hai", "haan MCB nikal diya", "haan gloves pehne hain", "haan 5 minute ho gaya"]


def test_job_log_has_fields_and_is_json_safe():
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    for line in ["48 volt scooter charge nahi ho raha", *SAFETY, "haan", "56.2 volt", "haan",
                 "aftermarket controller ka torque kitna hai?", "OL hai", "haan"]:
        c.post("/api/turn", json={"session_id": sid, "text": line})
    body = c.get(f"/api/session/{sid}/log").json()
    assert body["session_id"] == sid and body["vehicle_class"] == "48V"
    assert "self-declaration, not verification" in body["disclaimer"]
    kinds = [e["kind"] for e in body["log"]]
    assert kinds.count("safety_confirmed") == 4 and "refusal" in kinds
    assert all("t" in e for e in body["log"])
    assert body["trace"][0]["citation"] and "pass" in body["trace"][0]
    json.dumps(body, allow_nan=False)
    json.dumps(engine.sessions[sid].log, allow_nan=False)


def test_sop_wording_not_verification():
    c = TestClient(app)
    sid = c.post("/api/session").json()["session_id"]
    r = None
    for line in ["48 volt scooter charge nahi ho raha", *SAFETY]:
        r = c.post("/api/turn", json={"session_id": sid, "text": line}).json()
    assert "SOP checklist complete" in r["say"] and "verif" not in r["say"].lower()
