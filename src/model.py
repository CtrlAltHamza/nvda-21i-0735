"""Causal NVDA features and chronological model evaluation."""

import hashlib
import json
import math
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.data import validate_bars

LOOKBACK = 20
MIN_TRAIN_ROWS = 120
FEATURES = ("return_1", "return_3", "return_5", "return_10", "intraday_return", "range_fraction", "volume_ratio_5")


def features_at(bars, index):
    if index < LOOKBACK:
        raise ValueError("insufficient feature history")
    current = bars[index]
    close = current["close"]
    volume_mean = sum(bar["volume"] for bar in bars[index - 5:index]) / 5
    return [close / bars[index - lag]["close"] - 1 for lag in (1, 3, 5, 10)] + [
        close / current["open"] - 1,
        (current["high"] - current["low"]) / close,
        math.log1p(current["volume"]) - math.log1p(volume_mean),
    ]


def labeled_examples(bars):
    bars = validate_bars(bars)
    if len(bars) < MIN_TRAIN_ROWS:
        raise ValueError("insufficient labeled history")
    x = [features_at(bars, index) for index in range(LOOKBACK, len(bars) - 1)]
    y = [int(bars[index + 1]["close"] > bars[index]["close"]) for index in range(LOOKBACK, len(bars) - 1)]
    dates = [bars[index]["date"] for index in range(LOOKBACK, len(bars) - 1)]
    return np.asarray(x), np.asarray(y), dates


def score(y_true, probabilities):
    predicted = (probabilities > 0.5).astype(int)
    return {
        "accuracy": float(accuracy_score(y_true, predicted)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predicted)) if len(set(y_true)) == 2 else None,
        "brier": float(brier_score_loss(y_true, probabilities)),
        "coverage": 1.0,
    }


def fit_and_evaluate(bars):
    x, y, dates = labeled_examples(bars)
    train_end = int(len(y) * 0.7)
    validation_end = int(len(y) * 0.85)
    if len(set(y[:train_end])) != 2:
        raise ValueError("training history must contain both directions")
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, random_state=42))
    model.fit(x[:train_end], y[:train_end])
    validation_probability = model.predict_proba(x[train_end:validation_end])[:, 1]
    test_probability = model.predict_proba(x[validation_end:])[:, 1]
    baseline_probability = np.full(len(y) - validation_end, float(np.clip(y[:validation_end].mean(), 0.05, 0.95)))
    metrics = {
        "validation": score(y[train_end:validation_end], validation_probability),
        "test": score(y[validation_end:], test_probability),
        "baseline_test": score(y[validation_end:], baseline_probability),
        "train_end": dates[train_end - 1],
        "validation_end": dates[validation_end - 1],
        "test_end": dates[-1],
        "test_count": int(len(test_probability)),
    }
    model.fit(x, y)
    return model, metrics


def predict_probability(model, bars):
    bars = validate_bars(bars)
    vector = np.asarray([features_at(bars, len(bars) - 1)])
    probability = float(model.predict_proba(vector)[0, 1])
    if not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("invalid model probability")
    return probability


def model_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_model(model, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return model_hash(path)


def load_model(path, expected_sha256):
    if model_hash(path) != expected_sha256:
        raise ValueError("model hash does not match manifest")
    return joblib.load(path)


def canonical_hash(bars):
    ordered = sorted(bars, key=lambda bar: bar["date"])
    encoded = json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
