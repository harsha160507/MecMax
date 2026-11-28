"""Keyless rule (official Round 2): the app starts and shows the main screen with no secret keys."""
import pytest
from fastapi.testclient import TestClient

from app.main import app


def _clear_key(monkeypatch, mode):
    if mode == "unset":
        monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    else:
        monkeypatch.setenv("SARVAM_API_KEY", "")  # empty string counts as no key


@pytest.mark.parametrize("mode", ["unset", "empty"])
def test_app_starts_keyless(monkeypatch, mode):
    _clear_key(monkeypatch, mode)
    client = TestClient(app)

    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Mecmax" in r.text

    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["speech_mode"] == "KEYLESS"
    assert "key not set" in body["mode_label"]
