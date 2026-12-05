"""NVDA market-intelligence inspection API and replay listener."""

import json
import os
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from src.agent import ReplayAgent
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


@asynccontextmanager
async def lifespan(_app):
    global agent
    if config.data_mode == "replay":
        agent = ReplayAgent(config, metrics)
        worker = threading.Thread(target=agent.run, name="market-replay", daemon=True)
        worker.start()
    yield
    if agent is not None:
        agent.stop()


app = FastAPI(title="NVDA Market Intelligence", lifespan=lifespan)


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
    version = json.loads(manifest_path.read_text(encoding="utf-8"))["model_version"] if manifest_path.exists() else None
    return {
        "roll_no": config.roll_no,
        "last_event_id": current.get("last_event_id"),
        "state": current.get("state", "OFFLINE" if config.data_mode == "offline" else "WAITING"),
        "last_action": current.get("last_action"),
        "model_version": version,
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
