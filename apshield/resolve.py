"""Vendor identity resolution (docs/ARCHITECTURE.md): deterministic,
in strict order - tax ID, bank-account hash, normalised name, then
fuzzy-name candidates (finding material only, never a BLOCK basis).

Resolution is computed once and recorded as a table the report
prints, so any finding can be re-derived by hand.
"""

from __future__ import annotations

from .model import InvoiceRow, ScanData, VendorRecord
from .normalise import (
    name_tokens,
    normalise_invoice_number,
    normalise_name,
    strip_series_prefixes,
    token_set_ratio,
)

GENERIC_TOKENS = {
    "global", "national", "international", "india", "indian", "traders",
    "trading", "enterprises", "enterprise", "industries", "solutions",
    "services", "service", "company", "group", "brothers", "bros",
    "associates", "agency", "agencies", "store", "stores", "mart",
    "center", "centre", "world", "universal", "general", "supreme",
    "royal", "star", "new", "shree", "sri", "om", "sai",
}


class Resolution:
    def __init__(self) -> None:
        self.entity_of_record: dict[int, str] = {}  # id(record) -> entity id
        self.entity_strength: dict[str, str] = {}  # entity -> tax_id|bank|name|self
        self.entity_label: dict[str, str] = {}
        self.entity_records: dict[str, list[VendorRecord]] = {}
        self.candidates: list[dict] = []  # fuzzy candidate pairs (DET-5)
        self.table: list[dict] = []  # report appendix rows

    def strength(self, entity_id: str) -> str:
        return self.entity_strength.get(entity_id, "self")


def _union_find_merge(groups: list[set], key_index: dict[str, set]) -> list[set]:
    changed = True
    while changed:
        changed = False
        merged: list[set] = []
        for group in groups:
            placed = False
            for existing in merged:
                if existing & group:
                    existing |= group
                    placed = True
                    changed = True
                    break
            if not placed:
                merged.append(set(group))
        groups = merged
    return groups


def resolve_vendors(data: ScanData) -> Resolution:
    res = Resolution()
    records = data.vendors

    if not records:
        # No vendor master: each distinct normalised invoice vendor
        # name is its own entity at name strength.
        seen: dict[str, str] = {}
        for inv in data.invoices:
            key = normalise_name(inv.vendor_ref) or inv.vendor_ref
            if key not in seen:
                seen[key] = f"V{len(seen) + 1:03d}"
                res.entity_strength[seen[key]] = "name"
                res.entity_label[seen[key]] = inv.vendor_ref
                res.table.append({
                    "vendor_key": inv.vendor_ref, "name": inv.vendor_ref,
                    "entity": seen[key], "rule": "name (no vendor master)",
                })
            inv.entity_id = seen[key]
        _apply_series_prefixes(data)
        return res

    # Group master records by the strict rules, strongest first.
    groups: list[set] = [{i} for i in range(len(records))]
    rule_of_pair: dict[frozenset, str] = {}

    def merge_pass(key_fn, rule: str) -> None:
        nonlocal groups
        index: dict[str, list[int]] = {}
        for i, rec in enumerate(records):
            key = key_fn(rec)
            if key:
                index.setdefault(key, []).append(i)
        for idxs in index.values():
            if len(idxs) > 1:
                for a in idxs:
                    for b in idxs:
                        if a < b:
                            rule_of_pair.setdefault(frozenset((a, b)), rule)
                groups.append(set(idxs))
        groups = _union_find_merge(groups, {})

    merge_pass(lambda r: r.tax_id, "tax_id")
    merge_pass(lambda r: r.bank_hash, "bank_account")
    merge_pass(lambda r: r.name_norm, "name")

    # Entity strength = strongest rule that merged any pair inside.
    group_list = sorted(groups, key=lambda g: min(g))
    entity_ids: dict[int, str] = {}
    for n, group in enumerate(group_list, start=1):
        entity_id = f"V{n:03d}"
        strength = "name"
        for pair, rule in rule_of_pair.items():
            if pair <= group:
                if rule == "tax_id":
                    strength = "tax_id"
                    break
                if rule == "bank_account":
                    strength = "bank"
        res.entity_strength[entity_id] = strength
        res.entity_records[entity_id] = [records[i] for i in sorted(group)]
        res.entity_label[entity_id] = records[min(group)].name_raw
        for i in group:
            entity_ids[i] = entity_id
            records[i].entity_id = entity_id
            res.entity_of_record[id(records[i])] = entity_id
            res.table.append({
                "vendor_key": records[i].vendor_key,
                "name": records[i].name_raw,
                "entity": entity_id,
                "rule": strength,
            })

    # Fuzzy candidates: high token similarity + a shared secondary
    # signal, across different entities. DET-5 material only.
    for a in range(len(records)):
        for b in range(a + 1, len(records)):
            ra, rb = records[a], records[b]
            if entity_ids[a] == entity_ids[b]:
                continue
            ratio = token_set_ratio(name_tokens(ra.name_norm), name_tokens(rb.name_norm))
            if ratio < 0.92:
                continue
            shared = ""
            if ra.email_domain and ra.email_domain == rb.email_domain:
                shared = "email_domain"
            elif ra.phone and ra.phone == rb.phone:
                shared = "phone"
            elif ra.city and ra.city == rb.city:
                shared = "city"
            if shared:
                res.candidates.append({
                    "a": a, "b": b, "ratio": round(ratio, 3), "shared": shared,
                    "entity_a": entity_ids[a], "entity_b": entity_ids[b],
                })

    # Attach invoice / payment / change rows to entities.
    by_key: dict[str, str] = {}
    by_name: dict[str, str] = {}
    for i, rec in enumerate(records):
        by_key.setdefault(rec.vendor_key, entity_ids[i])
        by_name.setdefault(rec.name_norm, entity_ids[i])
        by_name.setdefault(normalise_name(rec.vendor_key), entity_ids[i])

    orphan_entities: dict[str, str] = {}

    def attach(ref: str) -> str:
        if ref in by_key:
            return by_key[ref]
        norm = normalise_name(ref)
        if norm in by_name:
            return by_name[norm]
        if ref not in orphan_entities:
            entity_id = f"VX{len(orphan_entities) + 1:03d}"
            orphan_entities[ref] = entity_id
            res.entity_strength[entity_id] = "self"
            res.entity_label[entity_id] = ref
            res.table.append({
                "vendor_key": ref, "name": ref, "entity": entity_id,
                "rule": "unmatched (own entity)",
            })
        return orphan_entities[ref]

    for inv in data.invoices:
        inv.entity_id = attach(inv.vendor_ref)
    for pay in data.payments:
        pay.entity_id = attach(pay.vendor_ref)
    for chg in data.changes:
        chg.entity_id = attach(chg.vendor_ref)

    _apply_series_prefixes(data)
    return res


def _apply_series_prefixes(data: ScanData) -> None:
    """Per resolved vendor, strip a leading series prefix from
    invoice numbers where the vendor's own numbers prove it is a
    series marker (ARCHITECTURE.md)."""
    by_entity: dict[str, list[InvoiceRow]] = {}
    for inv in data.invoices:
        by_entity.setdefault(inv.entity_id, []).append(inv)
    for rows in by_entity.values():
        mapping = strip_series_prefixes([r.invoice_no for r in rows if r.invoice_no])
        for r in rows:
            r.canonical_no = mapping.get(r.invoice_no, r.invoice_no)


def generic_only_overlap(a_norm: str, b_norm: str) -> bool:
    """True when two names share only generic tokens (below the
    DET-5 noise floor)."""
    shared = name_tokens(a_norm) & name_tokens(b_norm)
    return bool(shared) and shared <= GENERIC_TOKENS
