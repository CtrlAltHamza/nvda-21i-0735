from fastapi.testclient import TestClient

from app import app


def test_prediction_and_health():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/predict", json={"value": 10}).json() == {"prediction": 20}
    assert client.post("/predict", json={}).status_code == 422
    assert "predictions_total" in client.get("/metrics").text
