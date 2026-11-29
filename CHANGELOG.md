# Changelog

Dates are Asia/Shanghai.

## [0.1.0] - 2026-11-29
- `report` for Claude Code and Codex CLI logs, grouped by day, month, project, model, session or source; table, Markdown, CSV and JSON output.
- One record per Claude message id; Codex running totals converted to deltas.
- Optional cost from a user-supplied price file; unpriced models flagged.
- `check` with `--max-tokens` and `--max-cost` for a day or a month.
