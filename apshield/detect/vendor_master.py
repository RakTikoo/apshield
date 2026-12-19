"""DET-5 - Duplicate vendor master.

Two or more vendor records resolving to the same real entity.
Shared bank account or tax ID is BLOCK-tier evidence (it attaches
to DET-1/DET-2 as resolution evidence and stands as a master-data
finding in its own right); name-only matches are FLAG. Records
sharing only generic name tokens sit below the noise floor and are
counted as suppressed, never reported. Legitimately distinct group
entities (different tax IDs AND different bank accounts) are FLAG
with that counter-evidence attached - merging masters is a human
act; the tool only evidences it.
"""

from __future__ import annotations

from collections import defaultdict

from ..model import ClassResult, Finding, ScanData
from ..normalise import name_tokens, token_set_ratio
from ..resolve import GENERIC_TOKENS, Resolution, generic_only_overlap


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    if not data.vendors:
        return ClassResult(
            det="DET-5", coverage="not_covered",
            coverage_note="no vendor master supplied (--vendors) - duplicate "
                          "vendor records cannot be checked.")
    result = ClassResult(det="DET-5", coverage="covered",
                         coverage_note="vendor master supplied.")

    volume: dict[str, int] = defaultdict(int)
    for inv in data.invoices:
        if inv.amount_minor:
            # Volume per master record: match by key or name.
            volume[inv.vendor_ref] += inv.amount_minor

    def record_volume(rec) -> int:
        return volume.get(rec.vendor_key, 0) + volume.get(rec.name_raw, 0)

    emitted: set[frozenset] = set()

    def emit(records, tier, title, keys, counter):
        marker = frozenset(r.row for r in records)
        if marker in emitted:
            return
        emitted.add(marker)
        result.findings.append(Finding(
            det="DET-5", tier=tier, title=title,
            rows=[{"file": r.source_file, "row": r.row,
                   "vendor_key": r.vendor_key, "name": r.name_raw,
                   "tax_id": r.tax_id or "(none)",
                   "bank_masked": r.bank_mask or "(none)",
                   "payables_volume_minor": record_volume(r)}
                  for r in records],
            keys=keys, counter_evidence=counter,
            money_at_risk_minor=0, currency=data.currency,
            first_row=min(r.row for r in records),
        ))

    records = data.vendors
    # 1) Entities merged by resolution on a shared identifier.
    for entity_id, members in sorted(resolution.entity_records.items()):
        if len(members) < 2:
            continue
        strength = resolution.strength(entity_id)
        names = " / ".join(sorted({r.name_raw for r in members}))
        if strength in {"tax_id", "bank"}:
            shared = "tax ID" if strength == "tax_id" else "bank account"
            emit(members, "BLOCK",
                 f"Duplicate vendor master: {names} resolve to one entity "
                 f"sharing a {shared} - each master keyed independently "
                 "defeats per-vendor invoice-number checks",
                 {"resolved_vendor": entity_id, "shared": shared,
                  "resolution": strength}, [])
        else:
            emit(members, "FLAG",
                 f"Possible duplicate vendor master: {names} share a "
                 "normalised name but no tax ID or bank account is on "
                 "file to confirm they are one entity",
                 {"resolved_vendor": entity_id, "shared": "normalised_name",
                  "resolution": strength}, [])

    # 2) Fuzzy candidates from resolution (different entities).
    emitted_pairs: set[frozenset] = set()
    for cand in resolution.candidates:
        ra, rb = records[cand["a"]], records[cand["b"]]
        pair = frozenset((ra.row, rb.row))
        if pair in emitted_pairs:
            continue
        emitted_pairs.add(pair)
        counter: list[str] = []
        tier = "FLAG"
        if ra.tax_id and rb.tax_id and ra.tax_id != rb.tax_id \
                and ra.bank_hash and rb.bank_hash and ra.bank_hash != rb.bank_hash:
            counter.append("different tax IDs AND different bank accounts - "
                           "may be legitimately distinct entities under one "
                           "group; merging is a human decision")
        emit([ra, rb], tier,
             f"Possible duplicate vendor master: {ra.name_raw} / {rb.name_raw} "
             f"(name similarity {cand['ratio']}, shared {cand['shared']})",
             {"name_similarity": cand["ratio"], "shared_signal": cand["shared"],
              "resolution": "candidate"}, counter)

    # 3) Noise floor accounting: name-similar pairs that share only
    # generic tokens and no identifier are suppressed, not reported.
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            ra, rb = records[i], records[j]
            if ra.entity_id and ra.entity_id == rb.entity_id:
                continue
            ratio = token_set_ratio(name_tokens(ra.name_norm), name_tokens(rb.name_norm))
            if 0.5 <= ratio < 0.92 and generic_only_overlap(ra.name_norm, rb.name_norm):
                result.suppressed["generic_name_overlap"] = \
                    result.suppressed.get("generic_name_overlap", 0) + 1
    return result
