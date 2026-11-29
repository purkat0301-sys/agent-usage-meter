"""Group records and format the result."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo

from . import prices as prices_mod
from .records import Record

GROUPS = ("day", "month", "project", "model", "session", "source")
COLUMNS = ("input", "cache_read", "cache_write", "output", "total")


def parse_tz(value: str) -> tzinfo:
    v = value.strip().lower()
    if v == "utc":
        return timezone.utc
    if v == "local":
        return datetime.now().astimezone().tzinfo or timezone.utc
    m = re.fullmatch(r"([+-])(\d{1,2})(?::?(\d{2}))?", v)
    if not m or int(m.group(2)) > 14 or int(m.group(3) or 0) > 59:
        raise ValueError(f"bad --tz {value!r}; use local, utc or an offset like +08:00")
    delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0))
    return timezone(delta if m.group(1) == "+" else -delta)


def parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"bad date {value!r}; use YYYY-MM-DD") from None


@dataclass
class Row:
    key: str
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    cost: float = 0.0
    unpriced_tokens: int = 0
    sessions: set = field(default_factory=set)

    @property
    def total(self) -> int:
        return self.input + self.cache_read + self.cache_write + self.output

    def add(self, rec: Record, price: dict | None, priced: bool) -> None:
        self.input += rec.input
        self.cache_read += rec.cache_read
        self.cache_write += rec.cache_write
        self.output += rec.output
        self.sessions.add((rec.source, rec.session))
        if priced:
            if price is None:
                self.unpriced_tokens += rec.total
            else:
                self.cost += prices_mod.cost(price, rec)


@dataclass
class Report:
    group_by: str
    rows: list[Row]
    total: Row
    priced: bool
    unpriced_models: list[str]


def filter_records(records, tz, since: date | None = None, until: date | None = None, project: str | None = None,
                   source: str = "all", on: date | None = None):
    for r in records:
        if source != "all" and r.source != source:
            continue
        if project and project.lower() not in r.project.lower():
            continue
        d = r.ts.astimezone(tz).date()
        if (since and d < since) or (until and d > until) or (on and d != on):
            continue
        yield r


def _key(rec: Record, group_by: str, tz: tzinfo) -> str:
    if group_by == "day":
        return rec.ts.astimezone(tz).strftime("%Y-%m-%d")
    if group_by == "month":
        return rec.ts.astimezone(tz).strftime("%Y-%m")
    if group_by == "session":
        return f"{rec.source}:{rec.session[:8]}"
    return getattr(rec, group_by)


def build(records, group_by: str, tz: tzinfo, price_table: dict | None = None) -> Report:
    rows: dict[str, Row] = {}
    total = Row("total")
    unpriced: set[str] = set()
    for rec in records:
        price = prices_mod.find(price_table, rec.model) if price_table else None
        if price_table and price is None:
            unpriced.add(rec.model)
        k = _key(rec, group_by, tz)
        rows.setdefault(k, Row(k)).add(rec, price, bool(price_table))
        total.add(rec, price, bool(price_table))
    ordered = sorted(rows.values(), key=(lambda r: r.key) if group_by in ("day", "month") else (lambda r: (-r.total, r.key)))
    return Report(group_by, ordered, total, bool(price_table), sorted(unpriced))


def _num(n: int) -> str:
    return f"{n:,}"


def _cost(row: Row) -> str:
    text = f"${row.cost:,.2f}"
    return text + ("*" if row.unpriced_tokens else "")


def _cells(row: Row, priced: bool) -> list[str]:
    cells = [row.key, _num(row.input), _num(row.cache_read), _num(row.cache_write), _num(row.output), _num(row.total), str(len(row.sessions))]
    return cells + ([_cost(row)] if priced else [])


def _header(rep: Report) -> list[str]:
    return [rep.group_by, "input", "cache read", "cache write", "output", "total", "sessions"] + (["cost"] if rep.priced else [])


def _notes(rep: Report) -> list[str]:
    if rep.priced and rep.unpriced_models:
        return ["* cost is a lower bound; no price for: " + ", ".join(rep.unpriced_models)]
    return []


def to_table(rep: Report) -> str:
    table = [_header(rep)] + [_cells(r, rep.priced) for r in rep.rows] + [_cells(rep.total, rep.priced)]
    widths = [max(len(row[i]) for row in table) for i in range(len(table[0]))]

    def fmt(row, bold=False):
        cells = [row[0].ljust(widths[0])] + [c.rjust(w) for c, w in zip(row[1:], widths[1:])]
        return "  ".join(cells)

    lines = [fmt(table[0]), "  ".join("-" * w for w in widths)]
    lines += [fmt(r) for r in table[1:-1]]
    lines += ["  ".join("-" * w for w in widths), fmt(table[-1])]
    return "\n".join(lines + _notes(rep))


def to_markdown(rep: Report) -> str:
    table = [_header(rep)] + [_cells(r, rep.priced) for r in rep.rows] + [_cells(rep.total, rep.priced)]
    n = len(table[0])
    lines = ["| " + " | ".join(table[0]) + " |", "|" + "|".join([":--"] + ["--:"] * (n - 1)) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in table[1:-1]]
    lines.append("| " + " | ".join(f"**{c}**" for c in table[-1]) + " |")
    return "\n".join(lines + [""] + _notes(rep)).rstrip()


def _row_dict(row: Row, priced: bool) -> dict:
    d = {"key": row.key, "input": row.input, "cache_read": row.cache_read, "cache_write": row.cache_write,
         "output": row.output, "total": row.total, "sessions": len(row.sessions)}
    if priced:
        d["cost_usd"] = round(row.cost, 6)
        d["unpriced_tokens"] = row.unpriced_tokens
    return d


def to_json(rep: Report, meta: dict) -> str:
    data = {"group_by": rep.group_by, **meta, "rows": [_row_dict(r, rep.priced) for r in rep.rows],
            "total": _row_dict(rep.total, rep.priced), "unpriced_models": rep.unpriced_models}
    return json.dumps(data, indent=2)


def to_csv(rep: Report) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([rep.group_by, "input", "cache_read", "cache_write", "output", "total", "sessions"] + (["cost_usd"] if rep.priced else []))
    for r in rep.rows + [rep.total]:
        d = _row_dict(r, rep.priced)
        w.writerow([d["key"], d["input"], d["cache_read"], d["cache_write"], d["output"], d["total"], d["sessions"]] + ([f"{d['cost_usd']:.6f}"] if rep.priced else []))
    return buf.getvalue().rstrip("\n")
