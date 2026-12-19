"""DET-4 - Bank-detail change without verification. BLOCK tier.

A vendor's bank account changes in the master and a payment to the
new details follows within the risk window (default 30 days) with
no recorded out-of-band verification. Without change-history input
the class cannot run at all: NOT COVERED, stated prominently - a
CSV of invoices alone can never clear this class.
"""

from __future__ import annotations

from ..model import ClassResult, Finding, ScanData
from ..normalise import account_hash, account_mask
from ..resolve import Resolution


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    window = int(data.config.get("det4_window_days", 30))
    bank_changes = [c for c in data.changes if c.field_changed == "bank_account"]
    if not data.changes:
        return ClassResult(
            det="DET-4", coverage="not_covered",
            coverage_note="no vendor change-history input - bank-detail "
                          "changes cannot be checked at all. Supply a "
                          "change-history CSV (--changes) with old value, "
                          "new value and change date to cover this class.")
    if not bank_changes:
        return ClassResult(
            det="DET-4", coverage="covered",
            coverage_note="change history supplied; no bank-account "
                          "changes appear in it.")

    result = ClassResult(
        det="DET-4", coverage="covered",
        coverage_note=f"change-to-payment window {window} days; payments "
                      "come from the payments file and paid invoice rows.")

    # Payments per entity: (date, amount, hash, label)
    payments: list[tuple] = []
    for pay in data.payments:
        if pay.pay_date:
            payments.append((pay.entity_id, pay.pay_date, pay.amount_minor or 0,
                             pay.bank_hash, f"payments row {pay.row}"))
    for inv in data.invoices:
        pay_date = inv.payment_date or (inv.inv_date if inv.status == "paid" else None)
        if pay_date and inv.payable:
            payments.append((inv.entity_id, pay_date, inv.amount_minor or 0,
                             "", f"invoice row {inv.row} (paid)"))

    for chg in bank_changes:
        if chg.verified:
            result.suppressed["change_with_verification"] = \
                result.suppressed.get("change_with_verification", 0) + 1
            continue
        if chg.change_date is None:
            result.suppressed["change_without_date"] = \
                result.suppressed.get("change_without_date", 0) + 1
            continue
        new_hash = account_hash(chg.new_value)
        in_window = []
        for entity_id, pay_date, amount, pay_hash, label in payments:
            if entity_id != chg.entity_id:
                continue
            delta = (pay_date - chg.change_date).days
            if 0 <= delta <= window:
                # If the payment names an account, it must be the
                # NEW details; unnamed payments count (they went to
                # whatever the master then held).
                if pay_hash and new_hash and pay_hash != new_hash:
                    continue
                in_window.append((pay_date, amount, label))
        if not in_window:
            result.suppressed["change_without_payment_in_window"] = \
                result.suppressed.get("change_without_payment_in_window", 0) + 1
            continue
        in_window.sort()
        total = sum(amount for _, amount, _ in in_window)
        label = resolution.entity_label.get(chg.entity_id, chg.entity_id)
        result.findings.append(Finding(
            det="DET-4", tier="BLOCK",
            title=(f"Bank-detail change for {label} on "
                   f"{chg.change_date.isoformat()} was followed by "
                   f"{len(in_window)} payment(s) within {window} days with no "
                   "recorded out-of-band verification - verify through a "
                   "channel that predates the change request before paying "
                   "these details again"),
            rows=[{"file": chg.source_file, "row": chg.row,
                   "vendor": chg.vendor_ref, "field": "bank_account",
                   "old_masked": account_mask(chg.old_value),
                   "new_masked": account_mask(chg.new_value),
                   "change_date": chg.change_date.isoformat(),
                   "verified": False}],
            keys={"resolved_vendor": chg.entity_id,
                  "payments_in_window": [lbl for _, _, lbl in in_window],
                  "window_days": window},
            counter_evidence=[],
            money_at_risk_minor=total,
            currency=data.currency,
            first_row=chg.row,
        ))
    return result
