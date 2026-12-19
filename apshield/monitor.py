"""The local monitoring agent: watch an inbox of CSV exports,
scan what changed, remember everything, chase evidence, and keep
an open-items list until a human closes it.

This is the local, offline precursor of the paid monitoring layer
(SPEC.md section 3, docs/ARCHITECTURE.md): scheduled CSV drops in,
detection before the next payment run, evidence bundles out. It
holds every boundary the scanner holds:

- it never pays, approves, or releases anything - a finding is a
  hold *recommendation* a named human decides on, and a closure is
  a human's recorded decision in the resolutions file;
- it transmits nothing: no network code, drafts are files in a
  local outbox, written for a human to review and send;
- findings name patterns and rows, never people;
- money at risk is always a candidate amount on rows matching a
  pattern, pending human judgement - never a proven loss;
- a class whose inputs are missing reports NOT COVERED, in cycle
  reports exactly as in scan reports.

State lives in one directory (default <inbox>/.apshield-state):
  ledger.json    every invoice ever seen, every finding, file
                 hashes, applied resolutions - the memory that
                 makes cross-batch matching possible
  resolutions.csv  (optional, user-maintained) finding closures:
                 finding_id,resolution,by,date
  outbox/        evidence-request drafts, one file per open finding
  reports/       cycle-NNNN.txt / .json per non-empty cycle
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from . import CLAIM_LINE, detect
from .detect.common import fmt_major, invoice_evidence
from .detect.fuzzy_dup import (
    _cadence_of,
    _partial_payment_reason,
    _periods_differ,
)
from .errors import IngestError
from .ingest import load_scan
from .model import Finding, InvoiceRow, ScanData
from .normalise import is_prefix_extension, levenshtein, normalise_name
from .report import build_report
from .resolve import Resolution, resolve_vendors

OVERDUE_DAYS = 14
MONEY_NOTE = ("candidate amounts on rows matching a pattern, pending "
              "human judgement - not proven losses")
BOUNDARY_LINE = ("AP Shield never pays, approves, or releases a payment. "
                 "Every BLOCK is a hold recommendation for a named human "
                 "to decide in their own system.")

# Inbox role is read from the file name, never guessed from content:
# the first matching token (in this order) wins. A CSV whose name
# matches nothing is listed as ignored in every cycle report.
_ROLE_TOKENS = [
    ("changes", "change"),
    ("payments", "payment"),
    ("vendors", "vendor"),
    ("invoices", "invoice"),
]

# What document clears a finding, per class. Stated as a request
# for documents - never as a claim about any person.
_CLEARING_DOCS = {
    "DET-1": ("the original invoice document for this number, the "
              "goods receipt note / delivery record for the delivery "
              "it bills, and which of the listed entries is the "
              "original entry"),
    "DET-2": ("the invoice documents for both numbers, and the goods "
              "receipt note(s) / delivery challan(s) showing whether "
              "one delivery or two were received"),
    "DET-3": ("the purchase order(s) covering these invoices and the "
              "delivery records showing whether the deliveries were "
              "separate"),
    "DET-4": ("out-of-band confirmation of the bank-detail change: a "
              "call to the contact number already on file for the "
              "vendor (not a number from the change request), or "
              "confirmation inside the vendor portal - recorded with "
              "who confirmed, through which channel, and when. An "
              "email reply is not verification"),
    "DET-5": ("confirmation of which vendor record is current, and "
              "the tax ID and bank details on file for each record"),
    "DET-6": ("the underlying invoice documents for the listed rows"),
    "DET-7": ("out-of-band confirmation through a channel that "
              "predates the change (the number already on file, or "
              "the vendor portal), recorded with who confirmed and "
              "when"),
}


# ---------------------------------------------------------------- state

def _empty_state() -> dict:
    return {
        "version": 1,
        "cycle": 0,
        "last_cycle_date": "",
        "files": {},            # inbox file name -> {sha256, role}
        "resolutions_sha256": "",
        "invoices": [],         # ledger entries (dicts)
        "findings": [],         # finding records (dicts)
        "applied_resolutions": [],
        "last_coverage": {},
    }


def _load_state(state_dir: Path) -> dict:
    path = state_dir / "ledger.json"
    if not path.exists():
        return _empty_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestError(f"could not read monitor state {path}: {exc}") from exc
    if not isinstance(data, dict) or "invoices" not in data:
        raise IngestError(f"monitor state {path} is not a ledger this "
                          "version understands.")
    state = _empty_state()
    state.update(data)
    return state


def _save_state(state_dir: Path, state: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "ledger.json").write_text(
        json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- inbox

def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def discover_inbox(inbox: Path) -> tuple[dict[str, list[Path]], list[str]]:
    """role -> files (sorted by name); plus CSV names with no role."""
    roles: dict[str, list[Path]] = defaultdict(list)
    ignored: list[str] = []
    for path in sorted(inbox.glob("*.csv")):
        stem = path.stem.lower()
        role = ""
        for candidate, token in _ROLE_TOKENS:
            if token in stem:
                role = candidate
                break
        if role:
            roles[role].append(path)
        elif stem != "resolutions":
            ignored.append(path.name)
    return dict(roles), ignored


def _companion(roles: dict[str, list[Path]], role: str) -> Path | None:
    files = roles.get(role) or []
    if not files:
        return None
    # Newest export wins when a role has several files.
    return max(files, key=lambda p: (p.stat().st_mtime, p.name))


def _find_resolutions(inbox: Path, state_dir: Path,
                      explicit: Path | None) -> Path | None:
    for candidate in (explicit, state_dir / "resolutions.csv",
                      inbox / "resolutions.csv"):
        if candidate is not None and candidate.exists():
            return candidate
    return None


def _read_resolutions(path: Path | None) -> tuple[list[dict], list[str]]:
    """Rows from the user's resolutions file + problems found in it.
    A row is {finding_id, resolution, by, date}; anything else is
    reported, never silently dropped."""
    if path is None:
        return [], []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise IngestError(f"could not read resolutions file {path}: {exc}") from exc
    rows: list[dict] = []
    problems: list[str] = []
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], [f"{path.name}: no header row - expected "
                    "finding_id,resolution,by,date"]
    fields = {(_f or "").strip().lower(): _f for _f in reader.fieldnames}
    if "finding_id" not in fields:
        return [], [f"{path.name}: no finding_id column - expected "
                    "finding_id,resolution,by,date"]
    for line_no, raw in enumerate(reader, start=2):
        def get(name: str) -> str:
            value = raw.get(fields.get(name, ""), "")
            return "" if value is None else str(value).strip()
        finding_id = get("finding_id")
        if not finding_id:
            problems.append(f"{path.name} row {line_no}: no finding_id - skipped")
            continue
        rows.append({
            "finding_id": finding_id,
            "resolution": get("resolution"),
            "by": get("by"),
            "date": get("date"),
        })
    return rows, problems


# ---------------------------------------------------------------- ledger

def _invoice_key_base(inv: InvoiceRow) -> str:
    parts = [
        normalise_name(inv.vendor_ref),
        inv.canonical_no,
        inv.invoice_no_raw,
        inv.inv_date.isoformat() if inv.inv_date else "",
        "" if inv.amount_minor is None else str(inv.amount_minor),
        inv.status,
        inv.po_ref,
        inv.period_label,
        inv.period_from.isoformat() if inv.period_from else "",
        inv.period_to.isoformat() if inv.period_to else "",
        inv.delivery_ref,
    ]
    return hashlib.sha256(
        json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()


def _entity_signals(data: ScanData, resolution: Resolution,
                    inv: InvoiceRow) -> dict:
    """Identity signals of the invoice's resolved entity: the tax
    IDs, bank hashes and normalised names of its master records, or
    the invoice's own normalised vendor name when there is no
    master record. These are what cross-batch matching links on -
    the same strict order the resolver uses (tax ID, bank, name)."""
    records = resolution.entity_records.get(inv.entity_id) or []
    if records:
        return {
            "tax_ids": sorted({r.tax_id for r in records if r.tax_id}),
            "bank_hashes": sorted({r.bank_hash for r in records if r.bank_hash}),
            "names": sorted({r.name_norm for r in records if r.name_norm}),
        }
    return {"tax_ids": [], "bank_hashes": [],
            "names": [normalise_name(inv.vendor_ref)]}


def _entry_from_row(inv: InvoiceRow, batch_id: str, signals: dict,
                    label: str, strength: str, key: str) -> dict:
    return {
        "invoice_key": key,
        "batches": [batch_id],
        "file": inv.source_file,
        "row": inv.row,
        "vendor_ref": inv.vendor_ref,
        "invoice_no_raw": inv.invoice_no_raw,
        "invoice_no": inv.invoice_no,
        "canonical_no": inv.canonical_no,
        "inv_date": inv.inv_date.isoformat() if inv.inv_date else "",
        "amount_minor": inv.amount_minor,
        "currency": inv.currency,
        "status": inv.status,
        "part_payment": inv.part_payment,
        "po_ref": inv.po_ref,
        "period_from": inv.period_from.isoformat() if inv.period_from else "",
        "period_to": inv.period_to.isoformat() if inv.period_to else "",
        "period_label": inv.period_label,
        "delivery_ref": inv.delivery_ref,
        "staged": inv.staged,
        "payment_date": inv.payment_date.isoformat() if inv.payment_date else "",
        "signals": signals,
        "entity_label": label,
        "entity_strength": strength,
    }


def _row_from_entry(entry: dict, entity_id: str) -> InvoiceRow:
    from datetime import date as _date

    def parse(value: str):
        return _date.fromisoformat(value) if value else None

    return InvoiceRow(
        source_file=entry["file"], row=entry["row"],
        vendor_ref=entry["vendor_ref"],
        invoice_no_raw=entry["invoice_no_raw"],
        invoice_no=entry["invoice_no"],
        canonical_no=entry["canonical_no"],
        inv_date=parse(entry["inv_date"]),
        amount_minor=entry["amount_minor"],
        currency=entry["currency"], status=entry["status"],
        part_payment=entry["part_payment"], po_ref=entry["po_ref"],
        period_from=parse(entry["period_from"]),
        period_to=parse(entry["period_to"]),
        period_label=entry["period_label"],
        delivery_ref=entry["delivery_ref"], staged=entry["staged"],
        payment_date=parse(entry["payment_date"]),
        entity_id=entity_id,
    )


def _components(entries: list[dict]) -> list[list[int]]:
    """Union-find over ledger entries sharing any identity signal."""
    parent = list(range(len(entries)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    seen: dict[str, int] = {}
    for i, entry in enumerate(entries):
        signals = entry["signals"]
        values = ([f"tax:{v}" for v in signals["tax_ids"]]
                  + [f"bank:{v}" for v in signals["bank_hashes"]]
                  + [f"name:{v}" for v in signals["names"] if v])
        for value in values:
            if value in seen:
                ra, rb = find(i), find(seen[value])
                if ra != rb:
                    parent[ra] = rb
            else:
                seen[value] = i
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(entries)):
        groups[find(i)].append(i)
    return list(groups.values())


def _link_strength(a: dict, b: dict) -> str:
    sa, sb = a["signals"], b["signals"]
    if set(sa["tax_ids"]) & set(sb["tax_ids"]):
        return "tax_id"
    if set(sa["bank_hashes"]) & set(sb["bank_hashes"]):
        return "bank"
    if set(sa["names"]) & set(sb["names"]):
        return "name"
    return "self"


# ---------------------------------------------------------------- findings

def _finding_id(det: str, invoice_keys: list[str], rows: list[dict],
                keys: dict) -> str:
    if invoice_keys:
        basis = {"det": det, "invoice_keys": sorted(invoice_keys)}
    else:
        basis = {"det": det, "rows": rows, "keys": keys}
    digest = hashlib.sha256(
        json.dumps(basis, sort_keys=True, ensure_ascii=False)
        .encode("utf-8")).hexdigest()
    return f"F-{digest[:12]}"


def _record_from_finding(finding: Finding, invoice_keys: list[str],
                         cross_batch: bool) -> dict:
    return {
        "finding_id": _finding_id(finding.det, invoice_keys,
                                  finding.rows, finding.keys),
        "det": finding.det,
        "tier": finding.tier,
        "title": finding.title,
        "rows": finding.rows,
        "keys": finding.keys,
        "counter_evidence": finding.counter_evidence,
        "money_at_risk_minor": finding.money_at_risk_minor,
        "currency": finding.currency,
        "invoice_keys": sorted(invoice_keys),
        "cross_batch": cross_batch,
    }


# ---------------------------------------------------------------- cross-batch

def _cross_batch_findings(entries: list[dict], new_keys: set[str],
                          config: dict, currency: str) -> tuple[list[dict], dict]:
    """DET-1 / DET-2 across the whole ledger, restricted to matches
    that no single scan ever saw together: at least one row new to
    the ledger this cycle, and the matched rows' batch sets disjoint
    (they never shared a scan). Same gates, tiers and suppressions
    as the within-scan classes - the core's rules, applied across
    batches, and labelled cross_batch everywhere they appear."""
    window = int(config.get("det2_window_days", 7))
    suppressed: dict[str, int] = {}
    records: list[dict] = []
    if not new_keys:
        return records, suppressed
    # Superseded rows (a re-export no longer carries them) never match.
    entries = [e for e in entries if not e.get("stale")]

    def evidence(entry: dict) -> dict:
        row = _row_from_entry(entry, "ledger")
        ev = invoice_evidence(row)
        ev["first_seen_cycle"] = entry.get("first_seen_cycle", 0)
        ev["first_seen_date"] = entry.get("first_seen_date", "")
        return ev

    for group in _components(entries):
        members = [entries[i] for i in group]
        if not any(m["invoice_key"] in new_keys for m in members):
            continue
        # ---- DET-1: same canonical number, payable rows, batches apart
        clusters: dict[str, list[dict]] = defaultdict(list)
        for m in members:
            if m["invoice_no"]:
                clusters[m["canonical_no"]].append(m)
        for canonical, cluster in sorted(clusters.items()):
            payable_entries = []
            for m in cluster:
                r = _row_from_entry(m, "ledger")
                if r.payable:
                    payable_entries.append((m, r))
            if len(payable_entries) < 2:
                continue
            if not any(m["invoice_key"] in new_keys for m, _ in payable_entries):
                continue
            batch_sets = [set(m["batches"]) for m, _ in payable_entries]
            if set.intersection(*batch_sets):
                continue  # one scan saw them all - within-scan ground
            payable_entries.sort(key=lambda mr: (mr[1].inv_date is None,
                                                 mr[1].inv_date or mr[1].row,
                                                 mr[1].row))
            later = payable_entries[1:]
            strength = "self"
            for i in range(len(payable_entries)):
                for j in range(i + 1, len(payable_entries)):
                    link = _link_strength(payable_entries[i][0],
                                          payable_entries[j][0])
                    if link == "tax_id" or (link == "bank" and strength != "tax_id") \
                            or (link == "name" and strength == "self"):
                        strength = link
            tier = "BLOCK" if strength in {"tax_id", "bank", "name"} else "FLAG"
            counter = []
            for m in cluster:
                r = _row_from_entry(m, "ledger")
                if r.is_credit:
                    counter.append(
                        f"{m['file']} row {m['row']}: credit note with the "
                        "same number - excluded from the cluster and listed "
                        "as counter-evidence")
                elif not r.payable and not r.is_credit:
                    counter.append(
                        f"{m['file']} row {m['row']}: status {m['status']} - "
                        "excluded from the cluster")
            money = sum(m["amount_minor"] or 0 for m, _ in later)
            label = payable_entries[0][0]["entity_label"]
            finding = Finding(
                det="DET-1", tier=tier,
                title=(f"Invoice {payable_entries[0][1].invoice_no_raw} from "
                       f"{label} appears {len(payable_entries)} times with "
                       f"the same normalised number ({canonical}) "
                       f"[cross-batch match: the rows arrived in different "
                       f"exports and were never in one scan together]"),
                rows=[evidence(m) for m, _ in payable_entries],
                keys={"cross_batch": True,
                      "vendor_resolution": strength,
                      "normalised_number": canonical,
                      "occurrences": len(payable_entries),
                      "batches": sorted({b for m, _ in payable_entries
                                         for b in m["batches"]})},
                counter_evidence=counter,
                money_at_risk_minor=money,
                currency=currency,
                first_row=min(m["row"] for m, _ in payable_entries),
            )
            records.append(_record_from_finding(
                finding, [m["invoice_key"] for m, _ in payable_entries], True))

        # ---- DET-2: fuzzy pairs, one side new, batches disjoint
        payable_rows = [(m, r) for m, r in
                        ((m, _row_from_entry(m, "ledger")) for m in members)
                        if r.payable and r.invoice_no]
        amount_groups: dict[int, list[InvoiceRow]] = defaultdict(list)
        for _, r in payable_rows:
            amount_groups[r.amount_minor].append(r)
        cadence_by_amount = {amt: _cadence_of(g)
                             for amt, g in amount_groups.items()}
        all_rows = [r for _, r in payable_rows]
        for i in range(len(payable_rows)):
            for j in range(i + 1, len(payable_rows)):
                (ma, a), (mb, b) = payable_rows[i], payable_rows[j]
                if ma["invoice_key"] not in new_keys and \
                        mb["invoice_key"] not in new_keys:
                    continue
                if set(ma["batches"]) & set(mb["batches"]):
                    continue  # shared a scan - within-scan ground
                if a.canonical_no == b.canonical_no:
                    continue  # DET-1's ground
                if a.inv_date is None or b.inv_date is None:
                    continue
                delta = abs((a.inv_date - b.inv_date).days)
                if delta > window:
                    continue
                if _periods_differ(a, b):
                    suppressed["distinct_service_periods"] = \
                        suppressed.get("distinct_service_periods", 0) + 1
                    continue
                cadence = cadence_by_amount.get(a.amount_minor, "") \
                    if a.amount_minor == b.amount_minor else ""
                if cadence:
                    name = f"recurring_{cadence.split(' ')[0]}"
                    suppressed[name] = suppressed.get(name, 0) + 1
                    continue
                partial = _partial_payment_reason(a, b, all_rows)
                if partial:
                    suppressed["partial_payments"] = \
                        suppressed.get("partial_payments", 0) + 1
                    continue
                distance = levenshtein(a.canonical_no, b.canonical_no, cap=3)
                extension = is_prefix_extension(a.canonical_no, b.canonical_no)
                exact_amount = a.amount_minor == b.amount_minor
                near_amount = False
                if not exact_amount:
                    bigger = max(abs(a.amount_minor), abs(b.amount_minor))
                    near_amount = bigger > 0 and abs(
                        a.amount_minor - b.amount_minor) <= bigger * 0.005
                strength = _link_strength(ma, mb)
                block_shape = (exact_amount and (distance <= 1 or extension)
                               and strength in {"tax_id", "bank", "name"})
                flag_shape = ((exact_amount and (distance <= 2 or extension))
                              or (near_amount and (distance <= 1 or extension)))
                if not (block_shape or flag_shape):
                    continue
                tier = "BLOCK" if block_shape else "FLAG"
                relation = ("prefix/suffix extension" if extension
                            else f"edit distance {distance}")
                finding = Finding(
                    det="DET-2", tier=tier,
                    title=(f"Possible duplicate payment: invoices "
                           f"{a.invoice_no_raw} and {b.invoice_no_raw} from "
                           f"{ma['entity_label']} - same vendor, "
                           f"{'equal' if exact_amount else 'near-equal'} "
                           f"amounts, {delta} day(s) apart, numbers related "
                           f"by {relation} [cross-batch match: the rows "
                           f"arrived in different exports]"),
                    rows=[evidence(ma), evidence(mb)],
                    keys={"cross_batch": True,
                          "vendor_resolution": strength,
                          "edit_distance": distance,
                          "prefix_extension": extension,
                          "date_delta_days": delta,
                          "amount_delta_minor": abs(a.amount_minor - b.amount_minor),
                          "recurrence_check": "no regular cadence found"},
                    counter_evidence=[],
                    money_at_risk_minor=min(a.amount_minor, b.amount_minor),
                    currency=currency,
                    first_row=a.row,
                )
                records.append(_record_from_finding(
                    finding, [ma["invoice_key"], mb["invoice_key"]], True))
    return records, suppressed


# ---------------------------------------------------------------- evidence drafts

def render_evidence_draft(record: dict, cycle: int, when: str) -> str:
    lines: list[str] = []
    lines.append("EVIDENCE REQUEST - DRAFT, NOT SENT.")
    lines.append("AP Shield writes drafts only. A human reviews this "
                 "draft and decides whether and how to send it.")
    lines.append("")
    lines.append(f"Finding: {record['finding_id']} ({record['det']}, "
                 f"{record['tier']} tier)")
    lines.append(f"Pattern: {record['title']}")
    if record["money_at_risk_minor"]:
        lines.append(f"Money at risk: "
                     f"{fmt_major(record['money_at_risk_minor'], record['currency'])} "
                     f"({MONEY_NOTE}).")
    lines.append("")
    lines.append("Rows that match the pattern:")
    for row in record["rows"]:
        bits = ", ".join(f"{k}={v}" for k, v in row.items())
        lines.append(f"  - {bits}")
    for counter in record["counter_evidence"]:
        lines.append(f"Counter-evidence already noted: {counter}")
    lines.append("")
    lines.append("Document that would clear this finding:")
    lines.append(f"  {_CLEARING_DOCS.get(record['det'], 'the underlying invoice documents for the listed rows')}.")
    lines.append("")
    lines.append("Wording note: this request asks for documents. It does "
                 "not state or imply that any person or vendor acted "
                 "wrongly - duplicate entries are usually clerical, and "
                 "the pattern above is a match on rows, not a judgement "
                 "about anyone.")
    lines.append("")
    lines.append(BOUNDARY_LINE)
    lines.append(f"Draft generated by monitor cycle {cycle} on {when}; "
                 "the finding's status may have changed since.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- cycle

def _merge_finding(state: dict, record: dict, cycle_no: int, when_iso: str,
                   new_keys: set[str], lists: dict) -> None:
    existing = next((f for f in state["findings"]
                     if f["finding_id"] == record["finding_id"]), None)
    if existing is None:
        record["first_seen_cycle"] = cycle_no
        record["first_seen_date"] = when_iso
        record["last_seen_cycle"] = cycle_no
        record["status"] = "open"
        record["closed"] = None
        record["history"] = [{"event": "opened", "cycle": cycle_no,
                              "date": when_iso, "note": ""}]
        state["findings"].append(record)
        lists["new"].append(record)
        return
    for field_name in ("tier", "title", "rows", "keys", "counter_evidence",
                       "money_at_risk_minor", "currency", "cross_batch"):
        existing[field_name] = record[field_name]
    existing["last_seen_cycle"] = cycle_no
    if existing["status"] == "closed":
        if any(k in new_keys for k in existing["invoice_keys"]):
            prior = existing.get("closed") or {}
            existing["status"] = "open"
            existing["closed"] = None
            existing["history"].append({
                "event": "reopened", "cycle": cycle_no, "date": when_iso,
                "note": (f"the pattern appears again in new data; prior "
                         f"closure on {prior.get('date', '?')} by "
                         f"{prior.get('by', '?')}: "
                         f"{prior.get('resolution', '')}")})
            lists["reopened"].append(existing)
        else:
            lists["still_closed_count"] += 1


def run_cycle(inbox: Path, state_dir: Path, config: dict | None = None,
              mapping_overrides: dict | None = None,
              outbox_dir: Path | None = None,
              resolutions_path: Path | None = None,
              today: date | None = None) -> tuple[dict, int]:
    """Run one monitoring cycle. Returns (cycle report dict, exit
    code) with the scan convention: 1 = new BLOCK-tier findings this
    cycle, 2 = classes NOT COVERED in this cycle's scans, 0 =
    otherwise (including a no-op cycle), 3 is raised as IngestError
    for the CLI to report. State is written only on success, so a
    failed cycle is retried whole next time."""
    config = config or {}
    overrides = mapping_overrides or {}
    if not inbox.is_dir():
        raise IngestError(f"inbox directory not found: {inbox}")
    state = _load_state(state_dir)
    outbox = outbox_dir or (state_dir / "outbox")

    roles, ignored = discover_inbox(inbox)
    if not roles.get("invoices"):
        raise IngestError(
            f"no invoice export in inbox {inbox}: name the invoices CSV "
            "with 'invoice' in the file name (vendor, payment and change "
            "exports are picked up the same way).")
    current_files: dict[str, dict] = {}
    for role, files in roles.items():
        for path in files:
            current_files[path.name] = {"sha256": _sha256(path), "role": role}
    res_file = _find_resolutions(inbox, state_dir, resolutions_path)
    res_hash = _sha256(res_file) if res_file else ""

    changed = sorted(name for name, info in current_files.items()
                     if state["files"].get(name, {}).get("sha256") != info["sha256"])
    removed = sorted(name for name in state["files"]
                     if name not in current_files)
    if not changed and not removed and res_hash == state["resolutions_sha256"]:
        return ({"tool": "apshield-monitor", "noop": True,
                 "cycle": state["cycle"],
                 "date": state["last_cycle_date"],
                 "open_findings": sum(1 for f in state["findings"]
                                      if f["status"] == "open")}, 0)

    cycle_no = state["cycle"] + 1
    when = today or date.today()
    when_iso = when.isoformat()
    lists: dict = {"new": [], "reopened": [], "closed": [], "superseded": [],
                   "unmatched_resolutions": [], "still_closed_count": 0}

    # ---- resolutions first: they close prior findings, and a row is
    # consumed once it has been applied to a finding that exists.
    res_rows, res_problems = _read_resolutions(res_file)
    for problem in res_problems:
        lists["unmatched_resolutions"].append({"finding_id": "", "reason": problem})
    applied = set(state["applied_resolutions"])
    for row in res_rows:
        identity = f"{row['finding_id']}|{row['date']}|{row['resolution']}"
        if identity in applied:
            continue
        target = next((f for f in state["findings"]
                       if f["finding_id"] == row["finding_id"]), None)
        if target is None:
            lists["unmatched_resolutions"].append({
                "finding_id": row["finding_id"],
                "reason": "no finding with this id - check for a typo"})
            continue
        applied.add(identity)
        if target["status"] != "open":
            lists["unmatched_resolutions"].append({
                "finding_id": row["finding_id"],
                "reason": f"already closed on "
                          f"{(target.get('closed') or {}).get('date', '?')}"})
            continue
        closed_date = row["date"] or when_iso
        target["status"] = "closed"
        target["closed"] = {"date": closed_date,
                            "resolution": row["resolution"],
                            "by": row["by"]}
        target["history"].append({
            "event": "closed", "cycle": cycle_no, "date": closed_date,
            "note": f"resolution recorded by {row['by'] or '(unnamed)'}: "
                    f"{row['resolution']}"})
        entry = {"finding_id": target["finding_id"], "det": target["det"],
                 "tier": target["tier"], "title": target["title"],
                 "closed": target["closed"]}
        if target["det"] == "DET-4":
            entry["note"] = ("a DET-4 closure should record the out-of-band "
                             "verification (who confirmed, through which "
                             "channel, when) - SPEC.md section 3 step 6")
        lists["closed"].append(entry)
    state["applied_resolutions"] = sorted(applied)

    # ---- decide what to scan: changed invoice exports; if only a
    # companion export changed, re-scan every invoice export against
    # the new companion data (findings dedupe by id, so this is safe).
    changed_invoices = [n for n in changed
                        if current_files[n]["role"] == "invoices"]
    companion_changed = any(current_files[n]["role"] != "invoices"
                            for n in changed)
    if changed_invoices:
        scan_names = changed_invoices
    elif companion_changed:
        scan_names = sorted(p.name for p in roles["invoices"])
    else:
        scan_names = []
    vendors_path = _companion(roles, "vendors")
    payments_path = _companion(roles, "payments")
    changes_path = _companion(roles, "changes")
    by_name = {p.name: p for role_files in roles.values() for p in role_files}

    currency = str(config.get("currency", "")).upper()
    scans: list[dict] = []
    new_keys: set[str] = set()
    ledger_index = {e["invoice_key"]: e for e in state["invoices"]}
    base_index: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for entry in state["invoices"]:
        base_index[(entry.get("key_base", ""), entry.get("key_occ", 0))].append(entry)
    for name in scan_names:
        path = by_name[name]
        data = load_scan(path, vendors_path, payments_path, changes_path,
                         config, overrides)
        resolution = resolve_vendors(data)
        results = detect.run_all(data, resolution)
        scan_report = build_report(data, resolution, results)
        scans.append({"file": name, "report": scan_report})
        if not currency:
            currency = data.currency

        # Invoice identity: content + occurrence within its source
        # file. The same content under a different live file name is
        # a different batch - a distinct ledger entry, which is what
        # makes cross-batch duplicates visible. A same-name
        # re-export collapses onto its entries; a file that vanished
        # and was replaced in the same cycle is treated as renamed.
        batch_id = current_files[name]["sha256"]
        key_of: dict[tuple[str, int], str] = {}
        occurrence: dict[str, int] = {}
        sighted: set[str] = set()
        for inv in data.invoices:
            base = _invoice_key_base(inv)
            occurrence[base] = occurrence.get(base, 0) + 1
            occ = occurrence[base]
            signals = _entity_signals(data, resolution, inv)
            label = resolution.entity_label.get(inv.entity_id, inv.vendor_ref)
            strength = resolution.strength(inv.entity_id)
            entry = None
            candidates = base_index.get((base, occ), [])
            for cand in candidates:
                if cand["file"] == name and not cand.get("stale"):
                    entry = cand
                    break
            if entry is None:
                for cand in candidates:
                    if cand["file"] == name:
                        entry = cand  # stale row of this file, back again
                        break
            if entry is None:
                for cand in candidates:
                    if cand["file"] not in current_files:
                        entry = cand  # orphaned by a removal: renamed export
                        break
            if entry is not None:
                key = entry["invoice_key"]
                entry["file"] = name
                entry["row"] = inv.row
                entry["stale"] = False
                if batch_id not in entry["batches"]:
                    entry["batches"].append(batch_id)
            else:
                key = f"{base[:16]}#{occ}"
                suffix = 2
                while key in ledger_index:
                    key = f"{base[:16]}#{occ}~{suffix}"
                    suffix += 1
                entry = _entry_from_row(inv, batch_id, signals, label,
                                        strength, key)
                entry["key_base"] = base
                entry["key_occ"] = occ
                entry["stale"] = False
                entry["first_seen_cycle"] = cycle_no
                entry["first_seen_date"] = when_iso
                state["invoices"].append(entry)
                ledger_index[key] = entry
                base_index[(base, occ)].append(entry)
                new_keys.add(key)
            key_of[(inv.source_file, inv.row)] = key
            sighted.add(key)
        # Rows of this file that a new version no longer carries are
        # superseded versions, not live invoices: they stop matching.
        for entry in state["invoices"]:
            if entry["file"] == name and entry["invoice_key"] not in sighted:
                entry["stale"] = True

        for result in results:
            for finding in result.findings:
                keys = [key_of[(r["file"], r["row"])] for r in finding.rows
                        if (r.get("file"), r.get("row")) in key_of]
                _merge_finding(state, _record_from_finding(finding, keys, False),
                               cycle_no, when_iso, new_keys, lists)

    # ---- cross-batch DET-1 / DET-2 over the whole ledger
    cross_records, cross_suppressed = _cross_batch_findings(
        state["invoices"], new_keys, config, currency)
    for record in cross_records:
        _merge_finding(state, record, cycle_no, when_iso, new_keys, lists)

    # ---- supersede: a grown cluster replaces its earlier finding
    for record in sorted(lists["new"], key=lambda r: -len(r["invoice_keys"])):
        if record["det"] not in {"DET-1", "DET-2"} or not record["invoice_keys"]:
            continue
        record_keys = set(record["invoice_keys"])
        for other in list(state["findings"]):
            if other is record or other["status"] != "open":
                continue
            if other["det"] != record["det"] or not other["invoice_keys"]:
                continue
            if set(other["invoice_keys"]) < record_keys:
                other["status"] = "closed"
                other["closed"] = {
                    "date": when_iso,
                    "resolution": (f"superseded by {record['finding_id']} - "
                                   "the same pattern matched more rows"),
                    "by": "apshield monitor (bookkeeping, not a decision)"}
                other["history"].append({
                    "event": "superseded", "cycle": cycle_no, "date": when_iso,
                    "note": f"superseded by {record['finding_id']}"})
                lists["superseded"].append({
                    "finding_id": other["finding_id"],
                    "superseded_by": record["finding_id"]})
                if other in lists["new"]:
                    lists["new"].remove(other)

    # ---- evidence drafts for every open finding that lacks one
    drafts_written: list[str] = []
    if any(f["status"] == "open" for f in state["findings"]):
        outbox.mkdir(parents=True, exist_ok=True)
    for finding in state["findings"]:
        if finding["status"] != "open":
            continue
        draft = outbox / f"{finding['finding_id']}.txt"
        if not draft.exists():
            draft.write_text(render_evidence_draft(finding, cycle_no, when_iso),
                             encoding="utf-8")
            drafts_written.append(draft.name)

    # ---- open items and overdue
    open_items: list[dict] = []
    for finding in state["findings"]:
        if finding["status"] != "open":
            continue
        age = (when - date.fromisoformat(finding["first_seen_date"])).days
        open_items.append({
            "finding_id": finding["finding_id"], "det": finding["det"],
            "tier": finding["tier"], "title": finding["title"],
            "money_at_risk_minor": finding["money_at_risk_minor"],
            "currency": finding["currency"],
            "cross_batch": finding["cross_batch"],
            "first_seen_cycle": finding["first_seen_cycle"],
            "first_seen_date": finding["first_seen_date"],
            "age_days": age, "overdue": age > OVERDUE_DAYS})
    open_items.sort(key=lambda i: (0 if i["tier"] == "BLOCK" else 1,
                                   -i["money_at_risk_minor"],
                                   i["first_seen_date"], i["finding_id"]))
    overdue = [i for i in open_items if i["overdue"]]

    # ---- coverage: worst status wins across this cycle's scans
    coverage: dict = {}
    if scans:
        rank = {"covered": 0, "degraded": 1, "not_covered": 2}
        for scan in scans:
            for det, cov in scan["report"]["coverage"].items():
                current = coverage.get(det)
                if current is None or rank[cov["status"]] > rank[current["status"]]:
                    coverage[det] = {"status": cov["status"], "note": cov["note"],
                                     "suppressed": dict(cov["suppressed"])}
                else:
                    for k, v in cov["suppressed"].items():
                        current["suppressed"][k] = \
                            current["suppressed"].get(k, 0) + v
        coverage = dict(sorted(coverage.items()))
        state["last_coverage"] = coverage
        state["last_coverage_cycle"] = cycle_no
        coverage_note = "coverage of this cycle's scans (worst status wins)"
    else:
        coverage = state["last_coverage"]
        coverage_note = ("no exports were scanned this cycle; coverage shown "
                         "is from the most recent scan "
                         f"(cycle {state.get('last_coverage_cycle', 0)})")
    if cross_suppressed:
        coverage.setdefault("DET-XB", {"status": "covered", "note":
                                       "cross-batch DET-1/DET-2 over the "
                                       "ledger", "suppressed": {}})
        for k, v in cross_suppressed.items():
            coverage["DET-XB"]["suppressed"][k] = \
                coverage["DET-XB"]["suppressed"].get(k, 0) + v

    # ---- commit state and write the cycle report
    state["cycle"] = cycle_no
    state["last_cycle_date"] = when_iso
    state["files"] = current_files
    state["resolutions_sha256"] = res_hash
    _save_state(state_dir, state)

    new_block = [f for f in lists["new"] + lists["reopened"]
                 if f["tier"] == "BLOCK"]
    report = {
        "tool": "apshield-monitor",
        "version": "1",
        "cycle": cycle_no,
        "date": when_iso,
        "noop": False,
        "inbox_files_changed": changed,
        "inbox_files_removed": removed,
        "ignored_files": ignored,
        "files_scanned": scan_names,
        "scans": scans,
        "new_findings": lists["new"],
        "reopened_findings": lists["reopened"],
        "closed_findings": lists["closed"],
        "superseded_findings": lists["superseded"],
        "unmatched_resolutions": lists["unmatched_resolutions"],
        "cross_batch_findings": [f["finding_id"] for f in
                                 lists["new"] + lists["reopened"]
                                 if f["cross_batch"]],
        "coverage": coverage,
        "coverage_note": coverage_note,
        "open_items": open_items,
        "overdue_items": overdue,
        "drafts_written": drafts_written,
        "outbox": str(outbox),
        "ledger": {
            "invoices_seen": len(state["invoices"]),
            "superseded_rows": sum(1 for e in state["invoices"]
                                   if e.get("stale")),
            "new_invoices_this_cycle": len(new_keys),
            "open_findings": len(open_items),
            "closed_findings": sum(1 for f in state["findings"]
                                   if f["status"] == "closed"),
        },
        "claim_scope": {
            "asserts": ("Patterns mechanically present in the exported "
                        "rows, for the classes marked covered, each with "
                        "the rows, normalised keys and scores that fired."),
            "does_not_assert": ("That any payment is fraudulent, that any "
                                "vendor or person acted with intent, or "
                                "that a class marked NOT COVERED is clean."),
            "line": CLAIM_LINE,
        },
    }
    reports_dir = state_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"cycle-{cycle_no:04d}.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (reports_dir / f"cycle-{cycle_no:04d}.txt").write_text(
        render_cycle_text(report), encoding="utf-8")

    if new_block:
        code = 1
    elif scans and any(c["status"] == "not_covered" for c in coverage.values()):
        code = 2
    else:
        code = 0
    return report, code


# ---------------------------------------------------------------- cycle report text

def _finding_lines(finding: dict, indent: str = "  ") -> list[str]:
    lines = [f"{indent}[{finding['tier']}] {finding['det']} "
             f"{finding['finding_id']} - {finding['title']}"]
    if finding["money_at_risk_minor"]:
        lines.append(f"{indent}  money at risk: "
                     f"{fmt_major(finding['money_at_risk_minor'], finding['currency'])}")
    for row in finding["rows"]:
        bits = ", ".join(f"{k}={v}" for k, v in row.items())
        lines.append(f"{indent}  row: {bits}")
    for counter in finding["counter_evidence"]:
        lines.append(f"{indent}  counter-evidence: {counter}")
    return lines


def render_cycle_text(report: dict) -> str:
    lines: list[str] = []
    lines.append(f"AP Shield monitor - cycle {report['cycle']} ({report['date']})")
    changed = ", ".join(report["inbox_files_changed"]) or "none"
    lines.append(f"Changed exports: {changed}")
    if report["inbox_files_removed"]:
        lines.append(f"Removed from inbox (their invoices stay in the "
                     f"ledger): {', '.join(report['inbox_files_removed'])}")
    if report["ignored_files"]:
        lines.append(f"Ignored CSVs (no role in the file name): "
                     f"{', '.join(report['ignored_files'])}")
    lines.append(f"Scanned this cycle: "
                 f"{', '.join(report['files_scanned']) or 'nothing new'}")
    ledger = report["ledger"]
    lines.append(f"Ledger: {ledger['invoices_seen']} invoices seen in total, "
                 f"{ledger['new_invoices_this_cycle']} new this cycle.")
    lines.append("")
    new = report["new_findings"]
    if new:
        blocks = sum(1 for f in new if f["tier"] == "BLOCK")
        money = sum(f["money_at_risk_minor"] for f in new)
        lines.append(f"NEW FINDINGS: {len(new)} ({blocks} BLOCK, "
                     f"{len(new) - blocks} FLAG). Money at risk: "
                     f"{fmt_major(money, new[0]['currency'])} ({MONEY_NOTE}).")
        for finding in sorted(new, key=lambda f: (0 if f["tier"] == "BLOCK" else 1,
                                                  -f["money_at_risk_minor"])):
            lines.extend(_finding_lines(finding))
    else:
        lines.append("NEW FINDINGS: none.")
    lines.append("")
    cross = [f for f in new + report["reopened_findings"] if f["cross_batch"]]
    if cross:
        lines.append("CROSS-BATCH MATCHES (rows that arrived in different "
                     "exports; no single scan saw them together):")
        for finding in cross:
            lines.append(f"  {finding['finding_id']} [{finding['tier']}] "
                         f"{finding['det']} - {finding['title']}")
        lines.append("")
    if report["reopened_findings"]:
        lines.append("REOPENED (closed before; the pattern appears again "
                     "in new data):")
        for finding in report["reopened_findings"]:
            lines.append(f"  {finding['finding_id']} [{finding['tier']}] "
                         f"{finding['det']} - {finding['title']}")
        lines.append("")
    lines.append("COVERAGE:")
    lines.append(f"  ({report['coverage_note']})")
    for det in sorted(report["coverage"]):
        cov = report["coverage"][det]
        lines.append(f"  {det}: {cov['status'].upper()} - {cov['note']}")
        if cov.get("suppressed"):
            sup = ", ".join(f"{k}={v}" for k, v in
                            sorted(cov["suppressed"].items()))
            lines.append(f"      suppressed (legitimate patterns, by design): {sup}")
    lines.append("")
    scope = report["claim_scope"]
    lines.append("CLAIM SCOPE (read before relying on this):")
    lines.append(f"  Asserts: {scope['asserts']}")
    lines.append(f"  Does NOT assert: {scope['does_not_assert']}")
    lines.append(f"  {scope['line']}")
    lines.append("")
    overdue = report["overdue_items"]
    if overdue:
        lines.append(f"OVERDUE OPEN ITEMS (open more than {OVERDUE_DAYS} days):")
        for item in overdue:
            lines.append(f"  {item['finding_id']} [{item['tier']}] {item['det']} "
                         f"- open {item['age_days']} days (since "
                         f"{item['first_seen_date']}) - {item['title']}")
        lines.append("")
    if report["open_items"]:
        lines.append(f"OPEN ITEMS ({len(report['open_items'])}):")
        for item in report["open_items"]:
            lines.append(f"  {item['finding_id']} [{item['tier']}] {item['det']} "
                         f"- open {item['age_days']} day(s) - {item['title']}")
    else:
        lines.append("OPEN ITEMS: none.")
    lines.append("")
    if report["closed_findings"]:
        lines.append("CLOSED THIS CYCLE (by resolutions file):")
        for entry in report["closed_findings"]:
            closed = entry["closed"]
            lines.append(f"  {entry['finding_id']} {entry['det']} - closed "
                         f"{closed['date']} by {closed['by'] or '(unnamed)'}: "
                         f"{closed['resolution']}")
            if entry.get("note"):
                lines.append(f"    note: {entry['note']}")
    if report["superseded_findings"]:
        lines.append("SUPERSEDED THIS CYCLE (cluster grew; replaced by a "
                     "wider finding):")
        for entry in report["superseded_findings"]:
            lines.append(f"  {entry['finding_id']} -> {entry['superseded_by']}")
    if report["unmatched_resolutions"]:
        lines.append("RESOLUTIONS THAT MATCHED NO OPEN FINDING:")
        for entry in report["unmatched_resolutions"]:
            lines.append(f"  {entry['finding_id'] or '(row)'}: {entry['reason']}")
    if report["drafts_written"]:
        lines.append(f"Evidence drafts written to {report['outbox']}: "
                     f"{', '.join(report['drafts_written'])}")
    lines.append("")
    lines.append(BOUNDARY_LINE)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- watch

def watch(inbox: Path, state_dir: Path, interval: float = 30.0,
          max_cycles: int | None = None, **cycle_kwargs) -> int:
    """Poll the inbox and run a cycle whenever something changes.
    Ctrl-C stops cleanly. A cycle that cannot run (a malformed
    export was just dropped in) is reported and polling continues,
    so one bad file does not kill the watch."""
    cycles = 0
    print(f"apshield watch: polling {inbox} every {interval:g}s "
          f"(Ctrl-C to stop)")
    try:
        while True:
            try:
                report, _code = run_cycle(inbox, state_dir, **cycle_kwargs)
                if report.get("noop"):
                    print(f"  cycle check: no changes (ledger cycle "
                          f"{report['cycle']}, "
                          f"{report['open_findings']} open finding(s))")
                else:
                    print(f"  cycle {report['cycle']}: "
                          f"{len(report['new_findings'])} new finding(s), "
                          f"{len(report['open_items'])} open, "
                          f"{len(report['overdue_items'])} overdue - "
                          f"report in the state reports folder")
            except IngestError as exc:
                print(f"  cycle skipped: {exc}")
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                return 0
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\napshield watch stopped.")
        return 0
