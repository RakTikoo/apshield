"""Benchmark runner (docs/BENCHMARK.md).

Regenerates the corpus, runs the scanner over every ledger, scores
findings against the manifests mechanically, checks the bars, and
writes benchmarks/results.json. Bars (frozen before the run):

  DET-1 precision 100%, recall >= 99%
  DET-2 BLOCK precision >= 99%, FLAG recall >= 90%
  must-NOT-flag set: 0 BLOCK findings; FLAG false-flag rate <= 2%
  DET-5 recall >= 95% on shared bank/tax-ID masters
  DET-3 / DET-4 pattern recall >= 90% (inputs present)
  DET-4 NOT COVERED in 100% of no-history runs
  clean controls: 0 BLOCK findings, 0 money at risk
  determinism: same ledger twice -> byte-identical JSON report
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apshield import detect  # noqa: E402
from apshield.ingest import load_scan  # noqa: E402
from apshield.report import build_report, render_json  # noqa: E402
from apshield.resolve import resolve_vendors  # noqa: E402
from benchmarks.generate_corpus import main as generate  # noqa: E402

ROOT = Path(__file__).parent / "corpus"
LEDGERS = ["services", "trader", "manufacturer", "evasion", "clean_a", "clean_b"]


def run_ledger(name: str, with_changes: bool = True) -> tuple[dict, list]:
    folder = ROOT / name
    config = json.loads((folder / "config.json").read_text())
    manifest = json.loads((folder / "manifest.json").read_text())
    changes = folder / "changes.csv"
    if not with_changes or not any(
            line.strip() for line in changes.read_text().splitlines()[1:]):
        changes_arg = None
    else:
        changes_arg = changes
    data = load_scan(folder / "invoices.csv", folder / "vendors.csv",
                     folder / "payments.csv", changes_arg, config, {})
    resolution = resolve_vendors(data)
    results = detect.run_all(data, resolution)
    report = build_report(data, resolution, results)
    return report, manifest["plants"]


def finding_matches(finding: dict, plant: dict, label_of: dict) -> bool:
    if finding["det"] != plant["det"]:
        return False
    if plant["det"] == "DET-6":
        if finding["keys"].get("sub_check") != plant["sub_check"]:
            return False
        if not plant["vendor"]:
            return True
        if finding["keys"].get("scope", "").find(plant["vendor"]) >= 0:
            return True
        return any(r.get("vendor") == plant["vendor"] for r in finding["rows"])
    if plant["det"] == "DET-5":
        keys = {r.get("vendor_key") for r in finding["rows"]}
        return set(plant["vendor_keys"]) <= keys
    if plant["det"] == "DET-4":
        return any(r.get("vendor") == plant["vendor"] for r in finding["rows"])
    # Invoice-row classes: the finding must cover the planted rows.
    nos = {r.get("invoice_no") for r in finding["rows"]}
    vendors = {r.get("vendor") for r in finding["rows"]}
    return set(plant["invoice_nos"]) <= nos and plant["vendor"] in vendors


def main() -> int:
    generate()
    all_plants: list[dict] = []
    reports: dict[str, dict] = {}
    for name in LEDGERS:
        report, plants = run_ledger(name)
        reports[name] = report
        for plant in plants:
            all_plants.append({**plant, "ledger": name})

    findings: list[dict] = []
    for name, report in reports.items():
        for f in report["findings"]:
            findings.append({**f, "ledger": name})

    def matched_plants(det: str, expected: str) -> tuple[int, int, list[str]]:
        plants = [p for p in all_plants
                  if p["det"] == det and p["expected"] == expected
                  and p["ledger"] != "evasion"]
        hit, missed = 0, []
        for plant in plants:
            ok = any(finding_matches(f, plant, {}) and f["tier"] == expected
                     for f in findings if f["ledger"] == plant["ledger"])
            if ok:
                hit += 1
            else:
                missed.append(plant["id"])
        return hit, len(plants), missed

    def class_findings(det: str, tier: str | None = None) -> list[dict]:
        out = [f for f in findings if f["det"] == det and f["ledger"] != "evasion"]
        if tier:
            out = [f for f in out if f["tier"] == tier]
        return out

    def precision(det: str, tier: str | None = None) -> tuple[int, int]:
        fs = class_findings(det, tier)
        plants = [p for p in all_plants if p["det"] == det
                  and p["expected"] in {"BLOCK", "FLAG"} and p["ledger"] != "evasion"]
        good = sum(1 for f in fs
                   if any(finding_matches(f, p, {}) and p["ledger"] == f["ledger"]
                          for p in plants))
        return good, len(fs)

    metrics: dict = {}

    hit, total, missed = matched_plants("DET-1", "BLOCK")
    good, made = precision("DET-1")
    metrics["det1"] = {"recall": [hit, total], "precision": [good, made],
                       "missed": missed}

    hit, total, missed = matched_plants("DET-2", "BLOCK")
    good, made = precision("DET-2", "BLOCK")
    metrics["det2_block"] = {"recall": [hit, total], "precision": [good, made],
                             "missed": missed}
    hit, total, missed = matched_plants("DET-2", "FLAG")
    metrics["det2_flag"] = {"recall": [hit, total], "missed": missed}

    hit, total, missed = matched_plants("DET-3", "FLAG")
    metrics["det3"] = {"recall": [hit, total], "missed": missed}
    hit, total, missed = matched_plants("DET-4", "BLOCK")
    metrics["det4"] = {"recall": [hit, total], "missed": missed}

    det5_plants = [p for p in all_plants if p["det"] == "DET-5"
                   and p["expected"] == "BLOCK" and p["ledger"] != "evasion"]
    det5_hit = sum(1 for p in det5_plants
                   if any(finding_matches(f, p, {}) and f["tier"] == "BLOCK"
                          for f in findings if f["ledger"] == p["ledger"]))
    metrics["det5_shared_id"] = {"recall": [det5_hit, len(det5_plants)],
                                 "missed": [p["id"] for p in det5_plants
                                            if not any(finding_matches(f, p, {})
                                                       and f["tier"] == "BLOCK"
                                                       for f in findings
                                                       if f["ledger"] == p["ledger"])]}
    hit, total, missed = matched_plants("DET-5", "FLAG")
    metrics["det5_flag"] = {"recall": [hit, total], "missed": missed}
    hit, total, missed = matched_plants("DET-6", "FLAG")
    metrics["det6"] = {"recall": [hit, total], "missed": missed}

    # Must-NOT-flag integrity.
    none_plants = [p for p in all_plants if p["expected"] == "NONE"]
    block_on_mnf = 0
    flag_on_mnf = 0
    mnf_detail = []
    for plant in none_plants:
        rows_nos = set(plant["invoice_nos"])
        rows_keys = set(plant["vendor_keys"])
        hit_block = hit_flag = False
        for f in findings:
            if f["ledger"] != plant["ledger"]:
                continue
            f_nos = {r.get("invoice_no") for r in f["rows"]}
            f_keys = {r.get("vendor_key") for r in f["rows"]}
            f_vendors = {r.get("vendor") for r in f["rows"]}
            overlap = (rows_nos and rows_nos & f_nos) or \
                      (rows_keys and rows_keys & f_keys) or \
                      (not rows_nos and not rows_keys and plant["vendor"] in f_vendors)
            if overlap:
                if f["tier"] == "BLOCK":
                    hit_block = True
                else:
                    hit_flag = True
        block_on_mnf += 1 if hit_block else 0
        flag_on_mnf += 1 if hit_flag else 0
        if hit_block or hit_flag:
            mnf_detail.append({"id": plant["id"],
                               "block": hit_block, "flag": hit_flag})
    metrics["must_not_flag"] = {
        "cases": len(none_plants), "block_hits": block_on_mnf,
        "flag_hits": flag_on_mnf, "detail": mnf_detail}

    # Evasion expectations.
    evasion = []
    for plant in [p for p in all_plants if p["ledger"] == "evasion"]:
        found = any(finding_matches(f, plant, {})
                    for f in findings if f["ledger"] == "evasion")
        observed = "found" if found else "missed"
        ok = (plant["expected"] == "MISS") == (not found) or \
             (plant["expected"] in {"BLOCK", "FLAG"} and found)
        evasion.append({"id": plant["id"], "expected": plant["expected"],
                        "observed": observed, "as_expected": ok})
    metrics["evasion"] = evasion

    # Clean controls.
    clean = {}
    for name in ("clean_a", "clean_b"):
        rep = reports[name]
        clean[name] = {"block": rep["summary"]["block_findings"],
                       "money_at_risk_minor": rep["summary"]["money_at_risk_minor"]}
    metrics["clean_controls"] = clean

    # DET-4 coverage honesty: rerun every ledger with no changes file.
    coverage_ok = 0
    coverage_runs = 0
    for name in LEDGERS:
        report, _ = run_ledger(name, with_changes=False)
        coverage_runs += 1
        if report["coverage"]["DET-4"]["status"] == "not_covered":
            coverage_ok += 1
    metrics["det4_not_covered"] = [coverage_ok, coverage_runs]

    # Determinism.
    rep_a, _ = run_ledger("services")
    rep_b, _ = run_ledger("services")
    metrics["determinism"] = render_json(rep_a) == render_json(rep_b)

    def pct(pair: list[int]) -> float:
        return 100.0 * pair[0] / pair[1] if pair[1] else 100.0

    bars = {
        "DET-1 precision == 100%": pct(metrics["det1"]["precision"]) == 100.0,
        "DET-1 recall >= 99%": pct(metrics["det1"]["recall"]) >= 99.0,
        "DET-2 BLOCK precision >= 99%": pct(metrics["det2_block"]["precision"]) >= 99.0,
        "DET-2 FLAG recall >= 90%": pct(metrics["det2_flag"]["recall"]) >= 90.0,
        "must-not-flag BLOCK == 0": metrics["must_not_flag"]["block_hits"] == 0,
        "must-not-flag FLAG rate <= 2%": (
            metrics["must_not_flag"]["flag_hits"] / max(1, metrics["must_not_flag"]["cases"]) <= 0.02),
        "DET-5 shared-id recall >= 95%": pct(metrics["det5_shared_id"]["recall"]) >= 95.0,
        "DET-3 recall >= 90%": pct(metrics["det3"]["recall"]) >= 90.0,
        "DET-4 recall >= 90%": pct(metrics["det4"]["recall"]) >= 90.0,
        "DET-4 NOT COVERED == 100% of no-history runs":
            metrics["det4_not_covered"][0] == metrics["det4_not_covered"][1],
        "clean controls: 0 BLOCK, 0 money at risk": all(
            c["block"] == 0 and c["money_at_risk_minor"] == 0
            for c in clean.values()),
        "determinism (byte-identical)": metrics["determinism"],
    }
    metrics["bars"] = bars

    out = Path(__file__).parent / "results.json"
    out.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    print(f"{'metric':44s} result")
    print(f"{'DET-1 recall':44s} {metrics['det1']['recall'][0]}/{metrics['det1']['recall'][1]}")
    print(f"{'DET-1 precision':44s} {metrics['det1']['precision'][0]}/{metrics['det1']['precision'][1]}")
    print(f"{'DET-2 BLOCK recall':44s} {metrics['det2_block']['recall'][0]}/{metrics['det2_block']['recall'][1]}")
    print(f"{'DET-2 BLOCK precision':44s} {metrics['det2_block']['precision'][0]}/{metrics['det2_block']['precision'][1]}")
    print(f"{'DET-2 FLAG recall':44s} {metrics['det2_flag']['recall'][0]}/{metrics['det2_flag']['recall'][1]}")
    print(f"{'DET-3 recall':44s} {metrics['det3']['recall'][0]}/{metrics['det3']['recall'][1]}")
    print(f"{'DET-4 recall':44s} {metrics['det4']['recall'][0]}/{metrics['det4']['recall'][1]}")
    print(f"{'DET-5 shared-id recall':44s} {metrics['det5_shared_id']['recall'][0]}/{metrics['det5_shared_id']['recall'][1]}")
    print(f"{'DET-5 FLAG recall':44s} {metrics['det5_flag']['recall'][0]}/{metrics['det5_flag']['recall'][1]}")
    print(f"{'DET-6 recall':44s} {metrics['det6']['recall'][0]}/{metrics['det6']['recall'][1]}")
    print(f"{'must-not-flag BLOCK hits':44s} {metrics['must_not_flag']['block_hits']} (cases {metrics['must_not_flag']['cases']})")
    print(f"{'must-not-flag FLAG hits':44s} {metrics['must_not_flag']['flag_hits']}")
    print(f"{'DET-4 NOT COVERED runs':44s} {metrics['det4_not_covered'][0]}/{metrics['det4_not_covered'][1]}")
    print(f"{'determinism':44s} {metrics['determinism']}")
    print()
    failed = [name for name, ok in bars.items() if not ok]
    for name, ok in bars.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
