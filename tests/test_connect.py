from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient

import app as service
from src.store import EvidenceStore


class FakeMarketClient:
    def __init__(self, base_url, token):
        assert base_url == "https://instructor.example"
        assert token == "private-test-token"
        self.client = SimpleNamespace(close=lambda: None)

    def get(self, path):
        assert path == "/v1/session"
        return {"session_id": "session-1", "symbol": "NVDA", "mode": "REPLAY", "phase": "WAITING"}


class FakeAgent:
    def __init__(self, config, _metrics):
        self.config = config

    def run(self):
        pass

    def stop(self):
        pass


def test_connection_page_activates_replay_without_exposing_token(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SETUP_KEY", "private-setup-key")
    monkeypatch.setattr(service, "config", replace(service.config, data_mode="offline", evidence_path=str(tmp_path)))
    monkeypatch.setattr(service, "store", EvidenceStore(tmp_path))
    monkeypatch.setattr(service, "agent", None)
    monkeypatch.setattr(service, "MarketClient", FakeMarketClient)
    monkeypatch.setattr(service, "ReplayAgent", FakeAgent)
    monkeypatch.setattr(service, "validate_connection_url", lambda url: url)
    client = TestClient(service.app)

    assert "Connect instructor replay" in client.get("/connect").text
    payload = {"setup_key": "wrong", "market_api_url": "https://instructor.example",
               "market_api_token": "private-test-token", "session_id": "session-1"}
    assert client.post("/connect", json=payload).status_code == 403
    payload["setup_key"] = "private-setup-key"
    response = client.post("/connect", json=payload)
    assert response.status_code == 200
    assert "private-test-token" not in response.text
    assert service.config.data_mode == "replay"
    assert service.agent.config.session_id == "session-1"
    assert (tmp_path / "connection.json").exists()
    assert client.get("/connect").status_code == 404

    monkeypatch.setattr(service, "config", replace(service.config, data_mode="offline", market_api_url="", market_api_token="", session_id=""))
    monkeypatch.setattr(service, "agent", None)
    with TestClient(service.app):
        assert service.config.data_mode == "replay"
        assert service.agent.config.session_id == "session-1"


def test_connection_url_requires_public_https():
    for url in ("http://example.com", "https://127.0.0.1", "https://localhost"):
        try:
            service.validate_connection_url(url)
        except ValueError:
            continue
        raise AssertionError(f"Accepted unsafe URL: {url}")
