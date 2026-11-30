> **Need to know how many tokens your coding agents used today, and stop a run-away day? Start here.**
> agent-usage-meter reads the session logs Claude Code and Codex CLI already keep on your disk, prints one report, and can exit with an error when a day or month goes over a limit. Nothing leaves your machine.

<div align="center">

# agent-usage-meter

**One offline report of tokens, sessions and cost (at your own prices) for Claude Code and Codex CLI, plus a budget check for cron and CI.**

[![CI](https://github.com/purkat0301-sys/agent-usage-meter/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/agent-usage-meter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/report.svg" alt="agent-usage-meter report: tokens per day with a cost column" width="820">

<sub>Output on the made-up sample logs in <a href="examples">examples/</a> (<code>--tz utc</code>, folder flags left out for width). Screenshots by <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

Agent sessions pile up tokens quietly, mostly as cache reads, and the tools that show them are often tied to one agent or one dashboard. This one is a single Python file set with no dependencies:

- **Claude Code and Codex CLI in the same table**, grouped by day, month, project, model, session or source.
- **Counts each API response once.** Claude Code writes one log line per content block with the same usage repeated. Summing lines inflates totals by about 2x or more; agent-usage-meter keeps one record per message id.
- **Cost uses prices you provide.** There is no built-in price list to go stale. Models without a price are listed and the total is marked as a lower bound.
- **A budget check with an exit code.** `check --max-tokens 5000000` returns 1 when today is over, so a cron job, shell hook or CI step can react.
- **CSV, JSON and Markdown output** for spreadsheets and PRs.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/agent-usage-meter

agent-usage-meter report                       # per day, all agents
agent-usage-meter report --by project --since 2026-11-01
agent-usage-meter report --by model --format markdown
```

By default it looks in:

| Agent | Folders (first found are all used) |
|---|---|
| Claude Code | `$CLAUDE_CONFIG_DIR/projects` (comma-separated list), else `~/.config/claude/projects` and `~/.claude/projects` |
| Codex CLI | `$CODEX_HOME/sessions`, else `~/.codex/sessions` |

Use `--claude-dir` and `--codex-dir` (repeatable) to point elsewhere, for example at logs copied from another machine. `--source claude|codex` limits the report to one agent. `--tz` (default `local`, or `utc`, or `+08:00`) decides which day an event belongs to.

### Columns

`input` is fresh input only. `cache read` and `cache write` are shown separately because they usually dominate and are priced differently. `output` includes reasoning tokens. `total` is the sum of all four. `sessions` counts distinct sessions in the row.

### Add cost

```json
{
  "sonnet": {"input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write": 3.75}
}
```

Save that as `prices.json` with your provider's real prices (USD per million tokens, all four fields required; [examples/prices.example.json](examples/prices.example.json) uses made-up numbers), then add `--prices prices.json`. A key matches any model name that contains it, longest key wins.

### Stop a run-away day

<div align="center"><img src="docs/check.svg" alt="agent-usage-meter check printing OVER and exiting with status 1" width="820"></div>

```bash
agent-usage-meter check --max-tokens 5000000                    # today, exit 1 if over
agent-usage-meter check --period month --max-cost 150 --prices prices.json
```

### Keep it on screen

```bash
agent-usage-meter report --watch              # re-read the logs and reprint every 60 s
agent-usage-meter check --watch 300 --max-tokens 5000000 --stop-when-over && notify-send "token budget passed"
```

`--watch [SECONDS]` (minimum 5) works with `report` and `check` and re-reads the log folders every round, so new sessions appear. A table report redraws in place in a terminal; `check` prints one time-stamped line per round. `--stop-when-over` ends the watch with exit `1` the first time a limit is passed. Ctrl-C stops it.

Exit codes: `0` within limits (or a report was printed), `1` over a limit, `2` bad arguments, unreadable prices file or no log folders found.

## What is checked, and what is not

- 65 tests cover both readers, de-duplication, delta handling for Codex totals, time zones, price matching, every output format, `--watch` and the exit codes. CI runs them on Python 3.10 to 3.13 and also runs the commands above on the sample logs.
- **Honest caveat:** both log formats are internal to the agents and are not a documented contract. I wrote the readers from the shapes that public tools and the Codex source tests describe, and tested them on logs generated to match. I had no real Claude Code or Codex logs on the machine where this was built, so please open an issue if your real logs read differently.
- Codex: `token_count` events hold running totals for a session; the reader turns them into deltas and ignores repeated events. `input_tokens` is treated as including the cached part, and `output_tokens` as including reasoning, because the totals add up that way in the sample from the Codex tests.
- Cost is tokens times your prices. It does not know about long-context surcharges, batch discounts, 1-hour cache writes, or subscription plans.
- It does not read plan limits or reset windows, only what the logs record. Claude Code may delete old logs after about 30 days by default.

## Compared with other options

- **[ccusage](https://github.com/ryoppippi/ccusage)** (TypeScript) is the best-known Claude Code log reporter, with a large feature set. I looked at its published data loader to learn the log fields, and did not run it for this comparison.
- **[Claude-Code-Usage-Monitor](https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor)** (Python) is a real-time terminal monitor with predictions; found by GitHub search on 2026-11-29, not run.
- agent-usage-meter is narrower: batch reports across two agents, user-supplied prices, no dependencies, and an exit code for automation.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
python scripts/make_examples.py    # rebuild the sample logs
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
