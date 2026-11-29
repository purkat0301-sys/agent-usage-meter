"""Codex CLI rollout logs: ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl.

``token_count`` events carry a cumulative ``total_token_usage`` for the session; this reader
turns it into per-event deltas. In that structure ``input_tokens`` includes the cached part and
``output_tokens`` includes reasoning (the totals add up as input + output), so fresh input is
``input_tokens - cached_input_tokens``. The files are an internal format and may change.
"""

from __future__ import annotations

import os
from pathlib import Path

from .records import Record, Scan, count, parse_ts, read_json_lines


def default_dirs() -> list[Path]:
    env = os.environ.get("CODEX_HOME", "").strip()
    return [Path(env).expanduser() / "sessions"] if env else [Path.home() / ".codex" / "sessions"]


def load(roots: list[Path], scan: Scan) -> list[Record]:
    out: list[Record] = []
    for root in roots:
        for path in sorted(root.rglob("rollout-*.jsonl")):
            out.extend(_file(path, scan))
    return out


def _file(path: Path, scan: Scan) -> list[Record]:
    session, project, model = path.stem, "unknown", "unknown"
    prev: tuple[int, int, int] | None = None
    records: list[Record] = []
    for obj in read_json_lines(path, scan):
        payload = obj.get("payload")
        if not isinstance(payload, dict):
            continue
        kind = obj.get("type")
        if kind == "session_meta":
            if isinstance(payload.get("id"), str):
                session = payload["id"]
            project = _project(payload.get("cwd"), project)
        elif kind == "turn_context":
            if isinstance(payload.get("model"), str):
                model = payload["model"]
            project = _project(payload.get("cwd"), project)
        elif kind == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info")
            total = info.get("total_token_usage") if isinstance(info, dict) else None
            ts = parse_ts(obj.get("timestamp"))
            if not isinstance(total, dict) or ts is None:
                continue
            cur = (count(total.get("input_tokens")), count(total.get("cached_input_tokens")), count(total.get("output_tokens")))
            if prev is not None and cur == prev:
                continue  # the same event written again
            delta = cur if prev is None or any(c < p for c, p in zip(cur, prev)) else tuple(c - p for c, p in zip(cur, prev))
            prev = cur
            d_in, d_cached, d_out = delta
            records.append(Record(
                source="codex", session=session, project=project, model=model, ts=ts,
                input=max(d_in - d_cached, 0), cache_read=min(d_cached, d_in), cache_write=0, output=d_out,
            ))
    return records


def _project(cwd, fallback: str) -> str:
    if isinstance(cwd, str) and cwd.strip("/\\"):
        return cwd.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return fallback
