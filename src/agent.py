"""Autonomous replay listener and instructor-contract client."""

import csv
import json
import logging
import math
import os
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from src.data import FIELDS, validate_bars
from src.lifecycle import promote_candidate
from src.model import canonical_hash, load_model, predict_probability
from src.store import EvidenceStore, utc_now

LOG = logging.getLogger(__name__)
DRIFT_WINDOW = 20
DRIFT_REFERENCE = 60
DRIFT_RATIO_THRESHOLD = 1.6
MIN_RETRAIN_ROWS = 120
PERFORMANCE_WINDOW = 10
PERFORMANCE_BRIER_THRESHOLD = 0.35


class MarketClient:
    def __init__(self, base_url, token):
        self.client = httpx.Client(base_url=base_url.rstrip("/"), headers={"Authorization": f"Bearer {token}"}, timeout=5)

    def get(self, path, params=None):
        response = self.client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    def post(self, path, payload):
        return self.client.post(path, json=payload)


def parse_deadline(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def drift_statistic(bars):
    if len(bars) < DRIFT_REFERENCE + DRIFT_WINDOW + 1:
        return {"statistic": 0.0, "threshold": DRIFT_RATIO_THRESHOLD, "window": DRIFT_WINDOW, "reference": DRIFT_REFERENCE, "detected": False, "insufficient_history": True}
    returns = [abs(math.log(bars[i]["close"] / bars[i - 1]["close"])) for i in range(1, len(bars))]
    recent = sum(returns[-DRIFT_WINDOW:]) / DRIFT_WINDOW
    reference = sum(returns[-DRIFT_REFERENCE - DRIFT_WINDOW:-DRIFT_WINDOW]) / DRIFT_REFERENCE
    return_ratio = recent / max(reference, 1e-9)
    recent_volume = sum(bar["volume"] for bar in bars[-DRIFT_WINDOW:]) / DRIFT_WINDOW
    reference_volume = sum(bar["volume"] for bar in bars[-DRIFT_REFERENCE - DRIFT_WINDOW:-DRIFT_WINDOW]) / DRIFT_REFERENCE
    volume_ratio = max((recent_volume + 1) / (reference_volume + 1), (reference_volume + 1) / (recent_volume + 1))
    statistic = max(return_ratio, volume_ratio)
    return {"statistic": statistic, "return_ratio": return_ratio, "volume_ratio": volume_ratio, "threshold": DRIFT_RATIO_THRESHOLD, "window": DRIFT_WINDOW, "reference": DRIFT_REFERENCE, "detected": statistic > DRIFT_RATIO_THRESHOLD, "insufficient_history": False}


class ReplayAgent:
    def __init__(self, config, metrics, client=None):
        self.config = config
        self.metrics = metrics
        self.client = client or MarketClient(config.market_api_url, config.market_api_token)
        self.store = EvidenceStore(config.evidence_path)
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="retrain")
        self.retrain_future = None
        self.evidence_retry_at = 0.0
        self.evidence_deadline = None
        self.finished_snapshot_saved = False
        self.model = None
        self.manifest = None
        self.reload_model()

    def reload_model(self):
        path = Path(self.config.model_manifest_path)
        if path.exists():
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
                model = load_model(manifest["model_path"], manifest["model_sha256"])
            except (OSError, ValueError, KeyError) as exc:
                LOG.error("Serving model could not be loaded: %s", exc)
                return
            self.model, self.manifest = model, manifest
            self.store.put_status(model_version=manifest["model_version"])

    def emit(self, session_id, event_id, action, outcome, details):
        record = {"timestamp_utc": utc_now(), "roll_no": self.config.roll_no, "session_id": session_id, "event_id": event_id, "action": action, "outcome": outcome, "model_version": self.manifest["model_version"] if self.manifest else None, "details": details}
        self.store.append("agent_events.jsonl", record)
        self.store.put_status(last_event_id=event_id, last_action=action, state=outcome)
        if self.config.data_mode == "replay":
            evidence_id = uuid.uuid4().hex
            payload = {"schema_version": "1.0", **record, "evidence_id": evidence_id}
            self.store.queue_evidence(payload)
            record["evidence_id"] = evidence_id
        return record

    def flush_evidence(self):
        if time.monotonic() < self.evidence_retry_at:
            return
        for path, record in self.store.pending_evidence():
            payload = record["payload"]
            try:
                response = self.client.post("/v1/agent-events", payload)
                status = response.status_code
                receipt = response.json() if status in (200, 201) else None
                error = None if receipt else f"HTTP {status}"
            except (httpx.HTTPError, ValueError) as exc:
                status, receipt, error = None, None, str(exc)
            self.store.append("agent_receipts.jsonl", {"payload": payload, "http_status": status, "receipt": receipt, "timestamp_utc": utc_now(), "error": error})
            record["attempt_no"] += 1
            record["receipt"] = receipt
            if status in (401, 403, 409, 413, 422):
                record["terminal_error"] = error
                record["receipt"] = {"status": "REJECTED", "error": error}
            self.store.write_json(path, record)
            if status in (429, 503) or status is None:
                retry_after = response.headers.get("Retry-After") if status in (429, 503) else None
                try:
                    delay = float(retry_after) if retry_after else 5.0
                except ValueError:
                    delay = 5.0
                self.evidence_retry_at = time.monotonic() + max(delay, 0.1)
                break

    def submit_pending(self, session, record):
        deadline = parse_deadline(session["deadline_utc"])
        event_id = session["event_id"]
        while datetime.now(timezone.utc) < deadline and not self.stop_event.is_set():
            if record.get("receipt"):
                return
            attempt_no = record.get("attempt_no", 0) + 1
            try:
                response = self.client.post("/v1/predictions", record["payload"])
                status = response.status_code
                receipt = response.json() if status in (200, 201) else None
                error = None if receipt else f"HTTP {status}"
                retry_after = response.headers.get("Retry-After")
            except (httpx.HTTPError, ValueError) as exc:
                status, receipt, error, retry_after = None, None, str(exc), None
            self.store.append("predictions.jsonl", {"timestamp_utc": utc_now(), "roll_no": self.config.roll_no, "session_id": session["session_id"], "event_id": event_id, "attempt_no": attempt_no, "payload": record["payload"], "http_status": status, "receipt": receipt, "error": error})
            record.update(attempt_no=attempt_no, receipt=receipt, last_error=error)
            self.store.put_event(session["session_id"], event_id, record)
            if receipt and receipt.get("status") == "ACCEPTED" and receipt.get("receipt_id"):
                self.metrics.predictions.labels(status=record["payload"]["status"]).inc()
                self.store.put_status(last_receipt_id=receipt["receipt_id"])
                self.emit(session["session_id"], event_id, "SUBMIT", "ACCEPTED", {"receipt_id": receipt["receipt_id"], "attempt_no": attempt_no})
                return
            if status in (401, 403, 409, 422):
                self.metrics.submission_failures.inc()
                self.emit(session["session_id"], event_id, "ERROR", "SUBMISSION_REJECTED", {"http_status": status, "attempt_no": attempt_no})
                return
            self.metrics.submission_failures.inc()
            remaining = (deadline - datetime.now(timezone.utc)).total_seconds()
            try:
                delay = float(retry_after) if retry_after else 1.0
            except ValueError:
                delay = 1.0
            self.stop_event.wait(min(max(delay, 0.1), max(remaining, 0)))
        if not record.get("receipt") and not record.get("deadline_reported"):
            record["deadline_reported"] = True
            self.store.put_event(session["session_id"], event_id, record)
            self.emit(session["session_id"], event_id, "ERROR", "DEADLINE_EXPIRED", {"attempt_no": record.get("attempt_no", 0)})

    def settle_outcomes(self, bars):
        closes = {bar["date"]: bar["close"] for bar in bars}
        for path in (self.store.root / "events").glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            payload = record["payload"]
            if not record.get("receipt") or payload["status"] != "PREDICTED":
                continue
            if payload["as_of"] not in closes or payload["target_date"] not in closes:
                continue
            truth = int(closes[payload["target_date"]] > closes[payload["as_of"]])
            settled = {"truth_up": truth, "brier": (payload["probability_up"] - truth) ** 2}
            if record.get("settled") != settled:
                record["settled"] = settled
                self.store.write_json(path, record)

    def performance_brier(self):
        settled = []
        for path in (self.store.root / "events").glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("settled"):
                settled.append((record["payload"]["as_of"], record["settled"]["brier"]))
        settled.sort()
        if len(settled) < PERFORMANCE_WINDOW:
            return None
        return sum(value for _, value in settled[-PERFORMANCE_WINDOW:]) / PERFORMANCE_WINDOW

    def retrain(self, session_id, event_id, bars, trigger_id):
        if len(bars) < MIN_RETRAIN_ROWS:
            self.emit(session_id, event_id, "TRAIN", "BLOCKED", {"reason": "insufficient labeled history", "rows": len(bars), "minimum": MIN_RETRAIN_ROWS, "trigger_evidence_id": trigger_id})
            self.store.put_status(retrain_pending=True)
            return
        self.store.put_status(retrain_pending=False)
        version = "nvda-r" + uuid.uuid4().hex[:10]
        data_path = self.store.root / f"{version}.csv"
        with data_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(bars)
        command = [sys.executable, "train.py", "--data", str(data_path), "--version", version, "--output", str(self.store.root)]
        self.emit(session_id, event_id, "TRAIN", "STARTED", {"version": version, "data_path": str(data_path), "trigger_evidence_id": trigger_id, "label_cutoff": bars[-1]["date"]})
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            self.metrics.retrains.labels(outcome="failed").inc()
            self.emit(session_id, event_id, "TRAIN", "FAILED", {"version": version, "reason": "training timeout"})
            return
        if result.returncode:
            self.metrics.retrains.labels(outcome="failed").inc()
            self.emit(session_id, event_id, "TRAIN", "FAILED", {"version": version, "returncode": result.returncode, "stderr_tail": result.stderr[-1000:]})
            return
        candidate_path = self.store.root / f"{version}-manifest.json"
        manifest = json.loads(candidate_path.read_text(encoding="utf-8"))
        gate = promote_candidate(candidate_path, self.config.model_manifest_path)
        self.emit(session_id, event_id, "QUALITY_CHECK", "PASSED" if gate["passed"] else "FAILED", {"version": version, **gate})
        if gate["passed"]:
            previous = self.manifest["model_version"] if self.manifest else None
            self.reload_model()
            self.metrics.retrains.labels(outcome="promoted").inc()
            self.emit(session_id, event_id, "PROMOTE", "SERVING", {"previous": previous, "new": version, "model_sha256": manifest["model_sha256"]})
        else:
            self.metrics.retrains.labels(outcome="rejected").inc()
            self.emit(session_id, event_id, "REJECT", "INCUMBENT_RETAINED", {"candidate": version, "serving": self.manifest["model_version"] if self.manifest else None, **gate})

    def process_open(self, session):
        session_id, event_id = session["session_id"], session["event_id"]
        existing = self.store.event(session_id, event_id)
        if existing:
            self.submit_pending(session, existing)
            return
        started = time.monotonic()
        snapshot = self.client.get("/v1/bars", {"limit": self.config.bars_limit})
        snapshot_path = self.store.archive_snapshot(session_id, event_id, snapshot)
        self.emit(session_id, event_id, "FETCH", "RECEIVED", {"snapshot_path": snapshot_path})
        if any(snapshot.get(key) != session.get(key) for key in ("session_id", "event_id", "as_of")):
            self.emit(session_id, event_id, "ERROR", "EVENT_CHANGED", {"snapshot_path": snapshot_path})
            return
        raw_bars = snapshot.get("bars", [])
        try:
            data_sha256 = canonical_hash(raw_bars)
        except (TypeError, ValueError, KeyError):
            data_sha256 = None
        try:
            bars = validate_bars(raw_bars)
            if bars[-1]["date"] != session["as_of"]:
                raise ValueError("latest bar does not match as_of")
            self.emit(session_id, event_id, "VALIDATE", "PASSED", {"rows": len(bars), "data_sha256": data_sha256})
            self.settle_outcomes(bars)
            drift = drift_statistic(bars)
            performance_brier = self.performance_brier()
            drift["performance_brier"] = performance_brier
            drift["performance_window"] = PERFORMANCE_WINDOW
            drift["performance_threshold"] = PERFORMANCE_BRIER_THRESHOLD
            drift["detected"] = drift["detected"] or (performance_brier is not None and performance_brier > PERFORMANCE_BRIER_THRESHOLD)
            self.metrics.drift.set(int(drift["detected"]))
            self.store.put_status(drift_detected=drift["detected"])
            drift_event = self.emit(session_id, event_id, "DRIFT_CHECK", "DETECTED" if drift["detected"] else "CLEAR", drift)
            previous_status = self.store.status()
            drift_alert = (drift["detected"] and not previous_status.get("previous_drift_detected", False)) or previous_status.get("retrain_pending", False)
            self.store.put_status(previous_drift_detected=drift["detected"])
            if self.model is None:
                raise RuntimeError("model unavailable")
            if self.manifest["trained_through"] > session["as_of"]:
                raise RuntimeError("serving model was trained after this event")
            if len(bars) < 21:
                raise ValueError("insufficient feature history")
            probability = predict_probability(self.model, bars)
            status, direction, reason = "PREDICTED", "UP" if probability > 0.5 else "DOWN", "OK"
        except ValueError as exc:
            reason = "INSUFFICIENT_DATA" if str(exc) == "insufficient feature history" else "INVALID_DATA"
            if reason == "INVALID_DATA":
                self.metrics.validation_failures.inc()
            self.emit(session_id, event_id, "VALIDATE", "FAILED", {"reason": str(exc), "snapshot_path": snapshot_path})
            bars, drift_alert = None, False
            self.metrics.drift.set(0)
            self.store.put_status(drift_detected=False)
            status, direction, probability = "ABSTAINED", None, None
        except RuntimeError as exc:
            status, direction, probability, reason = "ABSTAINED", None, None, "MODEL_UNAVAILABLE"
            self.emit(session_id, event_id, "ERROR", "MODEL_UNAVAILABLE", {"reason": str(exc)})
        manifest = self.manifest
        payload = {
            "schema_version": "1.0", "roll_no": self.config.roll_no, "session_id": session_id,
            "event_id": event_id, "symbol": "NVDA", "as_of": session["as_of"],
            "target_date": session["next_session"], "status": status, "direction": direction,
            "probability_up": probability, "model_version": manifest["model_version"] if manifest else None,
            "model_sha256": manifest["model_sha256"] if manifest else None,
            "trained_through": manifest["trained_through"] if manifest else None,
            "data_sha256": data_sha256, "drift_detected": bool(self.store.status().get("drift_detected", False)),
            "reason_code": reason,
        }
        self.store.put_event(session_id, event_id, {"payload": payload, "receipt": None, "attempt_no": 0, "snapshot_path": snapshot_path})
        self.store.put_status(latest_prediction_event_id=event_id)
        self.emit(session_id, event_id, "PREDICT" if status == "PREDICTED" else "ABSTAIN", status, {"reason_code": reason, "data_sha256": data_sha256})
        self.submit_pending(session, self.store.event(session_id, event_id))
        self.metrics.latency.observe(time.monotonic() - started)
        if drift_alert and bars is not None:
            trigger_id = drift_event["evidence_id"]
            self.emit(session_id, event_id, "RETRAIN_REQUESTED", "QUEUED", {"trigger_evidence_id": trigger_id, "data_sha256": data_sha256, "label_cutoff": bars[-1]["date"]})
            if self.retrain_future is None or self.retrain_future.done():
                self.retrain_future = self.executor.submit(self.retrain, session_id, event_id, bars, trigger_id)
            else:
                self.store.put_status(retrain_pending=True)

    def run(self):
        while not self.stop_event.is_set():
            delay = self.config.poll_seconds
            try:
                session = self.client.get("/v1/session")
                if session.get("session_id") != self.config.session_id or session.get("symbol") != "NVDA":
                    raise ValueError("unexpected session identity or symbol")
                phase = session.get("phase")
                delay = max(float(session.get("poll_seconds") or delay), 0.1)
                if phase == "OPEN":
                    self.process_open(session)
                elif phase == "FINISHED" and not self.finished_snapshot_saved:
                    snapshot = self.client.get("/v1/bars", {"limit": self.config.bars_limit})
                    self.store.archive_snapshot(session["session_id"], "finished", snapshot)
                    try:
                        self.settle_outcomes(validate_bars(snapshot["bars"]))
                    except ValueError:
                        pass
                    self.finished_snapshot_saved = True
                    self.evidence_deadline = parse_deadline(session["evidence_deadline_utc"]) if session.get("evidence_deadline_utc") else datetime.now(timezone.utc) + timedelta(minutes=10)
                self.flush_evidence()
                if phase == "FINISHED":
                    retrain_done = self.retrain_future is None or self.retrain_future.done()
                    if retrain_done and not list(self.store.pending_evidence()):
                        return
                    if self.evidence_deadline and datetime.now(timezone.utc) >= self.evidence_deadline:
                        LOG.warning("Evidence cutoff reached with pending deliveries")
                        return
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                LOG.warning("Replay poll failed: %s", exc)
            self.stop_event.wait(delay)

    def stop(self):
        self.stop_event.set()
        self.executor.shutdown(wait=False)
