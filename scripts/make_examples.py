#!/usr/bin/env python3
"""Write the made-up sample logs in examples/ (standard library only, deterministic).

The numbers are invented. Shapes follow what public tools document for Claude Code
and Codex CLI session logs.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "examples"

# (timestamp, project folder, session, model, input, cache_read, cache_write, output, blocks)
CLAUDE = [
    ("2026-11-01T09:05:12.000Z", "-home-dev-shop-api", "11111111-aaaa", "claude-sonnet-4-5", 12, 41000, 5200, 900, 3),
    ("2026-11-01T09:20:40.000Z", "-home-dev-shop-api", "11111111-aaaa", "claude-sonnet-4-5", 8, 46000, 1800, 1400, 2),
    ("2026-11-01T17:02:03.000Z", "-home-dev-docs-site", "22222222-bbbb", "claude-haiku-4-5", 30, 9000, 2100, 650, 1),
    ("2026-11-02T01:30:00.000Z", "-home-dev-shop-api", "33333333-cccc", "claude-sonnet-4-5", 15, 52000, 7400, 2300, 2),
    ("2026-11-02T10:11:11.000Z", "-home-dev-docs-site", "22222222-bbbb", "claude-haiku-4-5", 22, 12000, 900, 480, 1),
]
CWD = {"-home-dev-shop-api": "/home/dev/shop-api", "-home-dev-docs-site": "/home/dev/docs-site"}

# (session id, cwd, model, [(timestamp, cumulative input, cumulative cached, cumulative output)])
CODEX = [
    ("44444444-dddd", "/home/dev/shop-api", "gpt-5-codex", [
        ("2026-11-01T11:00:00.000Z", 20000, 12000, 800),
        ("2026-11-01T11:03:00.000Z", 52000, 40000, 2100),
        ("2026-11-01T11:03:00.500Z", 52000, 40000, 2100),  # the same event written twice
    ]),
    ("55555555-eeee", "/home/dev/docs-site", "gpt-5-codex", [
        ("2026-11-02T08:00:00.000Z", 9000, 2000, 500),
        ("2026-11-02T08:09:00.000Z", 31000, 22000, 1700),
    ]),
]


def w(path: Path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    files: dict[Path, list[str]] = {}
    n = 0
    for ts, folder, session, model, i, cr, cw, out, blocks in CLAUDE:
        n += 1
        for b in range(blocks):  # one response is logged once per content block
            line = {"type": "assistant", "timestamp": ts, "sessionId": session, "cwd": CWD[folder],
                    "requestId": f"req_{n:03d}",
                    "message": {"id": f"msg_{n:03d}", "model": model, "role": "assistant",
                                "content": [{"type": "text", "text": f"block {b}"}],
                                "usage": {"input_tokens": i, "cache_read_input_tokens": cr,
                                          "cache_creation_input_tokens": cw, "output_tokens": out}}}
            files.setdefault(ROOT / "claude" / folder / f"{session}.jsonl", []).append(json.dumps(line))
    first = ROOT / "claude" / "-home-dev-shop-api" / "11111111-aaaa.jsonl"
    files[first].insert(0, json.dumps({"type": "user", "timestamp": "2026-11-01T09:05:00.000Z", "message": {"role": "user", "content": "hi"}}))
    files[first].append("{this line is damaged")
    files[first].append(json.dumps({"type": "assistant", "timestamp": "2026-11-01T09:30:00.000Z", "message": {"id": "msg_x", "model": "<synthetic>", "usage": {"input_tokens": 0, "output_tokens": 0}}}))
    for p, lines in files.items():
        w(p, lines)
    for session, cwd, model, events in CODEX:
        day = events[0][0][:10].split("-")
        lines = [json.dumps({"timestamp": events[0][0], "type": "session_meta", "payload": {"id": session, "cwd": cwd, "originator": "cli"}}),
                 json.dumps({"timestamp": events[0][0], "type": "turn_context", "payload": {"model": model, "cwd": cwd}}),
                 json.dumps({"timestamp": events[0][0], "type": "event_msg", "payload": {"type": "token_count", "info": None}})]
        for ts, i, c, o in events:
            lines.append(json.dumps({"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o, "reasoning_output_tokens": o // 4, "total_tokens": i + o},
                "last_token_usage": {"input_tokens": 1, "total_tokens": 1}, "model_context_window": 200000}}}))
        w(ROOT / "codex" / day[0] / day[1] / day[2] / f"rollout-{events[0][0][:19].replace(':', '-')}-{session}.jsonl", lines)
    (ROOT / "prices.example.json").write_text(json.dumps({
        "_note": "Made-up numbers in USD per million tokens. Put your provider's real prices here.",
        "sonnet": {"input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write": 3.75},
        "haiku": {"input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write": 1.25},
    }, indent=2) + "\n", encoding="utf-8")
    print("examples written to", ROOT)


main()
