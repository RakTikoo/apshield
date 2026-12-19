"""DET-6 - Round-amount and statistical anomalies. FLAG only,
permanently. Statistics describe populations; a single round
invoice is usually a contract milestone.

Sub-checks: round amounts, threshold hugging, Benford first-digit
deviation, weekend posting, duplicate-amount frequency. Vendors on
a fixed-price cadence (retainers, rent, SaaS - detected as a
regular same-amount cadence) are excluded from the round-amount
and Benford sub-checks: their amounts are round and regular by
contract.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..model import ClassResult, Finding, InvoiceRow, ScanData
from ..resolve import Resolution
from .common import invoice_evidence
from .fuzzy_dup import _cadence_of

BENFORD_MIN_POPULATION = 200
BENFORD_CHI2_CRITICAL = 20.090  # df=8, p=0.01
WEEKEND_MIN_COUNT = 5
WEEKEND_MIN_SHARE = 0.25
DUP_AMOUNT_MIN = 6
DUP_AMOUNT_WINDOW_DAYS = 30


def _first_digit(amount_minor: int) -> int:
    major = abs(amount_minor) // 100
    while major >= 10:
        major //= 10
    return major


def _is_round(amount_minor: int, step_minor: int) -> bool:
    return amount_minor != 0 and amount_minor % step_minor == 0


def run(data: ScanData, resolution: Resolution) -> ClassResult:
    notes: list[str] = []
    result = ClassResult(det="DET-6", coverage="covered", coverage_note="")
    label = resolution.entity_label.get

    by_entity: dict[str, list[InvoiceRow]] = defaultdict(list)
    for inv in data.invoices:
        if inv.payable:
            by_entity[inv.entity_id].append(inv)

    # Fixed-price cadence vendors: excluded from round/Benford.
    cadence_entities: set[str] = set()
    for entity_id, rows in by_entity.items():
        by_amount: dict[int, list[InvoiceRow]] = defaultdict(list)
        for r in rows:
            by_amount[r.amount_minor].append(r)
        if any(_cadence_of(g) for g in by_amount.values()):
            cadence_entities.add(entity_id)

    # --- round amounts -------------------------------------------------
    round_min_major = float(data.config.get("round_amount_min", 10000))
    round_step_major = float(data.config.get("round_amount_step", 1000))
    round_min = int(round(round_min_major * 100))
    round_step = int(round(round_step_major * 100))
    round_rows: dict[str, list[InvoiceRow]] = defaultdict(list)
    for entity_id, rows in by_entity.items():
        if entity_id in cadence_entities:
            continue
        for r in rows:
            if r.amount_minor >= round_min and _is_round(r.amount_minor, round_step):
                round_rows[entity_id].append(r)
    for entity_id, rows in sorted(round_rows.items()):
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda r: r.row)
        result.findings.append(Finding(
            det="DET-6", tier="FLAG",
            title=(f"Round amounts: {len(rows)} invoices from "
                   f"{label(entity_id, entity_id)} at or above "
                   f"{round_min_major:,.0f} are exact multiples of "
                   f"{round_step_major:,.0f} - real invoices are rarely "
                   "exactly round; shown as a population signal only"),
            rows=[invoice_evidence(r) for r in rows[:10]],
            keys={"resolved_vendor": entity_id, "round_count": len(rows),
                  "sub_check": "round_amounts"},
            counter_evidence=[],
            money_at_risk_minor=sum(r.amount_minor or 0 for r in rows),
            currency=data.currency, first_row=rows[0].row))

    # --- threshold hugging (population-level DET-3 shape) --------------
    thresholds = data.config.get("thresholds") or []
    if thresholds:
        for t_major in thresholds:
            t = int(round(float(t_major) * 100))
            hugging = [inv for inv in data.invoices
                       if inv.payable and inv.amount_minor is not None
                       and 0.9 * t <= inv.amount_minor < t]
            if len(hugging) >= 5:
                hugging.sort(key=lambda r: r.row)
                result.findings.append(Finding(
                    det="DET-6", tier="FLAG",
                    title=(f"Threshold hugging: {len(hugging)} invoices sit "
                           f"within 10% under the approval threshold "
                           f"{float(t_major):,.0f} across the payables set"),
                    rows=[invoice_evidence(r) for r in hugging[:10]],
                    keys={"threshold_minor": t, "count": len(hugging),
                          "sub_check": "threshold_hugging"},
                    counter_evidence=[],
                    money_at_risk_minor=sum(r.amount_minor or 0 for r in hugging),
                    currency=data.currency, first_row=hugging[0].row))
    else:
        notes.append("threshold-hugging sub-check NOT COVERED (no thresholds configured)")

    # --- Benford --------------------------------------------------------
    def benford(rows: list[InvoiceRow], scope: str, entity_id: str = "") -> None:
        if len(rows) < BENFORD_MIN_POPULATION:
            notes.append(f"Benford sub-check NOT COVERED for {scope} "
                         f"({len(rows)} invoices < {BENFORD_MIN_POPULATION})")
            return
        observed = Counter(_first_digit(r.amount_minor) for r in rows
                           if r.amount_minor and r.amount_minor >= 100)
        n = sum(observed.values())
        if n < BENFORD_MIN_POPULATION:
            notes.append(f"Benford sub-check NOT COVERED for {scope} "
                         f"({n} usable invoices < {BENFORD_MIN_POPULATION})")
            return
        chi2 = 0.0
        expected = {}
        for d in range(1, 10):
            exp = n * math.log10(1 + 1 / d)
            expected[d] = round(exp, 1)
            chi2 += (observed.get(d, 0) - exp) ** 2 / exp
        if chi2 > BENFORD_CHI2_CRITICAL:
            top = sorted(rows, key=lambda r: -(r.amount_minor or 0))[:10]
            result.findings.append(Finding(
                det="DET-6", tier="FLAG",
                title=(f"Benford deviation ({scope}): first-digit chi-square "
                       f"{chi2:.1f} exceeds the p=0.01 critical value "
                       f"{BENFORD_CHI2_CRITICAL} over {n} invoices - a "
                       "population signal, not a finding about any invoice"),
                rows=[invoice_evidence(r) for r in top],
                keys={"scope": scope, "resolved_vendor": entity_id,
                      "chi_square": round(chi2, 2), "population": n,
                      "observed_first_digits": {str(d): observed.get(d, 0) for d in range(1, 10)},
                      "expected_first_digits": {str(d): expected[d] for d in range(1, 10)},
                      "sub_check": "benford"},
                counter_evidence=[],
                money_at_risk_minor=0,
                currency=data.currency, first_row=top[0].row if top else 0))

    firm_rows = [inv for inv in data.invoices
                 if inv.payable and inv.entity_id not in cadence_entities]
    benford(firm_rows, "the whole payables set")
    for entity_id, rows in sorted(by_entity.items()):
        if entity_id not in cadence_entities:
            benford(rows, f"vendor {label(entity_id, entity_id)}", entity_id)

    # --- weekend posting -------------------------------------------------
    for entity_id, rows in sorted(by_entity.items()):
        dated = [r for r in rows if r.inv_date]
        weekend = [r for r in dated if r.inv_date.weekday() >= 5]
        if len(weekend) >= WEEKEND_MIN_COUNT and dated and \
                len(weekend) / len(dated) >= WEEKEND_MIN_SHARE:
            weekend.sort(key=lambda r: r.row)
            result.findings.append(Finding(
                det="DET-6", tier="FLAG",
                title=(f"Weekend posting: {len(weekend)} of {len(dated)} "
                       f"invoices from {label(entity_id, entity_id)} are "
                       "dated on Saturdays or Sundays"),
                rows=[invoice_evidence(r) for r in weekend[:10]],
                keys={"resolved_vendor": entity_id,
                      "weekend_count": len(weekend), "total_dated": len(dated),
                      "sub_check": "weekend_posting"},
                counter_evidence=[],
                money_at_risk_minor=sum(r.amount_minor or 0 for r in weekend),
                currency=data.currency, first_row=weekend[0].row))

    # --- duplicate amounts at unusual frequency --------------------------
    for entity_id, rows in sorted(by_entity.items()):
        if entity_id in cadence_entities:
            continue
        by_amount: dict[int, list[InvoiceRow]] = defaultdict(list)
        for r in rows:
            if r.inv_date:
                by_amount[r.amount_minor].append(r)
        for amount, group in sorted(by_amount.items()):
            group.sort(key=lambda r: r.inv_date)
            for start in range(len(group)):
                window = [r for r in group
                          if 0 <= (r.inv_date - group[start].inv_date).days
                          <= DUP_AMOUNT_WINDOW_DAYS]
                if len(window) >= DUP_AMOUNT_MIN:
                    result.findings.append(Finding(
                        det="DET-6", tier="FLAG",
                        title=(f"Repeated amount: {len(window)} invoices of "
                               f"exactly the same amount to "
                               f"{label(entity_id, entity_id)} within "
                               f"{DUP_AMOUNT_WINDOW_DAYS} days"),
                        rows=[invoice_evidence(r) for r in window[:10]],
                        keys={"resolved_vendor": entity_id,
                              "amount_minor": amount, "count": len(window),
                              "sub_check": "duplicate_amount_frequency"},
                        counter_evidence=[],
                        money_at_risk_minor=amount * len(window),
                        currency=data.currency, first_row=window[0].row))
                    break

    result.coverage_note = "; ".join(notes) if notes else "all sub-checks ran."
    return result
