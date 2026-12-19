"""CLI: apshield scan <invoices.csv> [--vendors V] [--payments P]
[--changes C] [--config config.json] [--mapping mapping.json]
[--profile generic|tally] [--threshold AMOUNT ...] [--out DIR]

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

from . import detect
from .errors import IngestError
from .ingest import load_mapping_file, load_scan
from .report import build_report, exit_code, render_json, render_text
from .resolve import resolve_vendors

TALLY_DATE_FORMATS = [
    "%d/%m/%Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%Y-%m-%d",
    "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y",
]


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="apshield")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="scan CSV payables exports, offline")
    scan.add_argument("invoices", help="invoices CSV (required)")
    scan.add_argument("--vendors", help="vendor master CSV")
    scan.add_argument("--payments", help="payments CSV")
    scan.add_argument("--changes", help="vendor change-history CSV (gates DET-4)")
    scan.add_argument("--config", help="JSON config (thresholds, windows, sizes)")
    scan.add_argument("--mapping", help="JSON column-mapping overrides")
    scan.add_argument("--profile", choices=["generic", "tally"], default="generic",
                      help="export profile (tally: Tally day-book / purchase "
                           "register shapes, Debit/Credit amount pair)")
    scan.add_argument("--threshold", type=float, action="append", default=[],
                      help="approval threshold in major units (repeatable); "
                           "required for DET-3")
    scan.add_argument("--out", help="directory to write report.txt and report.json")
    args = parser.parse_args(argv)

    try:
        config = _load_config(args.config)
        if args.threshold:
            config["thresholds"] = args.threshold
        if args.profile == "tally" and "date_formats" not in config:
            config["date_formats"] = TALLY_DATE_FORMATS
        overrides = load_mapping_file(Path(args.mapping)) if args.mapping else {}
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


if __name__ == "__main__":
    raise SystemExit(main())
