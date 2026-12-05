import pytest

from src.data import read_csv, validate_bar, validate_bars


def test_valid_sample():
    row = {"date": "2025-03-06", "open": 120, "high": 124, "low": 119, "close": 123, "volume": 210000000}
    assert validate_bar(row)["close"] == 123


@pytest.mark.parametrize("change", [{"volume": -1}, {"volume": 1.5}, {"close": None}, {"high": 118}, {"date": "2025-02-30"}])
def test_invalid_row(change):
    row = {"date": "2025-03-06", "open": 120, "high": 124, "low": 119, "close": 123, "volume": 210000000}
    row.update(change)
    with pytest.raises(ValueError):
        validate_bar(row)


def test_duplicate_date():
    row = {"date": "2025-03-06", "open": 120, "high": 124, "low": 119, "close": 123, "volume": 210000000}
    with pytest.raises(ValueError):
        validate_bars([row, row])


def test_missing_field_and_out_of_order_date():
    row = {"date": "2025-03-06", "open": 120, "high": 124, "low": 119, "close": 123, "volume": 210000000}
    with pytest.raises(ValueError):
        validate_bar({key: value for key, value in row.items() if key != "volume"})
    with pytest.raises(ValueError):
        validate_bars([{**row, "date": "2025-03-07"}, row])


def test_development_snapshot():
    bars = read_csv("data/nvda.csv")
    assert len(bars) >= 1000
    assert bars[0]["date"] == "2013-02-08"
    assert bars[-1]["date"] <= "2018-02-07"
