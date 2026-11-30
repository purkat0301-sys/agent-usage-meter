# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- `--watch [SECONDS]` for `report` and `check` (default 60, minimum 5): re-reads the log folders and prints again every round until Ctrl-C. Table reports redraw in place in a terminal; other formats and `check` append, with an update time on stderr (report) or a `[HH:MM:SS]` stamp (check).
- `check --watch --stop-when-over`: stop and exit 1 the first time a limit is passed, for a desktop notification or a script.
- No real-log bug reports have been filed yet, so there are no reader fixes in this release.
- 3 new tests (65 in total).

## [0.1.0] - 2026-11-29
- `report` for Claude Code and Codex CLI logs, grouped by day, month, project, model, session or source; table, Markdown, CSV and JSON output.
- One record per Claude message id; Codex running totals converted to deltas.
- Optional cost from a user-supplied price file; unpriced models flagged.
- `check` with `--max-tokens` and `--max-cost` for a day or a month.
