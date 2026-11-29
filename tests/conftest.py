import json
from pathlib import Path

import pytest


def write_jsonl(path: Path, objs) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(o if isinstance(o, str) else json.dumps(o) for o in objs) + "\n", encoding="utf-8")
    return path


def claude_line(ts="2026-11-01T10:00:00.000Z", mid="msg_1", rid="req_1", model="claude-sonnet-4-5", inp=10, cr=100, cw=20,
                out=30, session="s1", cwd="/home/dev/app", **extra):
    msg = {"id": mid, "model": model, "usage": {"input_tokens": inp, "cache_read_input_tokens": cr,
                                                  "cache_creation_input_tokens": cw, "output_tokens": out}}
    if mid is None:
        del msg["id"]
    d = {"type": "assistant", "timestamp": ts, "sessionId": session, "cwd": cwd, "requestId": rid, "message": msg}
    d.update(extra)
    return d


def codex_lines(events, session="sess-1", cwd="/home/dev/app", model="gpt-5-codex"):
    out = [{"timestamp": events[0][0], "type": "session_meta", "payload": {"id": session, "cwd": cwd}},
           {"timestamp": events[0][0], "type": "turn_context", "payload": {"model": model}}]
    for ts, i, c, o in events:
        out.append({"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o}}}})
    return out


@pytest.fixture()
def claude_dir(tmp_path):
    return tmp_path / "claude"


@pytest.fixture()
def codex_dir(tmp_path):
    return tmp_path / "codex"
