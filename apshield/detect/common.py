"""Shared evidence helpers for the detection classes."""

from __future__ import annotations

from ..model import InvoiceRow


def invoice_evidence(inv: InvoiceRow) -> dict:
    return {
        "file": inv.source_file,
        "row": inv.row,
        "vendor": inv.vendor_ref,
        "invoice_no": inv.invoice_no_raw,
        "normalised_no": inv.canonical_no,
        "date": inv.inv_date.isoformat() if inv.inv_date else "",
        "amount_minor": inv.amount_minor,
        "status": inv.status,
    }


def fmt_major(amount_minor: int, currency: str = "") -> str:
    sign = "-" if amount_minor < 0 else ""
    value = abs(amount_minor)
    text = f"{sign}{value // 100:,}.{value % 100:02d}"
    return f"{currency} {text}".strip()
