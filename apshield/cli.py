"""CLI: apshield scan <invoices.csv> [--vendors V] [--payments P]
[--changes C] [--config config.json] [--mapping mapping.json]
[--profile generic|tally|quickbooks|zoho|xero]
[--threshold AMOUNT ...] [--out DIR]

       apshield monitor <inbox-dir> [--state DIR] [--outbox DIR]
[--resolutions FILE] (same --config/--mapping/--profile/--threshold)
       apshield watch <inbox-dir> [--interval SECONDS] (monitor opts)

monitor runs one agent cycle over an inbox of CSV exports (file
names carry the role: invoice / vendor / payment / change); watch
polls the inbox and runs cycles as files change. The agent keeps a
ledger in the state dir (default <inbox>/.apshield-state) - see
apshield/monitor.py.

Exit codes: 0 = ran, no BLOCK-tier findings, full coverage;
1 = BLOCK-tier findings present; 2 = ran with NOT COVERED classes;
3 = could not run (missing or unreadable input) - a plain error,
never a traceback. Offline: this package contains no network code.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import detect, monitor
from .errors import IngestError
from .ingest import load_mapping_file, load_scan
from .report import build_report, exit_code, render_json, render_text
from .resolve import resolve_vendors

TALLY_DATE_FORMATS = [
    "%d/%m/%Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%Y-%m-%d",
    "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y",
]

# QuickBooks Online writes dates month-first (MM/DD/YYYY).
QUICKBOOKS_DATE_FORMATS = [
    "%m/%d/%Y", "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%m-%d-%Y",
    "%Y/%m/%d", "%d/%m/%Y",
]

# Zoho Books writes dates in the organisation's format, day-first
# in its home markets (DD/MM/YYYY, DD-MMM-YYYY).
ZOHO_DATE_FORMATS = [
    "%d/%m/%Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%Y-%m-%d",
    "%d-%m-%Y", "%Y/%m/%d",
]

# Xero bills exports write dates in the organisation's format,
# day-first in its home markets (DD/MM/YYYY, DD-MMM-YYYY).
XERO_DATE_FORMATS = [
    "%d/%m/%Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%Y-%m-%d",
    "%d-%m-%Y", "%Y/%m/%d",
]

PROFILE_DATE_FORMATS = {
    "tally": TALLY_DATE_FORMATS,
    "quickbooks": QUICKBOOKS_DATE_FORMATS,
    "zoho": ZOHO_DATE_FORMATS,
    "xero": XERO_DATE_FORMATS,
}


def _load_config(path: str | None) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestError(f"could not read config file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise IngestError(f"config file {path}: expected a JSON object.")
    return data


def _prepare(args) -> tuple[dict, dict]:
    """Config + mapping overrides, shared by scan / monitor / watch."""
    config = _load_config(args.config)
    if args.threshold:
        config["thresholds"] = args.threshold
    formats = PROFILE_DATE_FORMATS.get(args.profile)
    if formats and "date_formats" not in config:
        config["date_formats"] = formats
    overrides = load_mapping_file(Path(args.mapping)) if args.mapping else {}
    return config, overrides


def _add_scan_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help="JSON config (thresholds, windows, sizes)")
    parser.add_argument("--mapping", help="JSON column-mapping overrides")
    parser.add_argument("--profile",
                        choices=["generic", "tally", "quickbooks", "zoho",
                                 "xero"],
                        default="generic",
                        help="export profile (tally: Tally day-book / purchase "
                             "register shapes, Debit/Credit amount pair; "
                             "quickbooks: QuickBooks Online bills exports, "
                             "Line Amount column, month-first dates; "
                             "zoho: Zoho Books bills exports, Total (BCY) "
                             "amount column; xero: Xero bills exports, "
                             "Contact / Invoice Number / Total shapes)")
    parser.add_argument("--threshold", type=float, action="append", default=[],
                        help="approval threshold in major units (repeatable); "
                             "required for DET-3")


def _add_monitor_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("inbox", help="directory of CSV exports (file names "
                                      "carry the role: invoice/vendor/payment/change)")
    parser.add_argument("--state", help="state directory (default: "
                                        "<inbox>/.apshield-state)")
    parser.add_argument("--outbox", help="evidence-draft directory "
                                         "(default: <state>/outbox)")
    parser.add_argument("--resolutions", help="resolutions CSV "
                                              "(default: <state>/resolutions.csv, "
                                              "else <inbox>/resolutions.csv)")
    _add_scan_options(parser)


def _run_scan(args) -> int:
    try:
        config, overrides = _prepare(args)
        data = load_scan(
            Path(args.invoices),
            Path(args.vendors) if args.vendors else None,
            Path(args.payments) if args.payments else None,
            Path(args.changes) if args.changes else None,
            config, overrides)
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    resolution = resolve_vendors(data)
    results = detect.run_all(data, resolution)
    report = build_report(data, resolution, results)
    text = render_text(report)
    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "report.txt").write_text(text, encoding="utf-8")
        (out_dir / "report.json").write_text(render_json(report), encoding="utf-8")
        summary = report["summary"]
        print(f"AP Shield: {summary['block_findings']} BLOCK, "
              f"{summary['flag_findings']} FLAG finding(s); reports written to "
              f"{out_dir}/report.txt and {out_dir}/report.json")
    else:
        print(text, end="")
    return exit_code(report)


def _monitor_kwargs(args) -> tuple[Path, Path, dict]:
    inbox = Path(args.inbox)
    state_dir = Path(args.state) if args.state else inbox / ".apshield-state"
    config, overrides = _prepare(args)
    kwargs: dict = {
        "config": config,
        "mapping_overrides": overrides,
        "outbox_dir": Path(args.outbox) if args.outbox else None,
        "resolutions_path": Path(args.resolutions) if args.resolutions else None,
    }
    return inbox, state_dir, kwargs


def _run_monitor(args) -> int:
    try:
        inbox, state_dir, kwargs = _monitor_kwargs(args)
        report, code = monitor.run_cycle(inbox, state_dir, **kwargs)
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    if report.get("noop"):
        print(f"apshield monitor: no changes since cycle {report['cycle']} "
              f"({report['date']}); {report['open_findings']} open finding(s).")
        return 0
    print(monitor.render_cycle_text(report), end="")
    report_name = f"cycle-{report['cycle']:04d}.txt"
    print(f"Full report: {state_dir / 'reports' / report_name}")
    return code


def _run_watch(args) -> int:
    try:
        inbox, state_dir, kwargs = _monitor_kwargs(args)
    except IngestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    return monitor.watch(inbox, state_dir, interval=args.interval, **kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="apshield")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="scan CSV payables exports, offline")
    scan.add_argument("invoices", help="invoices CSV (required)")
    scan.add_argument("--vendors", help="vendor master CSV")
    scan.add_argument("--payments", help="payments CSV")
    scan.add_argument("--changes", help="vendor change-history CSV (gates DET-4)")
    scan.add_argument("--out", help="directory to write report.txt and report.json")
    _add_scan_options(scan)
    mon = sub.add_parser("monitor", help="run one monitoring-agent cycle "
                                         "over an inbox of CSV exports")
    _add_monitor_options(mon)
    wat = sub.add_parser("watch", help="poll an inbox and run monitor "
                                       "cycles as exports change")
    _add_monitor_options(wat)
    wat.add_argument("--interval", type=float, default=30.0,
                     help="poll interval in seconds (default 30)")
    args = parser.parse_args(argv)

    if args.command == "scan":
        return _run_scan(args)
    if args.command == "monitor":
        return _run_monitor(args)
    return _run_watch(args)


if __name__ == "__main__":
    raise SystemExit(main())
