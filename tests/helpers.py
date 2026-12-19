"""Shared test helpers: write CSVs to a temp dir, run the pipeline
in-process, hand back the report dict + per-class results."""

from __future__ import annotations

import tempfile
from pathlib import Path

from apshield import detect
from apshield.ingest import load_scan
from apshield.report import build_report
from apshield.resolve import resolve_vendors

INVOICE_HEADER = "vendor,invoice_no,date,amount,status,po_ref,period_label,delivery_ref,payment_date,marker\n"
VENDOR_HEADER = "vendor_key,name,tax_id,bank_account,email,phone,city,remit_name,created\n"
CHANGE_HEADER = "vendor,field,old_value,new_value,date,verified\n"
PAYMENT_HEADER = "vendor,date,amount,bank_account\n"


def write(folder: Path, name: str, content: str) -> Path:
    path = folder / name
    path.write_text(content, encoding="utf-8")
    return path


def run_scan(invoices: str, vendors: str | None = None,
             payments: str | None = None, changes: str | None = None,
             config: dict | None = None, header: str = INVOICE_HEADER):
    folder = Path(tempfile.mkdtemp(prefix="apshield-test-"))
    inv = write(folder, "invoices.csv", header + invoices)
    ven = write(folder, "vendors.csv", VENDOR_HEADER + vendors) if vendors is not None else None
    pay = write(folder, "payments.csv", PAYMENT_HEADER + payments) if payments is not None else None
    chg = write(folder, "changes.csv", CHANGE_HEADER + changes) if changes is not None else None
    data = load_scan(inv, ven, pay, chg, config or {}, {})
    resolution = resolve_vendors(data)
    results = detect.run_all(data, resolution)
    report = build_report(data, resolution, results)
    by_det = {r.det: r for r in results}
    return report, by_det


def findings(by_det: dict, det: str, tier: str | None = None) -> list:
    out = by_det[det].findings
    if tier:
        out = [f for f in out if f.tier == tier]
    return out
