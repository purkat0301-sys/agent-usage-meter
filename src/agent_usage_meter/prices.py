"""User-supplied prices. No price table is built in: prices change and a stale one misleads."""

from __future__ import annotations

import json
from pathlib import Path

FIELDS = ("input", "output", "cache_read", "cache_write")


class PriceError(ValueError):
    pass


def load(path: Path) -> dict[str, dict[str, float]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PriceError(f"cannot read prices file {path}: {exc}") from None
    if not isinstance(data, dict) or not data:
        raise PriceError("prices file must be a JSON object: {\"model-name-part\": {\"input\": ..., ...}}")
    table: dict[str, dict[str, float]] = {}
    for key, entry in data.items():
        if key.startswith("_"):  # comments such as "_note"
            continue
        if not isinstance(entry, dict):
            raise PriceError(f"price entry {key!r} must be an object")
        missing = [f for f in FIELDS if f not in entry]
        if missing:
            raise PriceError(f"price entry {key!r} is missing {', '.join(missing)} (USD per million tokens; use 0 if free)")
        row = {}
        for f in FIELDS:
            v = entry[f]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise PriceError(f"price entry {key!r}: {f} must be a number >= 0")
            row[f] = float(v)
        table[key.lower()] = row
    if not table:
        raise PriceError("prices file has no entries")
    return table


def find(table: dict[str, dict[str, float]], model: str) -> dict[str, float] | None:
    """Longest case-insensitive substring match wins."""
    name = model.lower()
    hits = [k for k in table if k in name]
    return table[max(hits, key=len)] if hits else None


def cost(row: dict[str, float], rec) -> float:
    return (rec.input * row["input"] + rec.cache_read * row["cache_read"]
            + rec.cache_write * row["cache_write"] + rec.output * row["output"]) / 1_000_000
