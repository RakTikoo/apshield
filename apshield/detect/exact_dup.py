"""DET-1 - Exact duplicate invoice. BLOCK tier.

Same resolved vendor + same normalised invoice number on two or
more payable rows. A same-number match at candidate strength only
(a fuzzy vendor match) is FLAG - invoice numbers are only unique
per vendor, so the vendor resolution carries the tier.
"""

from __future__ import annotations

from collections import defaultdict

from ..model import ClassResult, Finding, ScanData
from ..resolve import Resolution
from .common import invoice_evidence

BLANK_DEGRADE_THRESHOLD = 0.05


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    total = len(data.invoices)
    blank = sum(1 for inv in data.invoices if not inv.invoice_no)
    blank_rate = (blank / total) if total else 0.0
    if blank_rate > BLANK_DEGRADE_THRESHOLD:
        result = ClassResult(
            det="DET-1", coverage="degraded",
            coverage_note=(
                f"invoice number blank on {blank} of {total} rows "
                f"({blank_rate:.0%}); matches on blank keys never fire."),
        )
    else:
        result = ClassResult(det="DET-1", coverage="covered",
                             coverage_note="invoice numbers present.")

    groups: dict[tuple[str, str], list] = defaultdict(list)
    for inv in data.invoices:
        if inv.invoice_no:
            groups[(inv.entity_id, inv.canonical_no)].append(inv)

    for (entity_id, canonical), rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        payable = [r for r in rows if r.payable]
        excluded = [r for r in rows if not r.payable and not r.is_credit]
        credits = [r for r in rows if r.is_credit]
        if len(payable) < 2:
            continue
        payable.sort(key=lambda r: (r.inv_date is None, r.inv_date or r.row, r.row))
        later = payable[1:]
        strength = resolution.strength(entity_id)
        tier = "BLOCK" if strength in {"tax_id", "bank", "name"} else "FLAG"
        counter: list[str] = []
        for r in credits:
            counter.append(
                f"row {r.row}: credit note with the same number - excluded "
                "from the cluster and listed as counter-evidence")
        for r in excluded:
            counter.append(
                f"row {r.row}: status {r.status} - excluded from the cluster")
        money = sum(r.amount_minor or 0 for r in later)
        result.findings.append(Finding(
            det="DET-1", tier=tier,
            title=(f"Invoice {payable[0].invoice_no_raw} from "
                   f"{resolution.entity_label.get(entity_id, entity_id)} appears "
                   f"{len(payable)} times with the same normalised number "
                   f"({canonical})"),
            rows=[invoice_evidence(r) for r in payable],
            keys={"resolved_vendor": entity_id,
                  "vendor_resolution": strength,
                  "normalised_number": canonical,
                  "occurrences": len(payable)},
            counter_evidence=counter,
            money_at_risk_minor=money,
            currency=data.currency,
            first_row=payable[0].row,
        ))
    return result
