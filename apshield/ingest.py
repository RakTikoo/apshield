"""CSV ingest: explicit column mapping, never a silent guess.

Five shipped profiles (generic, tally, quickbooks, zoho, xero) map
common export headers to canonical fields; a firm may override
with a mapping file. A file that lacks the columns a role needs
fails cleanly (IngestError) for required roles, or marks classes
NOT COVERED for optional ones. Bank accounts are masked at
ingest: the scanner keeps only the last 4 plus a salted hash.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .errors import IngestError
from .model import ChangeRecord, InvoiceRow, PaymentRow, ScanData, VendorRecord
from .normalise import (
    account_hash,
    account_mask,
    normalise_domain,
    normalise_invoice_number,
    normalise_name,
    normalise_tax_id,
    parse_amount_minor,
    parse_date,
)

# Canonical field -> accepted header aliases (compared after header
# normalisation: lowercase, non-alphanumerics removed).
ALIASES: dict[str, dict[str, list[str]]] = {
    "invoices": {
        "vendor": ["vendor", "vendorname", "supplier", "suppliername", "party",
                   "partyname", "particulars", "vendorid", "vendorcode",
                   "contact", "contactname"],
        "invoice_no": ["invoiceno", "invoicenumber", "billno", "billnumber",
                       "vchno", "voucherno", "documentno", "docno", "invno",
                       "invoiceref", "reference", "refno"],
        "date": ["date", "invoicedate", "billdate", "vchdate", "voucherdate",
                 "docdate"],
        "amount": ["amount", "total", "invoiceamount", "billamount",
                   "grandtotal", "netamount", "value", "lineamount",
                   "totalbcy"],
        "debit": ["debit", "debitamount", "dramount"],
        "credit": ["credit", "creditamount", "cramount"],
        "currency": ["currency", "curr", "ccy", "currencycode"],
        "status": ["status", "invoicestatus", "paymentstatus",
                   "billstatus"],
        "po_ref": ["po", "poref", "ponumber", "pono", "poreference",
                   "purchaseorder", "orderno", "orderreference"],
        "period_from": ["periodfrom", "servicefrom", "fromdate", "startdate"],
        "period_to": ["periodto", "serviceto", "todate", "enddate"],
        "period_label": ["period", "periodlabel", "serviceperiod",
                         "billingperiod", "month"],
        "delivery_ref": ["deliveryref", "deliveryreference", "grn", "grnno",
                         "challan", "challanno", "docketno"],
        "payment_date": ["paymentdate", "paiddate", "paydate"],
        "part_payment": ["partpayment", "ispartpayment", "partial"],
        "marker": ["marker", "notes", "narration", "remarks", "memo"],
    },
    "vendors": {
        "vendor_key": ["vendorkey", "vendorid", "vendorcode", "code", "id",
                       "vendor", "supplierid", "suppliercode"],
        "name": ["name", "vendorname", "suppliername", "partyname",
                 "legalname", "vendor", "supplier"],
        "tax_id": ["taxid", "gstin", "pan", "vat", "ein", "taxnumber",
                   "gstinno", "panno", "vatno", "registrationno"],
        "bank_account": ["bankaccount", "accountno", "accountnumber",
                         "bankaccountno", "iban", "acctno"],
        "email": ["email", "emailaddress", "contactemail", "mail"],
        "phone": ["phone", "telephone", "mobile", "contactno"],
        "city": ["city", "town", "location"],
        "remit_name": ["remittoname", "remitname", "payeename", "beneficiary",
                       "beneficiaryname"],
        "created": ["created", "createddate", "createdon", "onboarded"],
        "active": ["active", "isactive", "enabled"],
    },
    "payments": {
        "vendor": ["vendor", "vendorname", "supplier", "partyname",
                   "vendorid", "vendorcode", "particulars"],
        "date": ["date", "paymentdate", "paiddate", "paydate"],
        "amount": ["amount", "paidamount", "paymentamount", "total"],
        "bank_account": ["bankaccount", "accountno", "paidtoaccount",
                         "accountnumber", "iban"],
    },
    "changes": {
        "vendor": ["vendor", "vendorname", "vendorid", "vendorcode",
                   "supplier", "partyname"],
        "field": ["field", "fieldchanged", "changedfield", "attribute"],
        "old_value": ["oldvalue", "old", "previousvalue", "fromvalue"],
        "new_value": ["newvalue", "new", "currentvalue", "tovalue"],
        "date": ["date", "changedate", "changedon", "effectivedate"],
        "verified": ["verified", "verification", "verifiedflag",
                     "outofbandverified", "confirmed"],
    },
}

# Tally exports put the party name in "Particulars" and the voucher
# number in "Vch No." - both are in the alias lists above; the tally
# profile additionally treats a Debit/Credit pair as the amount.
# QuickBooks Online bills exports carry the amount in "Line Amount"
# (Bill No. / Vendor / Bill Date / Memo are the other headers) and
# write dates month-first. Zoho Books bills exports carry the
# amount in "Total (BCY)" - never "Balance (BCY)", which is only
# what is still owed - with "Bill Status" and "Currency Code"
# headers. Xero bills exports name the supplier "Contact" and carry
# the bill amount in "Total" (never "Amount Due", which is only what
# is still owed) with "Invoice Number" / "Invoice Date" / "Status".
# All of those headers are in the alias lists above; the quickbooks,
# zoho and xero profiles additionally set the date formats each
# system writes (see cli.py).
PROFILES = ("generic", "tally", "quickbooks", "zoho", "xero")


def _header_key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (header or "").lower())


def _build_column_map(fieldnames: list[str], role: str,
                      overrides: dict[str, str] | None) -> dict[str, str]:
    """canonical field -> actual CSV header."""
    by_key: dict[str, str] = {}
    for fn in fieldnames:
        by_key.setdefault(_header_key(fn), fn)
    mapping: dict[str, str] = {}
    overrides = overrides or {}
    for field, aliases in ALIASES[role].items():
        if field in overrides:
            wanted = _header_key(overrides[field])
            if wanted in by_key:
                mapping[field] = by_key[wanted]
            continue
        for alias in aliases:
            if alias in by_key:
                mapping[field] = by_key[alias]
                break
    return mapping


def _read_csv(path: Path, role: str) -> tuple[list[str], list[dict]]:
    if not path.exists():
        raise IngestError(f"{role} file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise IngestError(f"could not read {role} file {path}: {exc}") from exc
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise IngestError(f"{role} file is empty: {path}")
    try:
        dialect = csv.Sniffer().sniff(lines[0] + "\n" + (lines[1] if len(lines) > 1 else ""),
                                      delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(lines, dialect=dialect)
    if not reader.fieldnames:
        raise IngestError(f"{role} file has no header row: {path}")
    rows = []
    for i, raw in enumerate(reader, start=2):
        if raw is None:
            continue
        if all(v is None or str(v).strip() == "" for v in raw.values()):
            continue
        rows.append((i, raw))
    return reader.fieldnames, rows


def _get(raw: dict, mapping: dict[str, str], field: str) -> str:
    header = mapping.get(field)
    if header is None:
        return ""
    value = raw.get(header)
    return "" if value is None else str(value).strip()


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"y", "yes", "true", "1", "verified", "done"}


def _status(raw_status: str, marker: str) -> tuple[str, bool]:
    s = (raw_status or "").lower()
    m = (marker or "").lower()
    part = ("part" in s) or ("part" in m and "pay" in m) or s in {"partial"}
    if "void" in s or "cancel" in s:
        return "void", part
    if "credit" in s:
        return "credit_note", part
    if "paid" in s:
        return "paid", part
    if s:
        return "open" if s in {"open", "unpaid", "due", "pending"} else "other", part
    return "open", part


def load_invoices(path: Path, config: dict, overrides: dict | None,
                  issues: dict[str, int]) -> list[InvoiceRow]:
    fieldnames, raw_rows = _read_csv(path, "invoices")
    mapping = _build_column_map(fieldnames, "invoices", overrides)
    for required in ("vendor", "invoice_no", "date"):
        if required not in mapping:
            raise IngestError(
                f"invoices file {path.name}: no column found for "
                f"'{required}' (looked for: {', '.join(ALIASES['invoices'][required][:5])}...). "
                "Add a mapping file with --mapping or rename the column.")
    if "amount" not in mapping and not ("debit" in mapping and "credit" in mapping):
        raise IngestError(
            f"invoices file {path.name}: no amount column found "
            "(need an amount column, or debit+credit columns).")
    formats = config.get("date_formats")
    default_currency = str(config.get("currency", "")).upper()
    rows: list[InvoiceRow] = []
    for line_no, raw in raw_rows:
        currency = (_get(raw, mapping, "currency") or default_currency).upper()
        if "amount" in mapping:
            amount = parse_amount_minor(_get(raw, mapping, "amount"), currency)
        else:
            debit = parse_amount_minor(_get(raw, mapping, "debit"), currency) or 0
            credit = parse_amount_minor(_get(raw, mapping, "credit"), currency) or 0
            amount = debit - credit
            if amount == 0 and not _get(raw, mapping, "debit") and not _get(raw, mapping, "credit"):
                amount = None
        if amount is None:
            issues["amount_unparseable"] = issues.get("amount_unparseable", 0) + 1
        inv_date = parse_date(_get(raw, mapping, "date"), formats)
        if inv_date is None:
            issues["date_unparseable"] = issues.get("date_unparseable", 0) + 1
        status, part = _status(_get(raw, mapping, "status"),
                               _get(raw, mapping, "marker"))
        if _truthy(_get(raw, mapping, "part_payment")):
            part = True
        marker_text = _get(raw, mapping, "marker").lower()
        staged = "staged" in marker_text or "milestone" in marker_text
        invoice_no = _get(raw, mapping, "invoice_no")
        rows.append(InvoiceRow(
            source_file=path.name,
            row=line_no,
            vendor_ref=_get(raw, mapping, "vendor"),
            invoice_no_raw=invoice_no,
            invoice_no=normalise_invoice_number(invoice_no),
            canonical_no="",  # per-vendor series pass happens in resolve
            inv_date=inv_date,
            amount_minor=amount,
            currency=currency,
            status=status,
            part_payment=part,
            po_ref=_get(raw, mapping, "po_ref"),
            period_from=parse_date(_get(raw, mapping, "period_from"), formats),
            period_to=parse_date(_get(raw, mapping, "period_to"), formats),
            period_label=_get(raw, mapping, "period_label"),
            delivery_ref=_get(raw, mapping, "delivery_ref"),
            staged=staged,
            payment_date=parse_date(_get(raw, mapping, "payment_date"), formats),
        ))
    if not rows:
        raise IngestError(f"invoices file {path.name}: no data rows found.")
    return rows


def load_vendors(path: Path, config: dict, overrides: dict | None) -> list[VendorRecord]:
    fieldnames, raw_rows = _read_csv(path, "vendors")
    mapping = _build_column_map(fieldnames, "vendors", overrides)
    if "name" not in mapping:
        raise IngestError(
            f"vendors file {path.name}: no vendor name column found.")
    formats = config.get("date_formats")
    records: list[VendorRecord] = []
    for line_no, raw in raw_rows:
        name = _get(raw, mapping, "name")
        account = _get(raw, mapping, "bank_account")
        email = _get(raw, mapping, "email")
        active_raw = _get(raw, mapping, "active")
        records.append(VendorRecord(
            source_file=path.name,
            row=line_no,
            vendor_key=_get(raw, mapping, "vendor_key") or name,
            name_raw=name,
            name_norm=normalise_name(name),
            tax_id=normalise_tax_id(_get(raw, mapping, "tax_id")),
            bank_hash=account_hash(account),
            bank_mask=account_mask(account),
            email_domain=normalise_domain(email),
            phone=re.sub(r"\D", "", _get(raw, mapping, "phone")),
            city=normalise_name(_get(raw, mapping, "city")),
            remit_name_norm=normalise_name(_get(raw, mapping, "remit_name")),
            created=parse_date(_get(raw, mapping, "created"), formats),
            active=(active_raw.lower() not in {"no", "false", "0", "inactive"}),
        ))
    return records


def load_payments(path: Path, config: dict, overrides: dict | None) -> list[PaymentRow]:
    fieldnames, raw_rows = _read_csv(path, "payments")
    mapping = _build_column_map(fieldnames, "payments", overrides)
    if "vendor" not in mapping or "date" not in mapping:
        raise IngestError(
            f"payments file {path.name}: needs vendor and date columns.")
    formats = config.get("date_formats")
    currency = str(config.get("currency", "")).upper()
    rows: list[PaymentRow] = []
    for line_no, raw in raw_rows:
        account = _get(raw, mapping, "bank_account")
        rows.append(PaymentRow(
            source_file=path.name,
            row=line_no,
            vendor_ref=_get(raw, mapping, "vendor"),
            pay_date=parse_date(_get(raw, mapping, "date"), formats),
            amount_minor=parse_amount_minor(_get(raw, mapping, "amount"), currency),
            bank_hash=account_hash(account),
            bank_mask=account_mask(account),
        ))
    return rows


def load_changes(path: Path, config: dict, overrides: dict | None) -> list[ChangeRecord]:
    fieldnames, raw_rows = _read_csv(path, "changes")
    mapping = _build_column_map(fieldnames, "changes", overrides)
    if "vendor" not in mapping or "field" not in mapping:
        raise IngestError(
            f"changes file {path.name}: needs vendor and field columns.")
    formats = config.get("date_formats")
    rows: list[ChangeRecord] = []
    for line_no, raw in raw_rows:
        field_raw = _get(raw, mapping, "field").lower()
        if "bank" in field_raw or "account" in field_raw or "iban" in field_raw:
            field = "bank_account"
        elif "mail" in field_raw or "domain" in field_raw:
            field = "contact_email"
        else:
            field = "other"
        rows.append(ChangeRecord(
            source_file=path.name,
            row=line_no,
            vendor_ref=_get(raw, mapping, "vendor"),
            field_changed=field,
            old_value=_get(raw, mapping, "old_value"),
            new_value=_get(raw, mapping, "new_value"),
            change_date=parse_date(_get(raw, mapping, "date"), formats),
            verified=_truthy(_get(raw, mapping, "verified")),
        ))
    return rows


def load_mapping_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestError(f"could not read mapping file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise IngestError(f"mapping file {path}: expected a JSON object.")
    return data


def load_scan(invoices_path: Path, vendors_path: Path | None,
              payments_path: Path | None, changes_path: Path | None,
              config: dict, mapping_overrides: dict | None) -> ScanData:
    overrides = mapping_overrides or {}
    issues: dict[str, int] = {}
    invoices = load_invoices(invoices_path, config, overrides.get("invoices"), issues)
    vendors = (load_vendors(vendors_path, config, overrides.get("vendors"))
               if vendors_path else [])
    payments = (load_payments(payments_path, config, overrides.get("payments"))
                if payments_path else [])
    changes = (load_changes(changes_path, config, overrides.get("changes"))
               if changes_path else [])
    files = {"invoices": invoices_path.name}
    if vendors_path:
        files["vendors"] = vendors_path.name
    if payments_path:
        files["payments"] = payments_path.name
    if changes_path:
        files["changes"] = changes_path.name
    currency = str(config.get("currency", "")).upper()
    if not currency and invoices:
        currency = invoices[0].currency
    return ScanData(invoices=invoices, vendors=vendors, payments=payments,
                    changes=changes, files=files, parse_issues=issues,
                    currency=currency, config=config)
