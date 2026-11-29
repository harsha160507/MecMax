"""Suite-wide guard: no test ever reaches Sarvam or any other network host.

Every test starts with no SARVAM_API_KEY / SARVAM_SPEAKER (tests that need a key set a fake one themselves),
and an un-patched `urllib.request.urlopen` or `OpenerDirector.open` fails the test instead of connecting.
"""
import urllib.request

import pytest


def _no_network(*a, **k):
    pytest.fail("un-patched urlopen called: a test tried to reach the network")


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_SPEAKER", raising=False)
    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _no_network)
    yield
