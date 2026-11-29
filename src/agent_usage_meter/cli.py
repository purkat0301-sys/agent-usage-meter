"""Command line: agent-usage-meter report | check."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

from . import __version__, claude, codex
from . import prices as prices_mod
from . import report as rp
from .records import Scan


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--source", choices=["all", "claude", "codex"], default="all")
    p.add_argument("--claude-dir", action="append", type=Path, metavar="DIR", help="Claude Code projects folder (repeatable; default: the usual places, or CLAUDE_CONFIG_DIR)")
    p.add_argument("--codex-dir", action="append", type=Path, metavar="DIR", help="Codex sessions folder (repeatable; default: $CODEX_HOME/sessions or ~/.codex/sessions)")
    p.add_argument("--tz", default="local", help="local (default), utc, or an offset such as +08:00; decides which day an event belongs to")
    p.add_argument("--project", help="only projects whose name contains this text")
    p.add_argument("--prices", type=Path, metavar="FILE", help="JSON file with your own prices (USD per million tokens); enables cost")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agent-usage-meter", description="Offline token and cost report for Claude Code and Codex CLI session logs.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="print usage grouped by day, month, project, model, session or source")
    _common(r)
    r.add_argument("--by", choices=rp.GROUPS, default="day")
    r.add_argument("--since", metavar="YYYY-MM-DD")
    r.add_argument("--until", metavar="YYYY-MM-DD")
    r.add_argument("--format", choices=["table", "markdown", "csv", "json"], default="table")
    c = sub.add_parser("check", help="exit 1 when usage in a day or month is over a limit (for cron, hooks, CI)")
    _common(c)
    c.add_argument("--period", choices=["day", "month"], default="day")
    c.add_argument("--on", metavar="YYYY-MM-DD", help="the day (or the month containing it); default: today in --tz")
    c.add_argument("--max-tokens", type=int, metavar="N", help="limit on total tokens (input + cache + output)")
    c.add_argument("--max-cost", type=float, metavar="USD", help="limit on cost; needs --prices")
    return p


def _load(args, parser):
    tz = rp.parse_tz(args.tz)
    scan = Scan()
    records, roots = [], 0
    if args.source in ("all", "claude"):
        dirs = [d.expanduser() for d in (args.claude_dir or claude.default_dirs())]
        found = [d for d in dirs if d.is_dir()]
        roots += len(found)
        records += claude.load(found, scan)
    if args.source in ("all", "codex"):
        dirs = [d.expanduser() for d in (args.codex_dir or codex.default_dirs())]
        found = [d for d in dirs if d.is_dir()]
        roots += len(found)
        records += codex.load(found, scan)
    if not roots:
        parser.exit(2, "agent-usage-meter: no log folders found; pass --claude-dir and/or --codex-dir\n")
    table = prices_mod.load(args.prices) if args.prices else None
    return tz, scan, records, table


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        tz, scan, records, table = _load(args, parser)
        if args.cmd == "report":
            since = rp.parse_day(args.since) if args.since else None
            until = rp.parse_day(args.until) if args.until else None
            recs = list(rp.filter_records(records, tz, since, until, args.project, args.source))
            rep = rp.build(recs, args.by, tz, table)
            meta = {"files_read": scan.files, "bad_lines_skipped": scan.bad_lines, "timezone": args.tz}
            if not recs:
                print("no usage found in the selected logs and period", file=sys.stderr)
            if args.format == "json":
                print(rp.to_json(rep, meta))
            elif args.format == "csv":
                print(rp.to_csv(rep))
            elif recs:
                print(rp.to_markdown(rep) if args.format == "markdown" else rp.to_table(rep))
            if scan.bad_lines:
                print(f"note: skipped {scan.bad_lines} unreadable line(s)", file=sys.stderr)
            return 0
        return _check(args, tz, records, table)
    except (ValueError, prices_mod.PriceError) as exc:
        print(f"agent-usage-meter: {exc}", file=sys.stderr)
        return 2


def _check(args, tz, records, table) -> int:
    if args.max_tokens is None and args.max_cost is None:
        raise ValueError("give --max-tokens and/or --max-cost")
    if args.max_cost is not None and table is None:
        raise ValueError("--max-cost needs --prices")
    day = rp.parse_day(args.on) if args.on else datetime.now(tz).date()
    if args.period == "day":
        recs = list(rp.filter_records(records, tz, project=args.project, source=args.source, on=day))
        label = day.isoformat()
    else:
        first = day.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        recs = list(rp.filter_records(records, tz, first, last, args.project, args.source))
        label = day.strftime("%Y-%m")
    t = rp.build(recs, "day", tz, table).total
    over = False
    parts = []
    if args.max_tokens is not None:
        bad = t.total > args.max_tokens
        over |= bad
        parts.append(f"{t.total:,} tokens (limit {args.max_tokens:,}){' OVER' if bad else ''}")
    if args.max_cost is not None:
        bad = t.cost > args.max_cost
        over |= bad
        note = " (lower bound, some models have no price)" if t.unpriced_tokens else ""
        parts.append(f"${t.cost:,.2f}{note} (limit ${args.max_cost:,.2f}){' OVER' if bad else ''}")
    print(f"{label}: " + "; ".join(parts) + ("" if over else "  OK"))
    return 1 if over else 0
