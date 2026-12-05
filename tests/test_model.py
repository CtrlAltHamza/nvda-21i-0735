import numpy as np

from src.data import read_csv
from src.model import canonical_hash, features_at, fit_and_evaluate, predict_probability


def test_features_use_only_visible_history():
    bars = read_csv("data/nvda.csv")
    before = features_at(bars, 100)
    changed_future = [*bars]
    changed_future[101] = {**bars[101], "close": bars[101]["close"] * 1.01}
    assert features_at(changed_future, 100) == before


def test_target_is_next_trading_session_only():
    bars = read_csv("data/nvda.csv")
    from src.model import labeled_examples

    _, labels, dates = labeled_examples(bars[:125])
    assert dates[-1] == bars[123]["date"]
    assert labels[-1] == int(bars[124]["close"] > bars[123]["close"])


def test_model_outputs_probability():
    bars = read_csv("data/nvda.csv")
    model, metrics = fit_and_evaluate(bars[:250])
    probability = predict_probability(model, bars[:251])
    assert 0 <= probability <= 1
    assert np.isfinite(metrics["test"]["brier"])


def test_canonical_hash_is_key_order_independent():
    bar = {"date": "2025-03-06", "open": 120, "high": 124, "low": 119, "close": 123, "volume": 1}
    reversed_bar = dict(reversed(list(bar.items())))
    assert canonical_hash([bar]) == canonical_hash([reversed_bar])
