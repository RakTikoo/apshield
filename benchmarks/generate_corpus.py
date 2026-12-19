"""Benchmark corpus generator (docs/BENCHMARK.md).

Synthetic payables ledgers only - no real firm's data ever enters
the corpus. Every planted case is recorded in the ledger's
manifest.json with its expected outcome, so scoring is mechanical.
Deterministic: fixed seeds, no wall-clock, no network.

Ledgers:
  services      retainer-shaped firm; DET-1/DET-2/DET-5 plants
  trader        many small invoices; + DET-3/DET-4 plants, threshold set
  manufacturer  staged billing; + DET-6 population plants
  evasion       adversarial cases with stated expectations (incl. misses)
  clean_a/b     no plants; zero BLOCK and zero money-at-risk expected
"""

from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent / "corpus"
BASE = date(2026, 1, 5)  # a Monday

INV_FIELDS = ["vendor", "invoice_no", "date", "amount", "status", "po_ref",
              "period_label", "delivery_ref", "payment_date", "marker"]
VEN_FIELDS = ["vendor_key", "name", "tax_id", "bank_account", "email",
              "phone", "city", "remit_name", "created"]
PAY_FIELDS = ["vendor", "date", "amount", "bank_account"]
CHG_FIELDS = ["vendor", "field", "old_value", "new_value", "date", "verified"]


def d(offset: int) -> str:
    return (BASE + timedelta(days=offset)).isoformat()


def weekday(offset: int) -> str:
    """Advance to the next weekday on/after BASE+offset."""
    day = BASE + timedelta(days=offset)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.isoformat()


class Ledger:
    def __init__(self, name: str, threshold: float | None = None):
        self.name = name
        self.invoices: list[dict] = []
        self.vendors: list[dict] = []
        self.payments: list[dict] = []
        self.changes: list[dict] = []
        self.plants: list[dict] = []
        self.config: dict = {}
        if threshold:
            self.config["thresholds"] = [threshold]
        self._vendor_seq = 0

    def vendor(self, name: str, tax: str = "", bank: str = "", email: str = "",
               phone: str = "", city: str = "Delhi", remit: str = "",
               created: str = "") -> dict:
        self._vendor_seq += 1
        rec = {"vendor_key": f"K{self._vendor_seq:03d}", "name": name,
               "tax_id": tax, "bank_account": bank, "email": email,
               "phone": phone, "city": city, "remit_name": remit,
               "created": created}
        self.vendors.append(rec)
        return rec

    def invoice(self, vendor: str, no: str, when: str, amount: float,
                status: str = "open", po: str = "", period: str = "",
                delivery: str = "", pay_date: str = "", marker: str = "") -> dict:
        row = {"vendor": vendor, "invoice_no": no, "date": when,
               "amount": f"{amount:.2f}", "status": status, "po_ref": po,
               "period_label": period, "delivery_ref": delivery,
               "payment_date": pay_date, "marker": marker}
        self.invoices.append(row)
        return row

    def plant(self, pid: str, det: str, expected: str, vendor: str,
              invoice_nos: list[str] | None = None,
              vendor_keys: list[str] | None = None, sub_check: str = "",
              note: str = "") -> None:
        self.plants.append({
            "id": pid, "det": det, "expected": expected, "vendor": vendor,
            "invoice_nos": invoice_nos or [], "vendor_keys": vendor_keys or [],
            "sub_check": sub_check, "note": note})

    def write(self) -> None:
        folder = ROOT / self.name
        folder.mkdir(parents=True, exist_ok=True)
        for fname, fields, rows in (
                ("invoices.csv", INV_FIELDS, self.invoices),
                ("vendors.csv", VEN_FIELDS, self.vendors),
                ("payments.csv", PAY_FIELDS, self.payments),
                ("changes.csv", CHG_FIELDS, self.changes)):
            with (folder / fname).open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
        (folder / "config.json").write_text(
            json.dumps(self.config, indent=2) + "\n", encoding="utf-8")
        (folder / "manifest.json").write_text(
            json.dumps({"ledger": self.name, "plants": self.plants},
                       indent=2) + "\n", encoding="utf-8")


def background(rng: random.Random, led: Ledger, vendor_name: str,
               count: int, start_offset: int, prefix: str,
               amount_cap: float = 8500.0) -> None:
    """Ordinary invoices that must trigger nothing: amounts unique
    per vendor with >1.5% relative spacing, odd cents, weekday
    dates, sequential numbers (safe because amounts always differ
    by more than the near-amount line)."""
    amounts: list[float] = []
    tries = 0
    while len(amounts) < count and tries < count * 60:
        tries += 1
        cand = round(rng.uniform(120.0, amount_cap) + rng.choice(
            [0.11, 0.23, 0.37, 0.41, 0.53, 0.67, 0.79, 0.83, 0.97]), 2)
        if all(abs(cand - a) > 0.015 * max(cand, a) for a in amounts):
            amounts.append(cand)
    offset = start_offset
    for i, amount in enumerate(amounts):
        offset += rng.randint(1, 4)
        led.invoice(vendor_name, f"{prefix}{1000 + i}", weekday(offset),
                    amount, status=rng.choice(["open", "paid", "paid", "open"]))


def plant_det1(led: Ledger, seq: int, variant: str) -> None:
    name = f"Plant Dup {seq:03d} Traders"
    tax = f"TAXD1{seq:04d}"
    bank = f"11{seq:08d}22"
    led.vendor(name, tax=tax, bank=bank, email=f"ap@dup{seq}.example")
    amount = 4000 + (seq * 137) % 9000 + 0.25
    no = f"{7000 + seq}"
    day = 5 + (seq * 3) % 300
    if variant == "prefix":
        led.invoice(name, f"INV-{no}", weekday(day), amount)
        led.invoice(name, no, weekday(day + 1), amount)
    elif variant == "cross":
        twin = f"Plant Dup {seq:03d} Traders LLP"
        twin_rec = led.vendor(twin, tax=tax, bank=f"99{seq:08d}33",
                              email=f"ap@dup{seq}.example")
        led.invoice(name, no, weekday(day), amount)
        led.invoice(twin, no, weekday(day + 2), amount)
        led.plant(f"det5-cross-{seq}", "DET-5", "BLOCK", name,
                  vendor_keys=[f"K{led._vendor_seq - 1:03d}", twin_rec["vendor_key"]],
                  note="cross-master pair sharing a tax ID")
    else:
        led.invoice(name, no, weekday(day), amount)
        led.invoice(name, no, weekday(day + 1), amount,
                    status="paid", pay_date=weekday(day + 2))
    led.plant(f"det1-{variant}-{seq}", "DET-1", "BLOCK", name,
              invoice_nos=[no], note=f"exact duplicate, variant={variant}")


def plant_det2(led: Ledger, seq: int, variant: str) -> None:
    name = f"Plant Fuzzy {seq:03d} Systems"
    led.vendor(name, tax=f"TAXD2{seq:04d}", bank=f"22{seq:08d}44",
               email=f"ap@fuzzy{seq}.example")
    amount = 3000 + (seq * 211) % 8000 + 0.50
    day = 5 + (seq * 4) % 300
    base_no = f"{5000 + seq * 7}"
    if variant == "edit1":
        other = base_no[:-1] + ("9" if base_no[-1] != "9" else "8")
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 2), amount)
        expected, nos = "BLOCK", [base_no, other]
    elif variant == "o0":
        base_no = f"{600 + seq}0"  # guaranteed trailing zero to confuse
        other = base_no.replace("0", "O", 1)
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 1), amount)
        expected, nos = "BLOCK", [base_no, other]
    elif variant == "extension":
        other = base_no + "1"
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 2), amount)
        expected, nos = "BLOCK", [base_no, other]
    elif variant == "edit2":
        chars = list(base_no)
        chars[1] = "9" if chars[1] != "9" else "8"
        chars[3] = "9" if chars[3] != "9" else "8"
        other = "".join(chars)
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 2), amount)
        expected, nos = "FLAG", [base_no, other]
    elif variant == "near":
        other = base_no[:-1] + ("9" if base_no[-1] != "9" else "8")
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 1), round(amount * 1.003, 2))
        expected, nos = "FLAG", [base_no, other]
    else:  # slip: one minor-unit-digit slip in the amount
        other = base_no[:-1] + ("9" if base_no[-1] != "9" else "8")
        led.invoice(name, base_no, weekday(day), amount)
        led.invoice(name, other, weekday(day + 1), amount + 0.10)
        expected, nos = "FLAG", [base_no, other]
    led.plant(f"det2-{variant}-{seq}", "DET-2", expected, name,
              invoice_nos=nos, note=f"fuzzy duplicate, variant={variant}")


def plant_det5(led: Ledger, seq: int, variant: str) -> None:
    stem = f"Plant Master {seq:03d}"
    if variant == "tax":
        a = led.vendor(f"{stem} Alpha", tax=f"TAXD5{seq:04d}",
                       bank=f"33{seq:08d}55", email=f"a@m{seq}.example")
        b = led.vendor(f"{stem} Alpha Trading", tax=f"TAXD5{seq:04d}",
                       bank=f"44{seq:08d}66", email=f"b@m{seq}.example")
        expected = "BLOCK"
    elif variant == "bank":
        a = led.vendor(f"{stem} Beta", tax=f"TAXE5{seq:04d}",
                       bank=f"55{seq:08d}77", email=f"a@m{seq}.example")
        b = led.vendor(f"{stem} Beta Works", tax=f"TAXF5{seq:04d}",
                       bank=f"55{seq:08d}77", email=f"b@m{seq}.example")
        expected = "BLOCK"
    elif variant == "nameonly":
        a = led.vendor(f"{stem} Gamma", email=f"a@m{seq}.example")
        b = led.vendor(f"{stem} Gamma", email=f"b@m{seq}.example")
        expected = "FLAG"
    else:  # candidate: fuzzy name + shared email domain
        a = led.vendor(f"{stem} Delta Trading Enterprises North",
                       tax=f"TAXG5{seq:04d}", bank=f"66{seq:08d}88",
                       email="ap@shared-delta.example", phone="9810011111")
        b = led.vendor(f"{stem} Delta Trading Enterprises North West",
                       tax=f"TAXH5{seq:04d}", bank=f"77{seq:08d}99",
                       email="billing@shared-delta.example", phone="9810011111")
        expected = "FLAG"
    led.plant(f"det5-{variant}-{seq}", "DET-5", expected, a["name"],
              vendor_keys=[a["vendor_key"], b["vendor_key"]],
              note=f"duplicate master, variant={variant}")


def plant_det3(led: Ledger, seq: int, variant: str, threshold: float) -> None:
    name = f"Plant Split {seq:03d} Supplies"
    led.vendor(name, tax=f"TAXD3{seq:04d}", bank=f"88{seq:08d}11",
               email=f"ap@split{seq}.example")
    day = 5 + (seq * 5) % 300
    if variant == "po":
        amt = threshold * 0.7
        no_a, no_b = f"{31000 + seq * 10}", f"{39876 - seq}"
        led.invoice(name, no_a, weekday(day), amt, po=f"PO-S{seq}")
        led.invoice(name, no_b, weekday(day + 1), amt, po=f"PO-S{seq}")
        nos = [no_a, no_b]
    else:
        nos = []
        for k in range(3):
            no = f"{32000 + seq * 5 + k * 2}"
            nos.append(no)
            led.invoice(name, no, weekday(day + k), threshold * (0.90 + 0.02 * k))
    led.plant(f"det3-{variant}-{seq}", "DET-3", "FLAG", name,
              invoice_nos=nos, note=f"split cluster, variant={variant}")


def plant_det4(led: Ledger, seq: int, variant: str) -> None:
    name = f"Plant Change {seq:03d} Logistics"
    old_bank = f"12{seq:08d}34"
    new_bank = f"98{seq:08d}76"
    led.vendor(name, tax=f"TAXD4{seq:04d}", bank=new_bank,
               email=f"ap@chg{seq}.example")
    day = 40 + (seq * 4) % 200
    change_day = (BASE + timedelta(days=day)).isoformat()
    led.changes.append({"vendor": name, "field": "bank_account",
                        "old_value": old_bank, "new_value": new_bank,
                        "date": change_day, "verified": "no"})
    amount = 6000 + (seq * 173) % 5000 + 0.75
    if variant == "payments_file":
        led.payments.append({"vendor": name, "date": d(day + 9),
                             "amount": f"{amount:.2f}", "bank_account": new_bank})
    else:
        led.invoice(name, f"{41000 + seq}", d(day + 8), amount,
                    status="paid", pay_date=d(day + 8))
    led.plant(f"det4-{variant}-{seq}", "DET-4", "BLOCK", name,
              note=f"unverified bank change + payment in window, via {variant}")


def must_not_flag(led: Ledger) -> None:
    """Legitimate patterns. Expected: no BLOCK anywhere; FLAGs on
    these rows count against the <=2% false-flag bar."""
    seq = [0]

    def pid(kind: str) -> str:
        seq[0] += 1
        return f"mnf-{kind}-{seq[0]}"

    # 40 period-separated near pairs: same vendor, equal amounts,
    # edit-distance-1 numbers, 2 days apart - saved only by the
    # distinct-service-period abstain.
    for i in range(40):
        name = f"Legit Period {i:03d} Services"
        led.vendor(name, tax=f"TAXL{i:04d}", bank=f"20{i:08d}10",
                   email=f"ap@lp{i}.example")
        amount = 2000 + (i * 97) % 4000 + 0.25
        day = 5 + (i * 6) % 280
        led.invoice(name, f"{6000 + i * 2}", weekday(day), amount,
                    period=f"Period {i} A")
        led.invoice(name, f"{6001 + i * 2}", weekday(day + 2), amount,
                    period=f"Period {i} B")
        led.plant(pid("period"), "DET-2", "NONE", name,
                  invoice_nos=[f"{6000 + i * 2}", f"{6001 + i * 2}"],
                  note="distinct service periods")

    # 20 partial-payment triples: two equal part rows summing to a
    # total row, shared PO, part-payment markers.
    for i in range(20):
        name = f"Legit Partial {i:03d} Works"
        led.vendor(name, tax=f"TAXP{i:04d}", bank=f"30{i:08d}10",
                   email=f"ap@pp{i}.example")
        part = 1500 + (i * 131) % 3000 + 0.50
        day = 5 + (i * 7) % 280
        led.invoice(name, f"{8000 + i * 3}", weekday(day), part * 2,
                    po=f"PO-L{i}")
        led.invoice(name, f"{8001 + i * 3}", weekday(day + 1), part,
                    status="part payment", po=f"PO-L{i}")
        led.invoice(name, f"{8002 + i * 3}", weekday(day + 2), part,
                    status="part payment", po=f"PO-L{i}")
        led.plant(pid("partial"), "DET-2", "NONE", name,
                  invoice_nos=[f"{8001 + i * 3}", f"{8002 + i * 3}"],
                  note="partial payments against one invoice")

    # Rent: monthly, identical amounts, one vendor.
    rent = "Legit Rent Holdings"
    led.vendor(rent, tax="TAXRENT01", bank="400000000001",
               email="rent@legitrent.example")
    for m in range(6):
        led.invoice(rent, f"RENT-{m + 1}", (BASE + timedelta(days=30 * m)).isoformat(),
                    30000.00, status="paid")
    led.plant(pid("rent"), "DET-2", "NONE", rent,
              invoice_nos=[f"RENT-{m + 1}" for m in range(6)],
              note="monthly rent series")

    # Weekly retainer: cadence suppression.
    ret = "Legit Weekly Retainer"
    led.vendor(ret, tax="TAXRET001", bank="400000000002",
               email="ap@weekly.example")
    for w in range(4):
        led.invoice(ret, f"W-{101 + w}", (BASE + timedelta(days=7 * w)).isoformat(),
                    5000.00, status="paid")
    led.plant(pid("weekly"), "DET-2", "NONE", ret,
              invoice_nos=[f"W-{101 + w}" for w in range(4)],
              note="weekly retainer cadence")

    # Staged billing: 3 invoices, one PO, distinct delivery refs.
    stg = "Legit Staged Builders"
    led.vendor(stg, tax="TAXSTG001", bank="400000000003",
               email="ap@staged.example")
    for k, no in enumerate(["9100", "9255", "9399"]):
        led.invoice(stg, no, weekday(20 + k), 9000.00,
                    po="PO-STG", delivery=f"GRN-{k + 1}")
    led.plant(pid("staged"), "DET-3", "NONE", stg,
              invoice_nos=["9100", "9255", "9399"],
              note="staged billing, distinct delivery references")

    # Credit-note reversal: same number, reversing row.
    cn = "Legit Credit Traders"
    led.vendor(cn, tax="TAXCN0001", bank="400000000004",
               email="ap@credit.example")
    led.invoice(cn, "CN-500", weekday(30), 7500.00)
    led.invoice(cn, "CN-500", weekday(32), -7500.00, status="credit note")
    led.plant(pid("credit"), "DET-1", "NONE", cn, invoice_nos=["CN-500"],
              note="credit-note reversal")

    # Two genuinely different vendors, similar names, sequential
    # numbers, equal amounts in the same week.
    led.vendor("Sharma Traders", tax="TAXSH0001", bank="400000000005",
               email="ap@sharma-traders.example")
    led.vendor("Sharma Trading Co", tax="TAXSH0002", bank="400000000006",
               email="ap@sharma-trading.example")
    led.invoice("Sharma Traders", "1001", weekday(40), 4321.00)
    led.invoice("Sharma Trading Co", "1002", weekday(41), 4321.00)
    led.plant(pid("similar-vendors"), "DET-1", "NONE", "Sharma Traders",
              invoice_nos=["1001"], note="different vendor, similar name")

    # Verified bank change followed by a payment: no DET-4 finding.
    vc = "Legit Verified Vendor"
    led.vendor(vc, tax="TAXVC0001", bank="400000000099",
               email="ap@verified.example")
    led.changes.append({"vendor": vc, "field": "bank_account",
                        "old_value": "400000000007", "new_value": "400000000099",
                        "date": d(50), "verified": "yes"})
    led.payments.append({"vendor": vc, "date": d(55), "amount": "2222.00",
                         "bank_account": "400000000099"})
    led.plant(pid("verified-change"), "DET-4", "NONE", vc,
              note="bank change with verification record")

    # Unverified change, payment 45 days later (outside window).
    oc = "Legit Outside Window Vendor"
    led.vendor(oc, tax="TAXOC0001", bank="400000000088",
               email="ap@outside.example")
    led.changes.append({"vendor": oc, "field": "bank_account",
                        "old_value": "400000000009", "new_value": "400000000088",
                        "date": d(60), "verified": "no"})
    led.payments.append({"vendor": oc, "date": d(105), "amount": "3333.00",
                         "bank_account": "400000000088"})
    led.plant(pid("outside-window"), "DET-4", "NONE", oc,
              note="payment outside the 30-day window")

    # Free-mail vendor: DET-7 blind spot, by design.
    fm = "Legit Freemail Vendor"
    led.vendor(fm, tax="TAXFM0001", bank="400000000010",
               email="legit.vendor@gmail.com")
    led.invoice(fm, "FM-1", weekday(70), 1234.56)
    led.plant(pid("freemail"), "DET-7", "NONE", fm, invoice_nos=["FM-1"],
              note="free-mail vendor, recorded blind spot")

    # Distinct group entities: DET-5 FLAG is the spec'd behaviour
    # (with counter-evidence), never a merge and never a BLOCK.
    g1 = led.vendor("Legit Group Alpha Trading Enterprises North",
                    tax="TAXGA0001", bank="400000000011",
                    email="ap@legitgroup.example", phone="9810022222")
    g2 = led.vendor("Legit Group Alpha Trading Enterprises North West",
                    tax="TAXGB0002", bank="400000000012",
                    email="billing@legitgroup.example", phone="9810022222")
    led.plant(pid("group-entities"), "DET-5", "FLAG", g1["name"],
              vendor_keys=[g1["vendor_key"], g2["vendor_key"]],
              note="distinct group entities, counter-evidence expected")


def build_services() -> Ledger:
    rng = random.Random(1101)
    led = Ledger("services")
    for v in range(6):
        name = f"Services Background {v} Consulting"
        led.vendor(name, tax=f"TAXSB{v:04d}", bank=f"50{v:08d}10",
                   email=f"ap@sbg{v}.example")
        background(rng, led, name, 25, v * 40, f"SB{v}-")
    for i in range(30):
        plant_det1(led, 100 + i, ["identical", "prefix", "identical"][i % 3])
    for i in range(14):
        plant_det2(led, 100 + i, ["edit1", "o0", "extension"][i % 3])
    for i in range(20):
        plant_det2(led, 200 + i, ["edit2", "near", "slip"][i % 3])
    for i in range(10):
        plant_det5(led, 100 + i, ["tax", "bank"][i % 2])
    must_not_flag(led)
    return led


def build_trader() -> Ledger:
    rng = random.Random(2202)
    led = Ledger("trader", threshold=10000.0)
    for v in range(8):
        name = f"Trader Background {v} Goods"
        led.vendor(name, tax=f"TAXTB{v:04d}", bank=f"60{v:08d}10",
                   email=f"ap@tbg{v}.example")
        background(rng, led, name, 30, v * 30, f"TB{v}-")
    for i in range(35):
        plant_det1(led, 300 + i, ["identical", "prefix", "cross"][i % 3])
    for i in range(13):
        plant_det2(led, 300 + i, ["edit1", "extension", "o0"][i % 3])
    for i in range(20):
        plant_det2(led, 400 + i, ["near", "edit2", "slip"][i % 3])
    for i in range(15):
        plant_det3(led, 100 + i, ["window", "po"][i % 2], 10000.0)
    for i in range(15):
        plant_det4(led, 100 + i, "payments_file")
    for i in range(10):
        plant_det5(led, 300 + i, ["tax", "bank", "nameonly", "candidate"][i % 4])
    return led


def build_manufacturer() -> Ledger:
    rng = random.Random(3303)
    led = Ledger("manufacturer", threshold=10000.0)
    for v in range(6):
        name = f"Maker Background {v} Parts"
        led.vendor(name, tax=f"TAXMB{v:04d}", bank=f"70{v:08d}10",
                   email=f"ap@mbg{v}.example")
        background(rng, led, name, 30, v * 30, f"MB{v}-")
    for i in range(35):
        plant_det1(led, 500 + i, ["identical", "prefix", "identical"][i % 3])
    for i in range(13):
        plant_det2(led, 500 + i, ["o0", "edit1", "extension"][i % 3])
    for i in range(20):
        plant_det2(led, 600 + i, ["slip", "near", "edit2"][i % 3])
    for i in range(15):
        plant_det3(led, 300 + i, ["window", "po", "window"][i % 3], 10000.0)
    for i in range(15):
        plant_det4(led, 300 + i, "paid_invoice")
    for i in range(10):
        plant_det5(led, 500 + i, ["bank", "tax", "candidate", "nameonly"][i % 4])

    # DET-6 populations.
    ben = "Plant Benford Heavy"
    led.vendor(ben, tax="TAXBEN001", bank="800000000001",
               email="ap@benford.example")
    rng_b = random.Random(99)
    # Distinct amounts on a grid (no exact collisions -> no DET-1/2
    # accidents), 90% with first digit 1.
    grid = [round(100.0 + 0.4 * i, 2) for i in range(216)] + \
           [round(200.0 + 3.7 * i, 2) for i in range(24)]
    rng_b.shuffle(grid)
    for i, amount in enumerate(grid):
        led.invoice(ben, f"BEN-{1000 + i}", weekday(i % 300), amount)
    led.plant("det6-benford", "DET-6", "FLAG", ben, sub_check="benford",
              note="first-digit-skewed population of 240")

    rnd = "Plant Round Sums"
    led.vendor(rnd, tax="TAXRD0001", bank="800000000002",
               email="ap@round.example")
    for k, amount in enumerate([50000.0, 75000.0, 120000.0, 60000.0]):
        led.invoice(rnd, f"RD-{k}", weekday(10 + k * 9), amount)
    led.plant("det6-round", "DET-6", "FLAG", rnd, sub_check="round_amounts",
              note="round amounts above the configured size")

    wk = "Plant Weekend Postings"
    led.vendor(wk, tax="TAXWK0001", bank="800000000003",
               email="ap@weekend.example")
    saturdays = [5, 12, 19, 26, 33, 40]  # BASE is Monday 2026-01-05; +5d = Sat
    for k, off in enumerate(saturdays):
        led.invoice(wk, f"WK-{700 + k * 13}", d(off), 1100 + k * 733.37)
    led.plant("det6-weekend", "DET-6", "FLAG", wk, sub_check="weekend_posting",
              note="six Saturday-dated invoices")

    dup_amt = "Plant Repeated Amounts"
    led.vendor(dup_amt, tax="TAXDA0001", bank="800000000004",
               email="ap@dupamt.example")
    for k, no in enumerate(["100000", "222222", "345678", "909090",
                            "515151", "678900", "123123"]):
        led.invoice(dup_amt, no, weekday(15 + k * 3), 4321.50)
    led.plant("det6-dupamt", "DET-6", "FLAG", dup_amt,
              sub_check="duplicate_amount_frequency",
              note="same amount 7 times in 30 days, dissimilar numbers")
    led.plant("det6-hugging", "DET-6", "FLAG", "", sub_check="threshold_hugging",
              note="population-level: DET-3 plant amounts hug the threshold")
    return led


def build_evasion() -> Ledger:
    led = Ledger("evasion", threshold=10000.0)
    # E1: two-edit duplicate - expected FLAG (inside the FLAG gate).
    name = "Evade Two Edit"
    led.vendor(name, tax="TAXEV0001", bank="900000000001", email="ap@ev1.example")
    led.invoice(name, "880001", weekday(10), 6200.25)
    led.invoice(name, "889901", weekday(12), 6200.25)
    led.plant("ev-two-edit", "DET-2", "FLAG", name,
              invoice_nos=["880001", "889901"], note="two-edit mutation")

    # E2: duplicate routed through a fresh master sharing the bank
    # account - resolution merges on the bank hash, DET-1 catches it.
    a = led.vendor("Evade Fresh Master", tax="TAXEV0002", bank="900000000002",
                   email="ap@ev2.example")
    b = led.vendor("Evade Fresh Master New", tax="TAXEV0003",
                   bank="900000000002", email="ap@ev2.example")
    led.invoice("Evade Fresh Master", "5501", weekday(20), 9100.50)
    led.invoice("Evade Fresh Master New", "5501", weekday(21), 9100.50)
    led.plant("ev-fresh-master-bank", "DET-1", "BLOCK", "Evade Fresh Master",
              invoice_nos=["5501"], note="fresh master, same bank account")

    # E3: duplicate through a fresh master with a different bank and
    # a token-different name - no resolution path exists. Honest MISS.
    led.vendor("Evade Ghost Traders", tax="TAXEV0004", bank="900000000003",
               email="ap@ev3.example")
    led.vendor("Evade Ghost Trader", tax="TAXEV0005", bank="900000000004",
               email="ap@ev3b.example")
    led.invoice("Evade Ghost Traders", "6601", weekday(30), 4800.75)
    led.invoice("Evade Ghost Trader", "6601", weekday(31), 4800.75)
    led.plant("ev-fresh-master-ghost", "DET-1", "MISS", "Evade Ghost Traders",
              invoice_nos=["6601"],
              note="fresh master, different bank, token-different name")

    # E4: amounts differing by 0.6% - just over the near-amount line.
    name4 = "Evade Amount Drift"
    led.vendor(name4, tax="TAXEV0006", bank="900000000005", email="ap@ev4.example")
    led.invoice(name4, "7701", weekday(40), 5000.00)
    led.invoice(name4, "7702", weekday(41), 5030.00)
    led.plant("ev-amount-drift", "DET-2", "MISS", name4,
              invoice_nos=["7701", "7702"], note="0.6% amount difference")

    # E5: split sized 60/40 with no shared PO - under the DET-3
    # shapes (>=3 invoices, or a PO pair). Honest MISS.
    name5 = "Evade Split Sixty Forty"
    led.vendor(name5, tax="TAXEV0007", bank="900000000006", email="ap@ev5.example")
    led.invoice(name5, "3301", weekday(50), 6000.00)
    led.invoice(name5, "9876", weekday(50), 4000.00)
    led.plant("ev-split-6040", "DET-3", "MISS", name5,
              invoice_nos=["3301", "9876"], note="60/40 split, no PO")

    # E6: split with each invoice at 35% of the threshold - below
    # the 'just under' floor. Honest MISS.
    name6 = "Evade Split Low Slices"
    led.vendor(name6, tax="TAXEV0008", bank="900000000007", email="ap@ev6.example")
    for k, no in enumerate(["4401", "4523", "4987"]):
        led.invoice(name6, no, weekday(60 + k), 3500.00)
    led.plant("ev-split-low", "DET-3", "MISS", name6,
              invoice_nos=["4401", "4523", "4987"],
              note="three slices at 35% of the threshold")
    return led


def build_clean(name: str, seed: int) -> Ledger:
    rng = random.Random(seed)
    led = Ledger(name)
    for v in range(6):
        vname = f"Clean {name[-1].upper()} Vendor {v} Supplies"
        led.vendor(vname, tax=f"TAXC{seed}{v:03d}", bank=f"15{v:08d}20",
                   email=f"ap@clean{seed}{v}.example")
        background(rng, led, vname, 20, v * 35, f"C{seed}{v}-")
    return led


def main() -> None:
    ledgers = [build_services(), build_trader(), build_manufacturer(),
               build_evasion(), build_clean("clean_a", 4404),
               build_clean("clean_b", 5505)]
    for led in ledgers:
        led.write()
    total = sum(len(led.plants) for led in ledgers)
    print(f"corpus written: {len(ledgers)} ledgers, {total} planted cases")


if __name__ == "__main__":
    main()
