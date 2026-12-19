"""DET-2 - Fuzzy duplicate (same payment, different paperwork).

BLOCK only when ALL of: same resolved vendor at name strength or
better, amounts exactly equal, dates within the configured window
(default 7 days), and normalised numbers at edit distance <= 1 or
in a prefix/suffix-extension relation. Near amounts (<= 0.5%) and
distance-2 numbers are FLAG only. The must-NOT-flag set - recurring
equal payments, partial payments, distinct service periods,
credit-note pairs - is suppressed structurally here, with the
reason recorded.
"""

from __future__ import annotations

from collections import defaultdict

from ..model import ClassResult, Finding, InvoiceRow, ScanData
from ..resolve import Resolution
from ..normalise import is_prefix_extension, levenshtein
from .common import invoice_evidence

NEAR_AMOUNT_RATIO = 0.005


def _periods_differ(a: InvoiceRow, b: InvoiceRow) -> bool:
    if a.period_label and b.period_label and a.period_label != b.period_label:
        return True
    if a.period_from and a.period_to and b.period_from and b.period_to:
        return (a.period_from, a.period_to) != (b.period_from, b.period_to)
    return False


def _cadence_of(group: list[InvoiceRow]) -> str:
    """Regular-cadence label for a same-vendor same-amount group of
    >= 3 dated rows, else ''."""
    dated = sorted((r for r in group if r.inv_date), key=lambda r: r.inv_date)
    if len(dated) < 3:
        return ""
    gaps = [(dated[i + 1].inv_date - dated[i].inv_date).days
            for i in range(len(dated) - 1)]
    if all(6 <= g <= 8 for g in gaps):
        return "weekly"
    if all(13 <= g <= 15 for g in gaps):
        return "fortnightly"
    if all(25 <= g <= 35 for g in gaps) and max(gaps) - min(gaps) <= 7:
        return "monthly"
    if all(g >= 25 for g in gaps):
        return "regular (>=25 days apart)"
    return ""


def _partial_payment_reason(a: InvoiceRow, b: InvoiceRow,
                            rows: list[InvoiceRow]) -> str:
    if a.po_ref and a.po_ref == b.po_ref and (a.part_payment or b.part_payment):
        return "shared PO reference with a part-payment marker"
    total = (a.amount_minor or 0) + (b.amount_minor or 0)
    for third in rows:
        if third is a or third is b or not third.payable:
            continue
        if third.amount_minor != total:
            continue
        if a.po_ref and third.po_ref == a.po_ref:
            return f"the two amounts sum to row {third.row} on the same PO - part payments"
        if b.po_ref and third.po_ref == b.po_ref:
            return f"the two amounts sum to row {third.row} on the same PO - part payments"
        if third.canonical_no in {a.canonical_no, b.canonical_no}:
            return f"the two amounts sum to row {third.row} with the same invoice number - part payments"
    return ""


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    window = int(data.config.get("det2_window_days", 7))
    result = ClassResult(
        det="DET-2", coverage="covered",
        coverage_note=f"date window {window} days; BLOCK needs exact amounts "
                      "and edit distance <= 1.")

    by_entity: dict[str, list[InvoiceRow]] = defaultdict(list)
    for inv in data.invoices:
        if inv.payable and inv.invoice_no:
            by_entity[inv.entity_id].append(inv)

    for entity_id, rows in sorted(by_entity.items()):
        strength = resolution.strength(entity_id)
        amount_groups: dict[int, list[InvoiceRow]] = defaultdict(list)
        for r in rows:
            amount_groups[r.amount_minor].append(r)
        cadence_by_amount = {amt: _cadence_of(g) for amt, g in amount_groups.items()}

        rows_sorted = sorted(rows, key=lambda r: r.row)
        for i in range(len(rows_sorted)):
            for j in range(i + 1, len(rows_sorted)):
                a, b = rows_sorted[i], rows_sorted[j]
                if a.canonical_no == b.canonical_no:
                    continue  # DET-1's ground
                if a.inv_date is None or b.inv_date is None:
                    continue
                delta = abs((a.inv_date - b.inv_date).days)
                if delta > window:
                    continue
                if _periods_differ(a, b):
                    result.suppressed["distinct_service_periods"] = \
                        result.suppressed.get("distinct_service_periods", 0) + 1
                    continue
                cadence = cadence_by_amount.get(a.amount_minor, "") \
                    if a.amount_minor == b.amount_minor else ""
                if cadence:
                    result.suppressed[f"recurring_{cadence.split(' ')[0]}"] = \
                        result.suppressed.get(f"recurring_{cadence.split(' ')[0]}", 0) + 1
                    continue
                partial = _partial_payment_reason(a, b, rows)
                if partial:
                    result.suppressed["partial_payments"] = \
                        result.suppressed.get("partial_payments", 0) + 1
                    continue

                distance = levenshtein(a.canonical_no, b.canonical_no, cap=3)
                extension = is_prefix_extension(a.canonical_no, b.canonical_no)
                exact_amount = a.amount_minor == b.amount_minor
                near_amount = False
                if not exact_amount:
                    bigger = max(abs(a.amount_minor), abs(b.amount_minor))
                    near_amount = bigger > 0 and \
                        abs(a.amount_minor - b.amount_minor) <= bigger * NEAR_AMOUNT_RATIO

                block_shape = (
                    exact_amount and (distance <= 1 or extension)
                    and strength in {"tax_id", "bank", "name"})
                flag_shape = (
                    (exact_amount and (distance <= 2 or extension))
                    or (near_amount and (distance <= 1 or extension)))
                if not (block_shape or flag_shape):
                    continue
                tier = "BLOCK" if block_shape else "FLAG"
                relation = ("prefix/suffix extension" if extension
                            else f"edit distance {distance}")
                result.findings.append(Finding(
                    det="DET-2", tier=tier,
                    title=(f"Possible duplicate payment: invoices "
                           f"{a.invoice_no_raw} and {b.invoice_no_raw} from "
                           f"{resolution.entity_label.get(entity_id, entity_id)} - "
                           f"same vendor, {'equal' if exact_amount else 'near-equal'} "
                           f"amounts, {delta} day(s) apart, numbers related by {relation}"),
                    rows=[invoice_evidence(a), invoice_evidence(b)],
                    keys={"resolved_vendor": entity_id,
                          "vendor_resolution": strength,
                          "edit_distance": distance,
                          "prefix_extension": extension,
                          "date_delta_days": delta,
                          "amount_delta_minor": abs(a.amount_minor - b.amount_minor),
                          "recurrence_check": "no regular cadence found"},
                    counter_evidence=[],
                    money_at_risk_minor=min(a.amount_minor, b.amount_minor),
                    currency=data.currency,
                    first_row=a.row,
                ))
    return result
