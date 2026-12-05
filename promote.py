"""Evaluate a candidate and update the serving pointer when it passes."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from src.lifecycle import promote_candidate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    args = parser.parse_args()
    serving = Path("evidence/model-manifest.json")
    previous = json.loads(serving.read_text(encoding="utf-8"))["model_version"] if serving.exists() else None
    gate = promote_candidate(args.manifest, serving)
    candidate = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    outcome = "promoted" if gate["passed"] else "rejected"
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "candidate": candidate["model_version"],
        "previous_serving": previous,
        "serving": candidate["model_version"] if gate["passed"] else previous,
        "outcome": outcome,
        "gate": gate,
    }
    with Path("evidence/promotion.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record) + "\n")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
