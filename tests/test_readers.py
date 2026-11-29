from datetime import datetime, timezone
from pathlib import Path

import pytest
from conftest import claude_line, codex_lines, write_jsonl

from agent_usage_meter import claude, codex
from agent_usage_meter.records import Scan, count, parse_ts


def load_claude(root):
    scan = Scan()
    return claude.load([root], scan), scan


def load_codex(root):
    scan = Scan()
    return codex.load([root], scan), scan


# ---- helpers
@pytest.mark.parametrize("text,expected", [
    ("2026-11-01T10:00:00Z", datetime(2026, 11, 1, 10, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00.123Z", datetime(2026, 11, 1, 10, 0, 0, 123000, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00.123456789Z", datetime(2026, 11, 1, 10, 0, 0, 123456, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00+08:00", datetime(2026, 11, 1, 2, tzinfo=timezone.utc)),
    ("2026-11-01T10:00:00-0530", datetime(2026, 11, 1, 15, 30, tzinfo=timezone.utc)),
    ("2026-11-01 10:00:00", datetime(2026, 11, 1, 10, tzinfo=timezone.utc)),
])
def test_parse_ts(text, expected):
    assert parse_ts(text) == expected


@pytest.mark.parametrize("bad", [None, 5, "", "yesterday", "2026-13-40T10:00:00Z"])
def test_parse_ts_rejects(bad):
    assert parse_ts(bad) is None


def test_count_only_accepts_numbers():
    assert (count(5), count(5.9), count(-3), count("7"), count(None), count(True)) == (5, 5, 0, 0, 0, 0)


# ---- Claude
def test_one_response_logged_in_several_blocks_counts_once(claude_dir):
    write_jsonl(claude_dir / "p" / "s1.jsonl", [claude_line()] * 3)
    recs, _ = load_claude(claude_dir)
    assert len(recs) == 1 and (recs[0].input, recs[0].cache_read, recs[0].cache_write, recs[0].output) == (10, 100, 20, 30)
    assert recs[0].total == 160


def test_largest_output_wins_when_copies_disagree(claude_dir):
    write_jsonl(claude_dir / "p" / "s1.jsonl", [claude_line(out=5), claude_line(out=90), claude_line(out=40)])
    assert load_claude(claude_dir)[0][0].output == 90


def test_same_message_in_a_resumed_session_file_counts_once(claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", [claude_line()])
    write_jsonl(claude_dir / "p" / "b.jsonl", [claude_line(session="s2")])
    assert len(load_claude(claude_dir)[0]) == 1


def test_different_messages_and_missing_ids_are_all_counted(claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", [claude_line(mid="m1"), claude_line(mid="m2"), claude_line(mid=None), claude_line(mid=None)])
    assert len(load_claude(claude_dir)[0]) == 4


def test_skips_lines_without_usage_synthetic_errors_and_bad_time(claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", [
        {"type": "user", "timestamp": "2026-11-01T10:00:00Z", "message": {"content": "hi"}},
        claude_line(mid="m1", model="<synthetic>"),
        claude_line(mid="m2", isApiErrorMessage=True),
        claude_line(mid="m3", ts="not a time"),
        {"type": "summary", "summary": "x"},
        claude_line(mid="ok"),
    ])
    assert [r.model for r in load_claude(claude_dir)[0]] == ["claude-sonnet-4-5"]


def test_damaged_lines_are_counted_not_fatal(claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", ["{broken", "[1, 2]", claude_line()])
    recs, scan = load_claude(claude_dir)
    assert len(recs) == 1 and scan.bad_lines == 2 and scan.files == 1


def test_missing_token_fields_default_to_zero(claude_dir):
    line = claude_line()
    line["message"]["usage"] = {"input_tokens": 7, "output_tokens": 3}
    write_jsonl(claude_dir / "p" / "a.jsonl", [line])
    r = load_claude(claude_dir)[0][0]
    assert (r.input, r.cache_read, r.cache_write, r.output) == (7, 0, 0, 3)


def test_project_comes_from_cwd_then_folder_and_session_from_file(claude_dir):
    a = claude_line(mid="a", cwd="/home/dev/my-app/")
    b = claude_line(mid="b")
    del b["cwd"], b["sessionId"]
    write_jsonl(claude_dir / "-home-dev-other" / "file-id.jsonl", [a, b])
    recs = {r.project: r for r in load_claude(claude_dir)[0]}
    assert set(recs) == {"my-app", "home-dev-other"}
    assert recs["home-dev-other"].session == "file-id"


def test_windows_style_cwd(claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", [claude_line(cwd="C:\\Users\\dev\\proj")])
    assert load_claude(claude_dir)[0][0].project == "proj"


def test_default_dirs_honour_claude_config_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", f"{tmp_path / 'a'}, {tmp_path / 'b'}")
    assert claude.default_dirs() == [tmp_path / "a" / "projects", tmp_path / "b" / "projects"]


def test_default_dirs_without_env(monkeypatch):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    names = [str(p) for p in claude.default_dirs()]
    assert names[0].endswith("/.config/claude/projects") and names[1].endswith("/.claude/projects")


# ---- Codex
def test_cumulative_totals_become_deltas(codex_dir):
    write_jsonl(codex_dir / "2026" / "rollout-a.jsonl", codex_lines([
        ("2026-11-01T10:00:00Z", 1000, 600, 50), ("2026-11-01T10:05:00Z", 2500, 1900, 120)]))
    recs, _ = load_codex(codex_dir)
    assert [(r.input, r.cache_read, r.output) for r in recs] == [(400, 600, 50), (200, 1300, 70)]
    assert sum(r.total for r in recs) == 2500 + 120  # input already includes the cached part


def test_repeated_event_is_ignored(codex_dir):
    ev = [("2026-11-01T10:00:00Z", 1000, 0, 50)] * 3
    write_jsonl(codex_dir / "rollout-a.jsonl", codex_lines(ev))
    assert len(load_codex(codex_dir)[0]) == 1


def test_counter_reset_starts_a_new_baseline(codex_dir):
    write_jsonl(codex_dir / "rollout-a.jsonl", codex_lines([
        ("2026-11-01T10:00:00Z", 5000, 0, 100), ("2026-11-01T10:10:00Z", 800, 0, 20)]))
    assert [r.input for r in load_codex(codex_dir)[0]] == [5000, 800]


def test_info_null_unknown_events_and_bad_payloads_are_skipped(codex_dir):
    lines = codex_lines([("2026-11-01T10:00:00Z", 100, 0, 5)])
    lines += [{"timestamp": "2026-11-01T10:01:00Z", "type": "event_msg", "payload": {"type": "token_count", "info": None}},
              {"timestamp": "2026-11-01T10:01:00Z", "type": "event_msg", "payload": {"type": "task_started"}},
              {"type": "event_msg", "payload": "text"}, {"type": "response_item"},
              {"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 999}}}}]
    write_jsonl(codex_dir / "rollout-a.jsonl", lines)
    assert len(load_codex(codex_dir)[0]) == 1  # the last one has no timestamp


def test_model_and_project_follow_turn_context(codex_dir):
    lines = codex_lines([("2026-11-01T10:00:00Z", 100, 0, 5)])
    lines.append({"timestamp": "2026-11-01T10:02:00Z", "type": "turn_context", "payload": {"model": "gpt-other", "cwd": "/srv/x"}})
    lines.append({"timestamp": "2026-11-01T10:03:00Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
        "total_token_usage": {"input_tokens": 300, "cached_input_tokens": 0, "output_tokens": 9}}}})
    write_jsonl(codex_dir / "rollout-a.jsonl", lines)
    a, b = load_codex(codex_dir)[0]
    assert (a.model, a.project, b.model, b.project, b.session) == ("gpt-5-codex", "app", "gpt-other", "x", "sess-1")


def test_session_defaults_to_file_name_and_cached_is_clamped(codex_dir):
    write_jsonl(codex_dir / "rollout-zzz.jsonl", [{"timestamp": "2026-11-01T10:00:00Z", "type": "event_msg", "payload": {
        "type": "token_count", "info": {"total_token_usage": {"input_tokens": 10, "cached_input_tokens": 50, "output_tokens": 1}}}}])
    r = load_codex(codex_dir)[0][0]
    assert (r.session, r.input, r.cache_read, r.model, r.project) == ("rollout-zzz", 0, 10, "unknown", "unknown")


def test_only_rollout_files_are_read(codex_dir):
    write_jsonl(codex_dir / "notes.jsonl", codex_lines([("2026-11-01T10:00:00Z", 100, 0, 5)]))
    assert load_codex(codex_dir)[0] == []


def test_codex_home_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert codex.default_dirs() == [tmp_path / "sessions"]
