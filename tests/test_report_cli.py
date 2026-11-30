import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from conftest import claude_line, codex_lines, write_jsonl

from agent_usage_meter import prices, report as rp
from agent_usage_meter.cli import main
from agent_usage_meter.records import Record

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
EX = ["--claude-dir", str(EXAMPLES / "claude"), "--codex-dir", str(EXAMPLES / "codex")]


def rec(ts="2026-11-01T10:00:00Z", model="claude-sonnet-4-5", project="app", session="s1", source="claude", i=10, cr=100, cw=20, o=30):
    return Record(source, session, project, model, datetime.fromisoformat(ts.replace("Z", "+00:00")), i, cr, cw, o)


# ---- prices
def write_prices(tmp_path, data):
    p = tmp_path / "prices.json"
    p.write_text(json.dumps(data))
    return p


GOOD = {"sonnet": {"input": 3, "output": 15, "cache_read": 0.3, "cache_write": 3.75}}


def test_prices_cost_math_and_longest_match(tmp_path):
    table = prices.load(write_prices(tmp_path, {**GOOD, "_note": "x", "sonnet-4-5": {"input": 1, "output": 2, "cache_read": 0, "cache_write": 0}}))
    assert prices.find(table, "Claude-Sonnet-4-5-20251001")["input"] == 1
    assert prices.find(table, "claude-sonnet-3")["input"] == 3
    assert prices.find(table, "gpt-5") is None
    r = rec(i=1_000_000, cr=2_000_000, cw=1_000_000, o=100_000)
    assert prices.cost(prices.load(write_prices(tmp_path, GOOD))["sonnet"], r) == pytest.approx(3 + 0.6 + 3.75 + 1.5)


@pytest.mark.parametrize("data,text", [
    ([], "JSON object"), ({}, "JSON object"), ({"_n": "x"}, "no entries"), ({"a": 5}, "must be an object"),
    ({"a": {"input": 1}}, "missing output, cache_read, cache_write"),
    ({"a": {"input": -1, "output": 1, "cache_read": 1, "cache_write": 1}}, ">= 0"),
    ({"a": {"input": "3", "output": 1, "cache_read": 1, "cache_write": 1}}, ">= 0"),
])
def test_price_file_errors(tmp_path, data, text):
    with pytest.raises(prices.PriceError, match=text):
        prices.load(write_prices(tmp_path, data))


def test_price_file_unreadable(tmp_path):
    with pytest.raises(prices.PriceError, match="cannot read"):
        prices.load(tmp_path / "nope.json")


# ---- grouping
def test_tz_decides_the_day():
    r = rec(ts="2026-11-01T20:00:00Z")
    assert rp.build([r], "day", rp.parse_tz("utc")).rows[0].key == "2026-11-01"
    assert rp.build([r], "day", rp.parse_tz("+08:00")).rows[0].key == "2026-11-02"
    assert rp.build([r], "day", rp.parse_tz("-0530")).rows[0].key == "2026-11-01"
    assert rp.build([r], "month", rp.parse_tz("+8")).rows[0].key == "2026-11"


@pytest.mark.parametrize("bad", ["moon", "+25:00", "+08:99", ""])
def test_bad_tz(bad):
    with pytest.raises(ValueError, match="bad --tz"):
        rp.parse_tz(bad)


def test_local_tz_is_accepted():
    assert rp.parse_tz("local") is not None


def test_group_by_each_key_and_sort_order():
    recs = [rec(project="a", o=1), rec(project="b", o=500), rec(project="b", session="s2", source="codex", model="gpt", o=5)]
    by = lambda g: [(r.key, r.total, len(r.sessions)) for r in rp.build(recs, g, rp.parse_tz("utc")).rows]
    assert by("project") == [("b", 630 + 135, 2), ("a", 131, 1)]
    assert [k for k, _, _ in by("project")] == ["b", "a"]  # biggest first
    assert {k for k, _, _ in by("model")} == {"claude-sonnet-4-5", "gpt"}
    assert {k for k, _, _ in by("source")} == {"claude", "codex"}
    assert {k for k, _, _ in by("session")} == {"claude:s1", "codex:s2"}


def test_filters():
    tz = rp.parse_tz("utc")
    recs = [rec(ts="2026-10-31T23:00:00Z"), rec(ts="2026-11-01T01:00:00Z", project="web"), rec(ts="2026-11-05T01:00:00Z", source="codex")]
    f = lambda **k: len(list(rp.filter_records(recs, tz, **k)))
    assert f() == 3
    assert f(since=date(2026, 11, 1)) == 2
    assert f(until=date(2026, 11, 1)) == 2
    assert f(project="WE") == 1
    assert f(source="codex") == 1
    assert f(on=date(2026, 11, 5)) == 1


def test_unpriced_models_make_cost_a_lower_bound():
    table = {"sonnet": {"input": 1, "output": 1, "cache_read": 1, "cache_write": 1}}
    rep = rp.build([rec(), rec(model="mystery", session="s2")], "day", rp.parse_tz("utc"), table)
    assert rep.unpriced_models == ["mystery"]
    assert rep.total.unpriced_tokens == 160
    assert "$0.00*" in rp.to_table(rep) and "lower bound" in rp.to_table(rep)


def test_outputs_have_the_same_numbers():
    rep = rp.build([rec(), rec(ts="2026-11-02T10:00:00Z", session="s2")], "day", rp.parse_tz("utc"))
    assert "320" in rp.to_table(rep) and "| 2026-11-01 |" in rp.to_markdown(rep)
    data = json.loads(rp.to_json(rep, {"files_read": 2}))
    assert data["total"]["total"] == 320 and data["files_read"] == 2 and "cost_usd" not in data["total"]
    lines = rp.to_csv(rep).splitlines()
    assert lines[0].startswith("day,input") and lines[-1] == "total,20,200,40,60,320,2"


# ---- CLI against the made-up sample logs
def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_sample_report_matches_hand_computed_totals(capsys):
    code, out, err = run(capsys, "report", "--tz", "utc", *EX)
    assert code == 0
    assert "2026-11-01  12,050     136,000        9,100   5,050  162,200         3" in out
    assert "total       21,087     222,000       17,400   9,530  270,017         5" in out
    assert "skipped 1 unreadable line" in err


def test_timezone_moves_events_between_days(capsys):
    _, out, _ = run(capsys, "report", "--tz", "+08:00", "--format", "csv", *EX)
    assert out.splitlines()[1].startswith("2026-11-01,") and "2026-11-02" in out
    day1 = int(out.splitlines()[1].split(",")[5])
    _, utc_out, _ = run(capsys, "report", "--tz", "utc", "--format", "csv", *EX)
    assert day1 != int(utc_out.splitlines()[1].split(",")[5])


def test_source_and_project_filters_and_json(capsys):
    _, out, _ = run(capsys, "report", "--tz", "utc", "--source", "codex", "--by", "model", "--format", "json", *EX)
    data = json.loads(out)
    assert data["total"]["total"] == 86800 and data["rows"][0]["key"] == "gpt-5-codex" and data["bad_lines_skipped"] == 0
    _, out, _ = run(capsys, "report", "--tz", "utc", "--project", "docs", "--by", "source", "--format", "json", *EX)
    assert json.loads(out)["total"]["total"] == 25182 + 32700


def test_cost_with_prices_file(capsys):
    _, out, _ = run(capsys, "report", "--tz", "utc", "--by", "model", "--format", "json", "--prices", str(EXAMPLES / "prices.example.json"), *EX)
    data = json.loads(out)
    rows = {r["key"]: r for r in data["rows"]}
    expected = (35 * 3.0 + 139000 * 0.3 + 14400 * 3.75 + 4600 * 15.0) / 1e6
    assert rows["claude-sonnet-4-5"]["cost_usd"] == pytest.approx(expected, abs=1e-6)
    assert rows["gpt-5-codex"]["unpriced_tokens"] == 86800 and data["unpriced_models"] == ["gpt-5-codex"]


def test_since_until_and_empty_result(capsys):
    code, out, err = run(capsys, "report", "--tz", "utc", "--since", "2026-11-02", *EX)
    assert "2026-11-01" not in out and "2026-11-02" in out
    code, out, err = run(capsys, "report", "--tz", "utc", "--since", "2030-01-01", *EX)
    assert code == 0 and out == "" and "no usage found" in err


def test_bad_arguments_exit_two(capsys):
    assert run(capsys, "report", "--since", "11/02", *EX)[0] == 2
    assert run(capsys, "report", "--tz", "mars", *EX)[0] == 2
    assert run(capsys, "report", "--prices", "nope.json", *EX)[0] == 2
    assert run(capsys, "check", *EX)[0] == 2
    assert run(capsys, "check", "--max-cost", "5", *EX)[0] == 2


def test_no_log_folders_exit_two(capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "none"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    with pytest.raises(SystemExit) as e:
        main(["report"])
    assert e.value.code == 2
    assert "no log folders found" in capsys.readouterr().err


def test_check_day_over_and_under(capsys):
    code, out, _ = run(capsys, "check", "--tz", "utc", "--on", "2026-11-02", "--max-tokens", "100000", *EX)
    assert (code, out.strip()) == (1, "2026-11-02: 107,817 tokens (limit 100,000) OVER")
    code, out, _ = run(capsys, "check", "--tz", "utc", "--on", "2026-11-02", "--max-tokens", "200000", *EX)
    assert (code, out.strip()) == (0, "2026-11-02: 107,817 tokens (limit 200,000)  OK")


def test_check_month_and_project(capsys):
    code, out, _ = run(capsys, "check", "--tz", "utc", "--period", "month", "--on", "2026-11-17", "--max-tokens", "270017", *EX)
    assert code == 0 and out.startswith("2026-11: 270,017 tokens")
    code, out, _ = run(capsys, "check", "--tz", "utc", "--period", "month", "--on", "2026-12-17", "--max-tokens", "1", *EX)
    assert code == 0 and "0 tokens" in out
    code, out, _ = run(capsys, "check", "--tz", "utc", "--period", "month", "--on", "2026-11-01", "--project", "docs", "--max-tokens", "50000", *EX)
    assert code == 1 and "57,882" in out


def test_check_cost_limit(capsys):
    args = ["check", "--tz", "utc", "--on", "2026-11-01", "--prices", str(EXAMPLES / "prices.example.json"), *EX]
    code, out, _ = run(capsys, *args, "--max-cost", "0.01")
    assert code == 1 and "OVER" in out and "lower bound" in out
    code, out, _ = run(capsys, *args, "--max-cost", "5", "--max-tokens", "1000000")
    assert code == 0 and out.rstrip().endswith("OK")


def test_check_today_uses_the_clock(capsys):
    code, out, _ = run(capsys, "check", "--tz", "utc", "--max-tokens", "1", *EX)
    assert code == 0 and "0 tokens" in out


def test_module_and_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "agent-usage-meter 0.2.0" in capsys.readouterr().out


# ---- --watch
class Rounds:
    """Stand-in for time.sleep: runs `between` after each round, stops after `n` rounds with Ctrl-C."""

    def __init__(self, n, between=None):
        self.n, self.between, self.calls = n, between, []

    def __call__(self, seconds):
        self.calls.append(seconds)
        if self.between:
            self.between(len(self.calls))
        if len(self.calls) >= self.n:
            raise KeyboardInterrupt


def test_watch_rereads_logs_every_round(capsys, monkeypatch, claude_dir):
    write_jsonl(claude_dir / "p" / "a.jsonl", [claude_line(mid="m1")])
    add = lambda _n: write_jsonl(claude_dir / "p" / "b.jsonl", [claude_line(mid="m2", session="s2")])  # noqa: E731
    sleep = Rounds(2, add)
    monkeypatch.setattr("agent_usage_meter.cli.time.sleep", sleep)
    code, out, err = run(capsys, "report", "--source", "claude", "--claude-dir", str(claude_dir), "--tz", "utc",
                         "--format", "csv", "--watch", "30")
    assert code == 0 and sleep.calls == [30, 30]
    totals = [ln for ln in out.splitlines() if ln.startswith("total,")]
    assert totals == ["total,10,100,20,30,160,1", "total,20,200,40,60,320,2"]
    assert err.count("updated ") == 2 and "next in 30s" in err


def test_watch_check_stamps_lines_and_stop_when_over(capsys, monkeypatch):
    sleep = Rounds(3)
    monkeypatch.setattr("agent_usage_meter.cli.time.sleep", sleep)
    base = ["check", "--tz", "utc", "--on", "2026-11-02", *EX, "--watch", "5"]
    code, out, _ = run(capsys, *base, "--max-tokens", "200000")
    assert code == 0 and len(out.strip().splitlines()) == 3
    assert all(ln.startswith("[") and ln.endswith("OK") for ln in out.strip().splitlines())
    code, out, _ = run(capsys, *base, "--max-tokens", "100000", "--stop-when-over")
    assert code == 1 and len(out.strip().splitlines()) == 1 and "OVER" in out
    sleep.calls.clear()
    code, out, _ = run(capsys, *base, "--max-tokens", "100000")
    assert code == 1 and len(out.strip().splitlines()) == 3  # Ctrl-C keeps the last status


def test_watch_argument_errors(capsys):
    with pytest.raises(SystemExit):
        main(["report", *EX, "--watch", "1"])
    with pytest.raises(SystemExit):
        main(["check", *EX, "--max-tokens", "5", "--stop-when-over"])
    assert "--watch" in capsys.readouterr().err
