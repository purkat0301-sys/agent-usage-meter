"""Claude Code session logs: ~/.claude/projects/<project>/<session>.jsonl.

The format is not a documented contract. This reader relies on the fields that other
public tools also use: ``timestamp``, ``sessionId``, ``cwd`` and ``message.{id,model,usage}``.
"""

from __future__ import annotations

import os
from pathlib import Path

from .records import Record, Scan, count, parse_ts, read_json_lines


def default_dirs() -> list[Path]:
    env = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    if env:
        return [Path(p.strip()).expanduser() / "projects" for p in env.split(",") if p.strip()]
    home = Path.home()
    return [home / ".config" / "claude" / "projects", home / ".claude" / "projects"]


def load(roots: list[Path], scan: Scan) -> list[Record]:
    best: dict[tuple[str, str], Record] = {}
    loose: list[Record] = []
    for root in roots:
        for path in sorted(root.rglob("*.jsonl")):
            for obj in read_json_lines(path, scan):
                rec, key = _record(obj, path, root)
                if rec is None:
                    continue
                if key is None:
                    loose.append(rec)
                    continue
                # One API response is written as several lines that repeat the same usage;
                # keep one per (message id, request id), preferring the largest output count.
                old = best.get(key)
                if old is None or rec.output > old.output:
                    best[key] = rec
    return list(best.values()) + loose


def _record(obj: dict, path: Path, root: Path):
    message = obj.get("message")
    if not isinstance(message, dict) or obj.get("isApiErrorMessage"):
        return None, None
    usage = message.get("usage")
    ts = parse_ts(obj.get("timestamp"))
    if not isinstance(usage, dict) or ts is None:
        return None, None
    model = message.get("model") if isinstance(message.get("model"), str) else "unknown"
    if model == "<synthetic>":
        return None, None
    cwd = obj.get("cwd")
    if isinstance(cwd, str) and cwd.strip("/\\"):
        project = cwd.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    else:
        rel = path.relative_to(root).parts
        project = rel[0].strip("-") if len(rel) > 1 else "unknown"
    session = obj.get("sessionId") if isinstance(obj.get("sessionId"), str) else path.stem
    rec = Record(
        source="claude", session=session, project=project, model=model, ts=ts,
        input=count(usage.get("input_tokens")), cache_read=count(usage.get("cache_read_input_tokens")),
        cache_write=count(usage.get("cache_creation_input_tokens")), output=count(usage.get("output_tokens")),
    )
    mid = message.get("id")
    key = (mid, str(obj.get("requestId") or "")) if isinstance(mid, str) and mid else None
    return rec, key
