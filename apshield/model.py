"""Data model: normalised rows in, findings out. Plain dataclasses,
no behaviour beyond display helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class InvoiceRow:
    source_file: str
    row: int  # CSV line number (header is row 1)
    vendor_ref: str  # vendor key or name exactly as exported
    invoice_no_raw: str
    invoice_no: str  # normalised
    canonical_no: str  # normalised + proven series prefix stripped
    inv_date: date | None
    amount_minor: int | None  # None = unparseable, excluded from matching
    currency: str
    status: str  # open | paid | void | credit_note | other
    part_payment: bool
    po_ref: str
    period_from: date | None
    period_to: date | None
    period_label: str
    delivery_ref: str
    staged: bool
    payment_date: date | None
    entity_id: str = ""  # filled by vendor resolution

    @property
    def is_void(self) -> bool:
        return self.status == "void"

    @property
    def is_credit(self) -> bool:
        return self.status == "credit_note"

    @property
    def payable(self) -> bool:
        return not self.is_void and not self.is_credit and self.amount_minor is not None


@dataclass
class VendorRecord:
    source_file: str
    row: int
    vendor_key: str
    name_raw: str
    name_norm: str
    tax_id: str  # normalised, "" if absent
    bank_hash: str
    bank_mask: str
    email_domain: str
    phone: str
    city: str
    remit_name_norm: str
    created: date | None
    active: bool
    entity_id: str = ""  # filled by vendor resolution


@dataclass
class PaymentRow:
    source_file: str
    row: int
    vendor_ref: str
    pay_date: date | None
    amount_minor: int | None
    bank_hash: str
    bank_mask: str
    entity_id: str = ""


@dataclass
class ChangeRecord:
    source_file: str
    row: int
    vendor_ref: str
    field_changed: str  # bank_account | contact_email | email_domain | other
    old_value: str
    new_value: str
    change_date: date | None
    verified: bool
    entity_id: str = ""


@dataclass
class Finding:
    det: str  # DET-1 .. DET-7
    tier: str  # BLOCK | FLAG
    title: str
    rows: list[dict]  # evidence rows (JSON-ready)
    keys: dict  # normalised keys / scores that fired
    counter_evidence: list[str]
    money_at_risk_minor: int
    currency: str
    first_row: int

    def sort_key(self) -> tuple:
        tier_rank = 0 if self.tier == "BLOCK" else 1
        return (tier_rank, -self.money_at_risk_minor, self.first_row, self.det)


@dataclass
class ClassResult:
    det: str
    coverage: str  # covered | degraded | not_covered
    coverage_note: str
    findings: list[Finding] = field(default_factory=list)
    suppressed: dict[str, int] = field(default_factory=dict)


@dataclass
class ScanData:
    invoices: list[InvoiceRow]
    vendors: list[VendorRecord]
    payments: list[PaymentRow]
    changes: list[ChangeRecord]
    files: dict[str, str]  # role -> file name as given
    parse_issues: dict[str, int]
    currency: str
    config: dict
