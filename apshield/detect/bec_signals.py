"""DET-7 - BEC signals. FLAG only, permanently, never an accusation.

Signals: a vendor contact email domain changing to a lookalike of
the domain on file; a remit-to name that differs from the vendor's
legal name; a first payment to a newly created vendor above a
configured size within days of creation. Findings name patterns
and fields - never a person, never a verdict about intent.

Abstains: a domain change carrying a verification record produces
no finding; free-mail domains are never treated as lookalikes of
themselves (a recorded blind spot, not a flag).
"""

from __future__ import annotations

from ..model import ClassResult, Finding, ScanData
from ..normalise import (
    FREE_MAIL_DOMAINS,
    levenshtein,
    name_tokens,
    normalise_domain,
    token_set_ratio,
)
from ..resolve import Resolution


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    label = resolution.entity_label.get
    findings: list[Finding] = []
    ran_any = False

    # --- lookalike domain changes (from change history) -----------------
    email_changes = [c for c in data.changes if c.field_changed == "contact_email"]
    for chg in email_changes:
        old_domain = normalise_domain(chg.old_value)
        new_domain = normalise_domain(chg.new_value)
        if not old_domain or not new_domain or old_domain == new_domain:
            continue
        ran_any = True
        if chg.verified:
            continue  # abstain: verified change, recorded by DET-4's record too
        if old_domain in FREE_MAIL_DOMAINS and new_domain in FREE_MAIL_DOMAINS:
            continue  # free-mail blind spot: recorded, never flagged
        distance = levenshtein(old_domain, new_domain, cap=2)
        if distance <= 2:
            findings.append(Finding(
                det="DET-7", tier="FLAG",
                title=(f"Lookalike domain change for "
                       f"{label(chg.entity_id, chg.entity_id)}: contact domain "
                       f"changed from {old_domain} to {new_domain} (edit "
                       f"distance {distance}) with no verification record - "
                       "route through out-of-band verification before paying"),
                rows=[{"file": chg.source_file, "row": chg.row,
                       "vendor": chg.vendor_ref, "old_domain": old_domain,
                       "new_domain": new_domain, "verified": False}],
                keys={"resolved_vendor": chg.entity_id,
                      "edit_distance": distance, "signal": "lookalike_domain"},
                counter_evidence=[],
                money_at_risk_minor=0, currency=data.currency,
                first_row=chg.row))

    # --- remit-to name differs from legal name ---------------------------
    remit_checked = 0
    for rec in data.vendors:
        if not rec.remit_name_norm or not rec.name_norm:
            continue
        remit_checked += 1
        ratio = token_set_ratio(name_tokens(rec.remit_name_norm),
                                name_tokens(rec.name_norm))
        if ratio < 0.5:
            findings.append(Finding(
                det="DET-7", tier="FLAG",
                title=(f"Remit-to name differs from legal name for "
                       f"{rec.name_raw}: payments are directed to a name "
                       f"sharing few tokens with the vendor's legal name "
                       f"(similarity {ratio:.2f}) - confirm the payee name "
                       "out-of-band"),
                rows=[{"file": rec.source_file, "row": rec.row,
                       "vendor_key": rec.vendor_key, "name": rec.name_raw,
                       "remit_similarity": round(ratio, 3)}],
                keys={"vendor_key": rec.vendor_key,
                      "remit_similarity": round(ratio, 3),
                      "signal": "remit_name_mismatch"},
                counter_evidence=[],
                money_at_risk_minor=0, currency=data.currency,
                first_row=rec.row))
    if remit_checked:
        ran_any = True

    # --- first payment to a new vendor, large and fast -------------------
    big_major = float(data.config.get("new_vendor_big_payment", 100000))
    within_days = int(data.config.get("new_vendor_days", 7))
    big_minor = int(round(big_major * 100))
    created_of = {rec.entity_id: rec.created for rec in data.vendors if rec.created}
    if created_of:
        ran_any = True
        for inv in data.invoices:
            created = created_of.get(inv.entity_id)
            if not created or not inv.payable or inv.inv_date is None:
                continue
            age = (inv.inv_date - created).days
            if 0 <= age <= within_days and (inv.amount_minor or 0) >= big_minor:
                findings.append(Finding(
                    det="DET-7", tier="FLAG",
                    title=(f"First payments to a new vendor: invoice "
                           f"{inv.invoice_no_raw} to "
                           f"{label(inv.entity_id, inv.entity_id)} is dated "
                           f"{age} day(s) after the vendor was created and is "
                           f"at or above the configured large-payment size "
                           f"{big_major:,.0f}"),
                    rows=[{"file": inv.source_file, "row": inv.row,
                           "vendor": inv.vendor_ref,
                           "invoice_no": inv.invoice_no_raw,
                           "amount_minor": inv.amount_minor,
                           "vendor_created": created.isoformat()}],
                    keys={"resolved_vendor": inv.entity_id,
                          "vendor_age_days": age, "signal": "new_vendor_large"},
                    counter_evidence=[],
                    money_at_risk_minor=inv.amount_minor or 0,
                    currency=data.currency, first_row=inv.row))
                break  # one finding per vendor is the signal

    if not ran_any:
        return ClassResult(
            det="DET-7", coverage="not_covered",
            coverage_note="the export carries no vendor contact/remit "
                          "fields and no email change history - BEC signal "
                          "detection cannot run. In CSV-only mode BEC "
                          "defence rests on DET-4's change discipline, "
                          "not on signal detection.")
    result = ClassResult(det="DET-7", coverage="covered",
                         coverage_note="contact/remit signals checked where "
                                       "the export carries them.")
    result.findings = findings
    return result
