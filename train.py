"""Train and record a reproducible NVDA direction model."""

import argparse
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")

import mlflow

from src.data import read_csv
from src.model import FEATURES, fit_and_evaluate, save_model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/nvda.csv")
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", default="evidence")
    args = parser.parse_args()

    bars = read_csv(args.data)
    data_sha256 = hashlib.sha256(Path(args.data).read_bytes()).hexdigest()
    model, metrics = fit_and_evaluate(bars)
    output = Path(args.output)
    model_path = output / "models" / f"{args.version}.joblib"
    model_sha256 = save_model(model, model_path)
    tracking = (output / "mlruns").resolve()
    tracking.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(tracking.as_uri())
    mlflow.set_experiment("nvda-direction")
    with mlflow.start_run(run_name=args.version) as run:
        mlflow.log_params({"model": "standardized-logistic-regression", "features": ",".join(FEATURES), "data_sha256": data_sha256, "rows": len(bars), "trained_through": bars[-1]["date"]})
        for split in ("validation", "test", "baseline_test"):
            for name, value in metrics[split].items():
                if value is not None:
                    mlflow.log_metric(f"{split}_{name}", value)
        mlflow.log_artifact(str(model_path), artifact_path="model")
        run_id = run.info.run_id
    manifest = {
        "model_version": args.version,
        "model_path": str(model_path).replace("\\", "/"),
        "model_sha256": model_sha256,
        "trained_through": bars[-1]["date"],
        "data_sha256": data_sha256,
        "dvc_revision": hashlib.md5(Path(args.data).read_bytes()).hexdigest(),
        "mlflow_run_id": run_id,
        "metrics": metrics,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{args.version}-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
