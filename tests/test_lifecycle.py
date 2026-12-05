import json

from src.lifecycle import promote_candidate, quality_gate


def test_rejection_keeps_serving_pointer(tmp_path):
    serving = tmp_path / "serving.json"
    serving.write_text('{"model_version":"stable"}', encoding="utf-8")
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps({"metrics": {"test": {"brier": 0.30}, "baseline_test": {"brier": 0.24}}}), encoding="utf-8")
    assert not promote_candidate(candidate, serving)["passed"]
    assert json.loads(serving.read_text(encoding="utf-8"))["model_version"] == "stable"


def test_quality_gate_accepts_measured_improvement():
    assert quality_gate({"metrics": {"test": {"brier": 0.24}, "baseline_test": {"brier": 0.25}}})["passed"]
