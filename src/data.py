"""NVDA data ingestion and contract validation."""

import csv
import math
from datetime import date
from pathlib import Path

FIELDS = ("date", "open", "high", "low", "close", "volume")


def validate_bar(bar):
    if not isinstance(bar, dict):
        raise ValueError("bar must be a JSON object")
    if set(bar) != set(FIELDS):
        raise ValueError("bar must have exactly the six OHLCV fields")
    try:
        trading_date = date.fromisoformat(str(bar["date"]))
        if trading_date.isoformat() != bar["date"]:
            raise ValueError("date must be YYYY-MM-DD")
        if any(isinstance(bar[key], bool) for key in ("open", "high", "low", "close")):
            raise ValueError("boolean price")
        values = {key: float(bar[key]) for key in ("open", "high", "low", "close")}
        if any(not math.isfinite(value) or value <= 0 for value in values.values()):
            raise ValueError("prices must be finite and positive")
        volume_value = bar["volume"]
        if isinstance(volume_value, bool) or str(volume_value).strip() == "":
            raise ValueError("invalid volume")
        volume = int(volume_value)
        if str(volume) != str(volume_value) or volume < 0:
            raise ValueError("volume must be a nonnegative integer")
        if not (values["low"] <= values["open"] <= values["high"]):
            raise ValueError("open outside low/high")
        if not (values["low"] <= values["close"] <= values["high"]):
            raise ValueError("close outside low/high")
    except (TypeError, OverflowError, ValueError) as error:
        raise ValueError(f"invalid bar on {bar.get('date')}: {error}") from error
    return {"date": trading_date.isoformat(), **values, "volume": volume}


def validate_bars(bars):
    if not bars:
        raise ValueError("no NVDA bars")
    validated = []
    last_date = ""
    for bar in bars:
        item = validate_bar(bar)
        if item["date"] <= last_date:
            raise ValueError("bar dates must be unique and ascending")
        validated.append(item)
        last_date = item["date"]
    return validated


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("CSV columns must be date,open,high,low,close,volume")
        return validate_bars(list(reader))


def extract_nvda(source, destination, limit=None):
    with Path(source).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != (*FIELDS, "Name"):
            raise ValueError("source CSV schema is unexpected")
        rows = [{key: row[key] for key in FIELDS} for row in reader if row["Name"] == "NVDA"]
    if limit is not None:
        rows = rows[:limit]
    validated = validate_bars(rows)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(validated)
