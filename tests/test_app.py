from fastapi.testclient import TestClient

from app import app


def test_health_readiness_and_metrics():
    client = TestClient(app)
    assert "NVDA Market Intelligence" in client.get("/").text
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/ready").json() == {"ready": True, "model_version": "nvda-v2"}
    assert client.get("/prediction/latest").status_code == 404
    assert client.get("/agent/status").json()["model_version"] == "nvda-v2"
    assert client.get("/agent/status").json()["mode"] == "offline"
    assert "nvda_predictions_total" in client.get("/metrics").text
