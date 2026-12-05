"""Durable, restart-safe local replay evidence."""

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class EvidenceStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "events").mkdir(exist_ok=True)
        (self.root / "snapshots").mkdir(exist_ok=True)
        (self.root / "queue").mkdir(exist_ok=True)
        self.lock = threading.RLock()

    def write_json(self, path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    def append(self, name, record):
        with self.lock:
            with (self.root / name).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())

    def event_path(self, session_id, event_id):
        key = hashlib.sha256(f"{session_id}\0{event_id}".encode()).hexdigest()
        return self.root / "events" / f"{key}.json"

    def event(self, session_id, event_id):
        path = self.event_path(session_id, event_id)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def put_event(self, session_id, event_id, record):
        with self.lock:
            self.write_json(self.event_path(session_id, event_id), record)

    def archive_snapshot(self, session_id, event_id, response):
        key = hashlib.sha256(f"{session_id}\0{event_id}".encode()).hexdigest()[:16]
        path = self.root / "snapshots" / f"{key}-{uuid.uuid4().hex}.json"
        self.write_json(path, response)
        return str(path)

    def queue_evidence(self, payload):
        path = self.root / "queue" / f"{payload['evidence_id']}.json"
        self.write_json(path, {"payload": payload, "receipt": None, "attempt_no": 0})

    def pending_evidence(self):
        for path in sorted((self.root / "queue").glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["receipt"] is None:
                yield path, record

    def status(self):
        path = self.root / "status.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def put_status(self, **changes):
        with self.lock:
            status = self.status()
            status.update(changes)
            self.write_json(self.root / "status.json", status)
