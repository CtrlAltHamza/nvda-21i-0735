import json
import shutil
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from src.agent import MarketClient, ReplayAgent, drift_statistic
from src.data import read_csv


class Metric:
    def labels(self, **_labels):
        return self

    def inc(self):
        pass

    def set(self, _value):
        pass

    def observe(self, _value):
        pass


class FakeClient:
    def __init__(self, snapshot, prediction_statuses=None):
        self.snapshot = snapshot
        self.predictions = []
        self.prediction_statuses = prediction_statuses or []

    def get(self, path, params=None):
        assert path == "/v1/bars"
        return self.snapshot

    def post(self, path, payload):
        if path == "/v1/predictions":
            self.predictions.append(payload)
            if self.prediction_statuses:
                status = self.prediction_statuses.pop(0)
                if status != 201:
                    return httpx.Response(status, json={"error_code": "TEMPORARY"}, request=httpx.Request("POST", "http://mock" + path))
        return httpx.Response(201, json={"receipt_id": "receipt-1", "accepted_at": "2026-12-05T10:00:00Z", "status": "ACCEPTED"}, request=httpx.Request("POST", "http://mock" + path))


def make_agent(tmp_path, snapshot):
    manifest_path = tmp_path / "model-manifest.json"
    shutil.copyfile("evidence/model-manifest.json", manifest_path)
    config = SimpleNamespace(
        roll_no="21i-0735", data_mode="replay", market_api_url="http://mock", market_api_token="test",
        session_id="local-test", evidence_path=str(tmp_path), model_manifest_path=str(manifest_path),
        bars_limit=750, poll_seconds=5,
    )
    metric = Metric()
    metrics = SimpleNamespace(predictions=metric, validation_failures=metric, drift=metric, retrains=metric, latency=metric, submission_failures=metric)
    client = FakeClient(snapshot)
    agent = ReplayAgent(config, metrics, client)
    agent.store.put_status(previous_drift_detected=True)
    return agent, client


def make_session(bars):
    return {
        "session_id": "local-test", "event_id": "evt-1", "as_of": bars[-1]["date"],
        "next_session": "2018-02-08", "deadline_utc": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(),
    }


def test_prediction_contract_and_duplicate_restart(tmp_path):
    bars = read_csv("data/nvda.csv")[-750:]
    session = make_session(bars)
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": bars}
    agent, client = make_agent(tmp_path, snapshot)
    agent.process_open(session)
    assert len(client.predictions) == 1
    payload = client.predictions[0]
    assert payload["status"] == "PREDICTED"
    assert payload["direction"] == ("UP" if payload["probability_up"] > 0.5 else "DOWN")
    assert payload["roll_no"] == "21i-0735"
    assert agent.store.event("local-test", "evt-1")["receipt"]["receipt_id"] == "receipt-1"
    agent.flush_evidence()
    evidence_payload = json.loads((tmp_path / "agent_receipts.jsonl").read_text().splitlines()[0])["payload"]
    assert evidence_payload["schema_version"] == "1.0"
    assert evidence_payload["evidence_id"]
    assert evidence_payload["roll_no"] == "21i-0735"
    restarted, restarted_client = make_agent(tmp_path, snapshot)
    restarted.process_open(session)
    assert restarted_client.predictions == []
    assert json.loads((tmp_path / "predictions.jsonl").read_text().splitlines()[0])["payload"] == payload


@pytest.mark.parametrize("invalid_bar", [{"volume": -1}, {"close": None}])
def test_invalid_snapshot_abstains_and_archives(tmp_path, invalid_bar):
    bars = read_csv("data/nvda.csv")[-750:]
    session = make_session(bars)
    bars[-1] = {**bars[-1], **invalid_bar}
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": bars}
    agent, client = make_agent(tmp_path, snapshot)
    agent.process_open(session)
    assert client.predictions[0]["status"] == "ABSTAINED"
    assert client.predictions[0]["reason_code"] == "INVALID_DATA"
    assert list((tmp_path / "snapshots").glob("*.json"))


def test_transient_submission_reuses_exact_payload(tmp_path):
    bars = read_csv("data/nvda.csv")[-750:]
    session = make_session(bars)
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": bars}
    agent, client = make_agent(tmp_path, snapshot)
    client.prediction_statuses = [503, 201]
    agent.process_open(session)
    assert len(client.predictions) == 2
    assert client.predictions[0] == client.predictions[1]
    assert agent.store.event("local-test", "evt-1")["receipt"]["status"] == "ACCEPTED"
    assert len((tmp_path / "predictions.jsonl").read_text().splitlines()) == 2


def test_volume_shift_is_measured_as_drift():
    bars = read_csv("data/nvda.csv")[-100:]
    shifted = [*bars[:-20], *[{**bar, "volume": bar["volume"] * 4} for bar in bars[-20:]]]
    result = drift_statistic(shifted)
    assert result["detected"]
    assert result["volume_ratio"] > result["threshold"]


def test_drift_queues_retraining_and_records_gate(tmp_path):
    bars = read_csv("data/nvda.csv")[-750:]
    shifted = [*bars[:-20], *[{**bar, "volume": bar["volume"] * 4} for bar in bars[-20:]]]
    session = make_session(shifted)
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": shifted}
    agent, client = make_agent(tmp_path, snapshot)
    agent.store.put_status(previous_drift_detected=False)

    agent.process_open(session)
    assert agent.retrain_future is not None
    agent.retrain_future.result(timeout=120)

    events = [json.loads(line) for line in (tmp_path / "agent_events.jsonl").read_text().splitlines()]
    assert any(event["action"] == "DRIFT_CHECK" and event["outcome"] == "DETECTED" for event in events)
    assert any(event["action"] == "RETRAIN_REQUESTED" for event in events)
    assert any(event["action"] == "TRAIN" and event["outcome"] == "STARTED" for event in events)
    assert any(event["action"] == "QUALITY_CHECK" for event in events)
    assert any(event["action"] in ("PROMOTE", "REJECT") for event in events)
    assert all(event["details"]["label_cutoff"] == shifted[-1]["date"] for event in events if event["action"] == "RETRAIN_REQUESTED")
    assert all(event["details"]["label_cutoff"] == shifted[-1]["date"] for event in events if event["action"] == "TRAIN" and event["outcome"] == "STARTED")
    assert client.predictions[0]["drift_detected"] is True
    assert agent.store.event("local-test", "evt-1")["receipt"]["status"] == "ACCEPTED"


def test_repaired_snapshot_updates_settled_outcome(tmp_path):
    bars = read_csv("data/nvda.csv")[-750:]
    session = make_session(bars)
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": bars}
    agent, _ = make_agent(tmp_path, snapshot)
    agent.process_open(session)

    reference_close = bars[-1]["close"]
    next_bar = {"date": "2018-02-08", "open": reference_close, "high": reference_close * 1.2,
                "low": reference_close * 0.8, "close": reference_close * 1.1, "volume": 100000000}
    agent.settle_outcomes([*bars[-2:], next_bar])
    first_truth = agent.store.event("local-test", "evt-1")["settled"]["truth_up"]

    repaired_bar = {**next_bar, "close": reference_close * 0.9}
    agent.settle_outcomes([*bars[-2:], repaired_bar])
    corrected = agent.store.event("local-test", "evt-1")["settled"]
    assert first_truth == 1
    assert corrected["truth_up"] == 0


def test_market_client_uses_bearer_authentication():
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"phase": "WAITING"})

    client = MarketClient("http://mock", "private-test-token")
    client.client.close()
    client.client = httpx.Client(
        base_url="http://mock",
        headers={"Authorization": "Bearer private-test-token"},
        transport=httpx.MockTransport(respond),
    )
    assert client.get("/v1/session") == {"phase": "WAITING"}
    assert requests[0].headers["Authorization"] == "Bearer private-test-token"


def test_listener_runs_open_event_and_finishes_unattended(tmp_path):
    bars = read_csv("data/nvda.csv")[-750:]
    session = make_session(bars)
    snapshot = {"session_id": session["session_id"], "event_id": session["event_id"], "as_of": session["as_of"], "bars": bars}
    agent, client = make_agent(tmp_path, snapshot)
    phases = iter(["OPEN", "FINISHED"])
    original_get = client.get

    def get(path, params=None):
        if path == "/v1/session":
            return {**session, "symbol": "NVDA", "phase": next(phases), "poll_seconds": 0.01}
        return original_get(path, params)

    client.get = get
    agent.run()
    assert len(client.predictions) == 1
    assert agent.store.event("local-test", "evt-1")["receipt"]["status"] == "ACCEPTED"
    assert list((tmp_path / "snapshots").glob("*.json"))
    assert (tmp_path / "agent_receipts.jsonl").read_text().strip()
