"""Measured model promotion policy with an atomic serving pointer."""

import json
import os
from pathlib import Path

from src.model import load_model

MAX_BASELINE_BRIER_GAP = 0.005


def quality_gate(manifest):
    test_brier = manifest["metrics"]["test"]["brier"]
    baseline_brier = manifest["metrics"]["baseline_test"]["brier"]
    passed = test_brier <= baseline_brier + MAX_BASELINE_BRIER_GAP
    return {
        "passed": passed,
        "test_brier": test_brier,
        "baseline_brier": baseline_brier,
        "max_baseline_brier_gap": MAX_BASELINE_BRIER_GAP,
        "reason": "within baseline tolerance" if passed else "candidate Brier exceeds baseline tolerance",
    }


def promote_candidate(manifest_path, serving_path):
    manifest_path = Path(manifest_path)
    serving_path = Path(serving_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    gate = quality_gate(manifest)
    if not gate["passed"]:
        return gate
    load_model(manifest["model_path"], manifest["model_sha256"])
    serving_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = serving_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, serving_path)
    return gate
