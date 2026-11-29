"""Shared record type and small parsing helpers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


@dataclass(frozen=True)
class Record:
    source: str  # "claude" or "codex"
    session: str
    project: str
    model: str
    ts: datetime  # timezone-aware, UTC
    input: int  # fresh input tokens (not served from cache)
    cache_read: int
    cache_write: int
    output: int

    @property
    def total(self) -> int:
        return self.input + self.cache_read + self.cache_write + self.output


_TS = re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$")


def parse_ts(value) -> datetime | None:
    """Parse an ISO-8601 timestamp (with or without fraction / offset) to aware UTC."""
    if not isinstance(value, str):
        return None
    m = _TS.match(value.strip())
    if not m:
        return None
    base, frac, tz = m.groups()
    frac = (frac or "0")[:6].ljust(6, "0")
    if tz in (None, "Z"):
        tz = "+00:00"
    elif ":" not in tz:
        tz = tz[:3] + ":" + tz[3:]
    try:
        return datetime.fromisoformat(f"{base.replace(' ', 'T')}.{frac}{tz}").astimezone(timezone.utc)
    except ValueError:
        return None


def count(value) -> int:
    """A non-negative integer token count; anything else is 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(int(value), 0)


class Scan:
    """Counters shared by the log readers."""

    def __init__(self) -> None:
        self.files = 0
        self.bad_lines = 0


def read_json_lines(path: Path, scan: Scan) -> Iterator[dict]:
    scan.files += 1
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return
    with handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                scan.bad_lines += 1
                continue
            if isinstance(obj, dict):
                yield obj
            else:
                scan.bad_lines += 1
