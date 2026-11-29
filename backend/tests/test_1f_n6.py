"""REVIEW_1F N6: a cached old app.js or style.css must not mix with a new index.html.

index.html loads both with a version suffix, and index.html itself is sent with no-cache, so a
browser always re-checks it and picks up a new suffix (bump ASSET_VERSION when either file changes).
"""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

INDEX = (Path(__file__).resolve().parents[2] / "frontend" / "index.html").read_text(encoding="utf-8")


def test_n6_index_loads_versioned_assets():
    for name in ("app.js", "style.css"):
        assert re.search(rf'"/static/{re.escape(name)}\?v=[\w.-]+"', INDEX), f"{name} has no ?v= suffix"
        assert f'"/static/{name}"' not in INDEX, f"an unversioned {name} reference is left"


def test_n6_versioned_assets_are_served():
    client = TestClient(app)
    for url in re.findall(r'"(/static/(?:app\.js|style\.css)\?v=[\w.-]+)"', INDEX):
        assert client.get(url).status_code == 200, url


def test_n6_index_is_not_cached():
    res = TestClient(app).get("/")
    assert res.status_code == 200
    assert "no-cache" in res.headers.get("cache-control", "")
