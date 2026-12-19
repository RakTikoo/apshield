"""Reports: text + JSON, deterministic byte for byte.

Every report carries its coverage statement - what was checked,
what was NOT COVERED and why - and the standing claim line: a clean
result means no patterns were found in what was scanned, never
that no fraud exists. Money-at-risk figures are candidate amounts
on rows matching a pattern, pending human judgement, never proven
losses.
"""

from __future__ import annotations

import json

from . import CLAIM_LINE, __version__
from .detect.common import fmt_major
from .model import ClassResult, Finding, ScanData
from .resolve import Resolution


def build_report(data: ScanData, resolution: Resolution,
                 results: list[ClassResult]) -> dict:
    findings: list[Finding] = []
    for res in results:
        findings.extend(res.findings)
    findings.sort(key=lambda f: f.sort_key())

    coverage = {}
    for res in results:
        coverage[res.det] = {
            "status": res.coverage,
            "note": res.coverage_note,
            "findings": len(res.findings),
            "suppressed": dict(sorted(res.suppressed.items())),
        }
    not_covered = [det for det, c in coverage.items()
                   if c["status"] == "not_covered"]
    degraded = [det for det, c in coverage.items() if c["status"] == "degraded"]

    block = [f for f in findings if f.tier == "BLOCK"]
    flag = [f for f in findings if f.tier == "FLAG"]
    money = sum(f.money_at_risk_minor for f in findings)

    config_used = {
        "det2_window_days": int(data.config.get("det2_window_days", 7)),
        "det4_window_days": int(data.config.get("det4_window_days", 30)),
        "thresholds_major": data.config.get("thresholds") or [],
        "round_amount_min_major": data.config.get("round_amount_min", 10000),
        "new_vendor_big_payment_major": data.config.get("new_vendor_big_payment", 100000),
        "new_vendor_days": int(data.config.get("new_vendor_days", 7)),
    }

    return {
        "tool": "apshield",
        "version": __version__,
        "files": dict(sorted(data.files.items())),
        "currency": data.currency,
        "config_used": config_used,
        "rows_scanned": {
            "invoices": len(data.invoices),
            "vendors": len(data.vendors),
            "payments": len(data.payments),
            "changes": len(data.changes),
        },
        "parse_issues": dict(sorted(data.parse_issues.items())),
        "claim_scope": {
            "asserts": ("Patterns mechanically present in the exported rows, "
                        "for the classes marked covered, each with the rows, "
                        "normalised keys and scores that fired."),
            "does_not_assert": ("That any payment is fraudulent, that any "
                                "vendor or person acted with intent, or that "
                                "a class marked NOT COVERED is clean."),
            "not_covered": not_covered,
            "degraded": degraded,
            "line": CLAIM_LINE,
        },
        "coverage": coverage,
        "summary": {
            "block_findings": len(block),
            "flag_findings": len(flag),
            "money_at_risk_minor": money,
            "money_at_risk_note": ("candidate amounts on rows matching a "
                                   "pattern, pending human judgement - not "
                                   "proven losses"),
        },
        "findings": [
            {
                "det": f.det, "tier": f.tier, "title": f.title,
                "money_at_risk_minor": f.money_at_risk_minor,
                "rows": f.rows, "keys": f.keys,
                "counter_evidence": f.counter_evidence,
            }
            for f in findings
        ],
        "vendor_resolution_table": resolution.table,
    }


def render_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def render_text(report: dict) -> str:
    cur = report["currency"]
    lines: list[str] = []
    files = ", ".join(f"{k}={v}" for k, v in report["files"].items())
    lines.append(f"AP Shield report ({files})")
    lines.append(f"Rows scanned: invoices={report['rows_scanned']['invoices']}, "
                 f"vendors={report['rows_scanned']['vendors']}, "
                 f"payments={report['rows_scanned']['payments']}, "
                 f"changes={report['rows_scanned']['changes']}")
    if report["parse_issues"]:
        issues = ", ".join(f"{k}={v}" for k, v in report["parse_issues"].items())
        lines.append(f"Parse issues (rows excluded from matching, never silently "
                     f"dropped): {issues}")
    summary = report["summary"]
    if summary["block_findings"]:
        verdict = f"{summary['block_findings']} BLOCK-tier finding(s)"
    elif summary["flag_findings"]:
        verdict = f"no BLOCK-tier findings; {summary['flag_findings']} FLAG-tier finding(s)"
    else:
        verdict = "no findings"
    lines.append(f"Result: {verdict}. Money at risk: "
                 f"{fmt_major(summary['money_at_risk_minor'], cur)} "
                 f"({summary['money_at_risk_note']}).")
    lines.append("")
    lines.append("CLAIM SCOPE (read before relying on this):")
    scope = report["claim_scope"]
    lines.append(f"  Asserts: {scope['asserts']}")
    lines.append(f"  Does NOT assert: {scope['does_not_assert']}")
    lines.append(f"  {scope['line']}")
    lines.append("")
    lines.append("COVERAGE:")
    for det in sorted(report["coverage"]):
        cov = report["coverage"][det]
        lines.append(f"  {det}: {cov['status'].upper()} - {cov['note']}")
        if cov["suppressed"]:
            sup = ", ".join(f"{k}={v}" for k, v in cov["suppressed"].items())
            lines.append(f"      suppressed (legitimate patterns, by design): {sup}")
    lines.append("")
    if report["findings"]:
        lines.append("FINDINGS:")
        for f in report["findings"]:
            lines.append(f"[{f['tier']}] {f['det']} - {f['title']}")
            if f["money_at_risk_minor"]:
                lines.append(f"    money at risk: "
                             f"{fmt_major(f['money_at_risk_minor'], cur)}")
            for row in f["rows"]:
                bits = ", ".join(f"{k}={v}" for k, v in row.items())
                lines.append(f"    row: {bits}")
            for key, value in f["keys"].items():
                lines.append(f"    {key}: {value}")
            for counter in f["counter_evidence"]:
                lines.append(f"    counter-evidence: {counter}")
    else:
        lines.append("FINDINGS: none in the covered classes.")
    lines.append("")
    lines.append("AP Shield never pays, approves, or releases a payment. "
                 "Every BLOCK above is a hold recommendation for a named "
                 "human to decide in their own system.")
    return "\n".join(lines) + "\n"


def exit_code(report: dict) -> int:
    if report["summary"]["block_findings"]:
        return 1
    if report["claim_scope"]["not_covered"]:
        return 2
    return 0
