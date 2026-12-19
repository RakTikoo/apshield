"""DET-3 - Split-invoice evasion. FLAG only, always.

Same resolved vendor, a window of invoices each under a configured
approval threshold whose sum crosses it, or two invoices sharing a
PO whose combined amount crosses it. The class cannot fire on a
guessed threshold: none configured -> NOT COVERED.
"""

from __future__ import annotations

from collections import defaultdict

from ..model import ClassResult, Finding, InvoiceRow, ScanData
from ..resolve import Resolution
from .common import invoice_evidence

MIN_UNDER_FRACTION = 0.4   # an amount below 40% of the threshold is not "just under" it
MAX_SUM_MULTIPLE = 2.5     # a cluster summing past 2.5x the threshold is a different shape


def _thresholds_minor(data: ScanData) -> list[int]:
    raw = data.config.get("thresholds") or []
    return sorted({int(round(float(t) * 100)) for t in raw if float(t) > 0})


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    thresholds = _thresholds_minor(data)
    if not thresholds:
        return ClassResult(
            det="DET-3", coverage="not_covered",
            coverage_note="no approval threshold configured - the class "
                          "cannot fire on a guessed threshold. Configure "
                          "'thresholds' (major units) to cover it.")

    result = ClassResult(
        det="DET-3", coverage="covered",
        coverage_note=f"approval thresholds used: "
                      f"{[t // 100 for t in thresholds]} (major units).")
    seen_sets: set[frozenset] = set()

    def emit(entity_id: str, rows: list[InvoiceRow], threshold: int,
             shape: str) -> None:
        key = frozenset(r.row for r in rows)
        if key in seen_sets:
            return
        seen_sets.add(key)
        # Staged billing: every row carries its own delivery
        # reference, or every row is marked staged -> suppressed.
        if all(r.delivery_ref for r in rows) and \
                len({r.delivery_ref for r in rows}) == len(rows):
            result.suppressed["staged_distinct_delivery_refs"] = \
                result.suppressed.get("staged_distinct_delivery_refs", 0) + 1
            return
        if all(r.staged for r in rows):
            result.suppressed["staged_billing_markers"] = \
                result.suppressed.get("staged_billing_markers", 0) + 1
            return
        total = sum(r.amount_minor or 0 for r in rows)
        result.findings.append(Finding(
            det="DET-3", tier="FLAG",
            title=(f"Split-invoice pattern ({shape}): {len(rows)} invoices from "
                   f"{resolution.entity_label.get(entity_id, entity_id)} each under "
                   f"the approval threshold {threshold // 100}, summing to "
                   f"{total // 100} - the aggregate belongs in front of the approver"),
            rows=[invoice_evidence(r) for r in rows],
            keys={"resolved_vendor": entity_id, "threshold_minor": threshold,
                  "aggregate_minor": total, "shape": shape,
                  "distances_under_minor": [threshold - (r.amount_minor or 0) for r in rows]},
            counter_evidence=[],
            money_at_risk_minor=total,
            currency=data.currency,
            first_row=min(r.row for r in rows),
        ))

    by_entity: dict[str, list[InvoiceRow]] = defaultdict(list)
    for inv in data.invoices:
        if inv.payable and inv.inv_date:
            by_entity[inv.entity_id].append(inv)

    for entity_id, rows in sorted(by_entity.items()):
        rows.sort(key=lambda r: (r.inv_date, r.row))
        for threshold in thresholds:
            under = [r for r in rows
                     if r.amount_minor is not None
                     and MIN_UNDER_FRACTION * threshold <= r.amount_minor < threshold]
            # Rolling 7-day windows anchored at each invoice date.
            for anchor in under:
                window_rows = [r for r in under
                               if 0 <= (r.inv_date - anchor.inv_date).days <= 6]
                if len(window_rows) < 3:
                    continue
                total = sum(r.amount_minor or 0 for r in window_rows)
                if threshold < total <= MAX_SUM_MULTIPLE * threshold:
                    emit(entity_id, window_rows, threshold, "rolling 7-day window")
            # Same-PO pairs crossing the threshold.
            by_po: dict[str, list[InvoiceRow]] = defaultdict(list)
            for r in rows:
                if r.po_ref:
                    by_po[r.po_ref].append(r)
            for po_rows in by_po.values():
                under_po = [r for r in po_rows
                            if r.amount_minor is not None and r.amount_minor < threshold]
                if len(under_po) >= 2:
                    total = sum(r.amount_minor or 0 for r in under_po)
                    if threshold < total <= MAX_SUM_MULTIPLE * threshold:
                        emit(entity_id, under_po, threshold, f"shared PO {po_rows[0].po_ref}")
    return result
