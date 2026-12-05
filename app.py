"""NVDA market-intelligence inspection API and replay listener."""

import json
import os
import hmac
import ipaddress
import socket
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

from src.agent import MarketClient, ReplayAgent
from src.model import load_model
from src.store import EvidenceStore


@dataclass
class Config:
    roll_no: str
    data_mode: str
    dataset_path: str
    market_api_url: str
    market_api_token: str
    session_id: str
    poll_seconds: float
    bars_limit: int
    evidence_path: str
    model_manifest_path: str

    @classmethod
    def from_env(cls):
        config = cls(
            roll_no=os.getenv("ROLL_NO", "UNSET"),
            data_mode=os.getenv("DATA_MODE", "offline"),
            dataset_path=os.getenv("DATASET_PATH", "data/nvda.csv"),
            market_api_url=os.getenv("MARKET_API_URL", ""),
            market_api_token=os.getenv("MARKET_API_TOKEN", ""),
            session_id=os.getenv("SESSION_ID", ""),
            poll_seconds=float(os.getenv("POLL_SECONDS", "5")),
            bars_limit=int(os.getenv("BARS_LIMIT", "750")),
            evidence_path=os.getenv("EVIDENCE_PATH", "evidence/runtime"),
            model_manifest_path=os.getenv("MODEL_MANIFEST_PATH", "evidence/model-manifest.json"),
        )
        if config.data_mode not in ("offline", "replay"):
            raise ValueError("DATA_MODE must be offline or replay")
        if config.data_mode == "replay" and any(not value or value == "UNSET" for value in (config.roll_no, config.market_api_url, config.market_api_token, config.session_id)):
            raise ValueError("replay requires ROLL_NO, MARKET_API_URL, MARKET_API_TOKEN and SESSION_ID")
        if config.poll_seconds <= 0 or not 1 <= config.bars_limit <= 1500:
            raise ValueError("invalid poll interval or BARS_LIMIT")
        return config


class Metrics:
    def __init__(self):
        self.predictions = Counter("nvda_predictions_total", "Accepted predictions by decision status", ["status"])
        self.validation_failures = Counter("nvda_data_validation_failures_total", "Invalid market snapshots")
        self.drift = Gauge("nvda_drift_detected", "Latest valid drift decision")
        self.retrains = Counter("nvda_model_retrains_total", "Completed retraining attempts", ["outcome"])
        self.latency = Histogram("nvda_prediction_latency_seconds", "Event processing duration excluding polling")
        self.submission_failures = Counter("nvda_submission_failures_total", "Failed prediction submission attempts")
        for status in ("PREDICTED", "ABSTAINED"):
            self.predictions.labels(status=status)
        for outcome in ("promoted", "rejected", "failed"):
            self.retrains.labels(outcome=outcome)


config = Config.from_env()
metrics = Metrics()
store = EvidenceStore(config.evidence_path)
agent = None
agent_lock = threading.Lock()


class ConnectionInput(BaseModel):
    setup_key: str
    market_api_url: str
    market_api_token: str
    session_id: str


def validate_connection_url(value):
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Use a public HTTPS base URL without credentials or query parameters")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443)
    except (OSError, ValueError) as exc:
        raise ValueError("The instructor host could not be resolved") from exc
    if not addresses or any(not ipaddress.ip_address(address[4][0]).is_global for address in addresses):
        raise ValueError("The instructor host must be publicly reachable from AWS")
    return value.rstrip("/")


def start_replay():
    global agent
    with agent_lock:
        if agent is not None:
            return
        agent = ReplayAgent(config, metrics)
        threading.Thread(target=agent.run, name="market-replay", daemon=True).start()


@asynccontextmanager
async def lifespan(_app):
    global agent, config
    saved_connection = store.root / "connection.json"
    if config.data_mode == "offline" and len(os.getenv("APP_SETUP_KEY", "")) >= 16 and saved_connection.exists():
        connection = json.loads(saved_connection.read_text(encoding="utf-8"))
        config = replace(config, data_mode="replay", **connection)
    if config.data_mode == "replay":
        start_replay()
    yield
    if agent is not None:
        agent.stop()
        agent = None


app = FastAPI(title="NVDA Market Intelligence", lifespan=lifespan)


@app.get("/", include_in_schema=False)
def home():
    return HTMLResponse(Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/connect", response_class=HTMLResponse, include_in_schema=False)
def connection_page():
    if len(os.getenv("APP_SETUP_KEY", "")) < 16 or config.data_mode != "offline":
        raise HTTPException(status_code=404)
    return HTMLResponse(Path(__file__).with_name("connect.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.post("/connect", include_in_schema=False)
def connect_instructor(values: ConnectionInput):
    global config
    setup_key = os.getenv("APP_SETUP_KEY", "")
    if len(setup_key) < 16 or config.data_mode != "offline":
        raise HTTPException(status_code=404)
    if not hmac.compare_digest(values.setup_key, setup_key):
        raise HTTPException(status_code=403, detail="Invalid setup key")
    if not values.market_api_token.strip() or not values.session_id.strip():
        raise HTTPException(status_code=422, detail="Token and session ID are required")
    try:
        url = validate_connection_url(values.market_api_url.strip())
        probe = MarketClient(url, values.market_api_token)
        try:
            session = probe.get("/v1/session")
        finally:
            probe.client.close()
    except (ValueError, OSError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=422, detail="Could not verify the instructor HTTPS API") from exc
    if not isinstance(session, dict) or session.get("session_id") != values.session_id or session.get("symbol") != "NVDA" or session.get("mode") != "REPLAY":
        raise HTTPException(status_code=422, detail="Session ID, symbol, or mode did not match")
    connection = {"market_api_url": url, "market_api_token": values.market_api_token, "session_id": values.session_id}
    with agent_lock:
        if config.data_mode != "offline":
            raise HTTPException(status_code=409, detail="Replay is already configured")
        saved_connection = store.root / "connection.json"
        store.write_json(saved_connection, connection)
        saved_connection.chmod(0o600)
        config = replace(config, data_mode="replay", **connection)
    start_replay()
    return {"message": "Connection verified. Replay listener started."}


@app.get("/health")
def health():
    return {"status": "ok", "roll_no": config.roll_no}


@app.get("/ready")
def ready(response: Response):
    try:
        manifest = json.loads(Path(config.model_manifest_path).read_text(encoding="utf-8"))
        load_model(manifest["model_path"], manifest["model_sha256"])
        return {"ready": True, "model_version": manifest["model_version"]}
    except (OSError, ValueError, KeyError):
        response.status_code = 503
        return {"ready": False, "model_version": None}


@app.get("/prediction/latest")
def latest_prediction():
    event_id = store.status().get("latest_prediction_event_id")
    if event_id:
        record = store.event(config.session_id, event_id)
        if record:
            return record["payload"]
    raise HTTPException(status_code=404, detail="No attempted prediction")


@app.get("/agent/status")
def agent_status():
    current = store.status()
    manifest_path = Path(config.model_manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    return {
        "roll_no": config.roll_no,
        "mode": config.data_mode,
        "last_event_id": current.get("last_event_id"),
        "state": current.get("state", "OFFLINE" if config.data_mode == "offline" else "WAITING"),
        "last_action": current.get("last_action"),
        "model_version": manifest.get("model_version"),
        "trained_through": manifest.get("trained_through"),
        "test_brier": manifest.get("metrics", {}).get("test", {}).get("brier"),
        "drift_detected": current.get("drift_detected"),
        "last_receipt_id": current.get("last_receipt_id"),
    }


@app.get("/metrics")
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    provider = TracerProvider(resource=Resource.create({"service.name": "nvda-api"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
