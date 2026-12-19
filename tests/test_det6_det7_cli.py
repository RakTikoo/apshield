import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from apshield.cli import main
from apshield.report import render_json, render_text
from tests.helpers import findings, run_scan, write

VENDORS = (
    "V1,ABC Traders,TAX1,123456789012,accounts@abctraders.com,9810012345,Delhi,ABC Traders,\n"
    "V2,XYZ Systems,TAX2,555666777888,billing@xyzsystems.com,9810055555,Delhi,XYZ Systems,\n"
)


class Det6Tests(unittest.TestCase):
    def test_round_amounts_flag_only(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,50000.00,open,,,,\n"
            "ABC Traders,2,2026-01-12,75000.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(len(findings(by, "DET-6", "FLAG")), 1)
        self.assertEqual(findings(by, "DET-6", "BLOCK"), [])

    def test_retainer_vendor_excluded_from_round(self):
        rows = "".join(
            f"ABC Traders,R-{m},2026-{m:02d}-01,50000.00,paid,,,,\n"
            for m in range(1, 7))
        _, by = run_scan(rows, vendors=VENDORS)
        round_flags = [f for f in findings(by, "DET-6")
                       if f.keys.get("sub_check") == "round_amounts"]
        self.assertEqual(round_flags, [])

    def test_benford_not_covered_below_population(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,123.00,open,,,,\n", vendors=VENDORS)
        self.assertIn("Benford", by["DET-6"].coverage_note)
        self.assertIn("NOT COVERED", by["DET-6"].coverage_note)

    def test_benford_flags_skewed_population(self):
        rows = "".join(
            f"ABC Traders,B-{i},2026-01-{(i % 27) + 1:02d},{100 + i}.00,open,,,,\n"
            for i in range(240))
        _, by = run_scan(rows, vendors=VENDORS)
        benford = [f for f in findings(by, "DET-6")
                   if f.keys.get("sub_check") == "benford"]
        self.assertTrue(benford)

    def test_weekend_posting_flags(self):
        # 2026-01-03 is a Saturday; six Saturday invoices.
        rows = "".join(
            f"ABC Traders,W-{i},2026-01-{d:02d},{1000 + i * 137}.00,open,,,,\n"
            for i, d in enumerate([3, 10, 17, 24, 31, 7]))
        rows += "ABC Traders,W-9,2026-02-07,4321.00,open,,,,\n"
        _, by = run_scan(rows, vendors=VENDORS)
        weekend = [f for f in findings(by, "DET-6")
                   if f.keys.get("sub_check") == "weekend_posting"]
        self.assertTrue(weekend)


class Det7Tests(unittest.TestCase):
    def test_no_contact_fields_not_covered(self):
        vendors = "V1,ABC Traders,TAX1,123456789012,,,,,\n"
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        self.assertEqual(by["DET-7"].coverage, "not_covered")

    def test_lookalike_domain_flags(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n",
            vendors=VENDORS,
            changes="ABC Traders,contact_email,accounts@abctraders.com,accounts@abctraders.co,2026-02-01,no\n")
        flags = findings(by, "DET-7", "FLAG")
        self.assertTrue(any(f.keys.get("signal") == "lookalike_domain" for f in flags))
        self.assertEqual(findings(by, "DET-7", "BLOCK"), [])

    def test_verified_domain_change_abstains(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n",
            vendors=VENDORS,
            changes="ABC Traders,contact_email,accounts@abctraders.com,accounts@abctraders.co,2026-02-01,yes\n")
        self.assertEqual([f for f in findings(by, "DET-7")
                          if f.keys.get("signal") == "lookalike_domain"], [])

    def test_free_mail_domains_never_lookalikes(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n",
            vendors=VENDORS,
            changes="ABC Traders,contact_email,vendor@gmail.com,vendor@outlook.com,2026-02-01,no\n")
        self.assertEqual([f for f in findings(by, "DET-7")
                          if f.keys.get("signal") == "lookalike_domain"], [])

    def test_remit_name_mismatch_flags(self):
        vendors = ("V1,ABC Traders,TAX1,123456789012,accounts@abctraders.com,"
                   "9810012345,Delhi,Completely Different Holdings,\n")
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        self.assertTrue(any(f.keys.get("signal") == "remit_name_mismatch"
                            for f in findings(by, "DET-7", "FLAG")))

    def test_wording_never_accuses(self):
        report, by = run_scan(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n",
            vendors=VENDORS,
            changes="ABC Traders,contact_email,accounts@abctraders.com,accounts@abctraders.co,2026-02-01,no\n")
        text = render_text(report).lower()
        self.assertNotIn("fraudster", text)
        self.assertNotIn("is committing fraud", text)


class CliTests(unittest.TestCase):
    def _folder(self, invoices: str, header: str | None = None) -> Path:
        folder = Path(tempfile.mkdtemp(prefix="apshield-cli-"))
        from tests.helpers import INVOICE_HEADER
        write(folder, "invoices.csv", (header or INVOICE_HEADER) + invoices)
        return folder

    def test_clean_scan_exit_2_when_coverage_gaps(self):
        folder = self._folder("ABC Traders,1,2026-01-05,900.00,open,,,,\n")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scan", str(folder / "invoices.csv")])
        self.assertEqual(code, 2)  # DET-4/5/7 not covered without extra files
        self.assertIn("NOT_COVERED", out.getvalue())
        self.assertIn("not a statement that no fraud exists", out.getvalue())

    def test_block_exit_1(self):
        folder = self._folder(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n"
            "ABC Traders,1,2026-01-06,900.00,open,,,,\n")
        with redirect_stdout(io.StringIO()):
            code = main(["scan", str(folder / "invoices.csv")])
        self.assertEqual(code, 1)

    def test_missing_file_exit_3_plain_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["scan", "/nonexistent/invoices.csv"])
        self.assertEqual(code, 3)
        self.assertIn("error:", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_malformed_short_input_exit_3(self):
        folder = Path(tempfile.mkdtemp())
        write(folder, "invoices.csv", "vendor,invoice_no\nABC\n")
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["scan", str(folder / "invoices.csv")])
        self.assertEqual(code, 3)
        self.assertNotIn("Traceback", err.getvalue())

    def test_out_writes_both_reports_and_deterministic(self):
        folder = self._folder(
            "ABC Traders,1,2026-01-05,900.00,open,,,,\n"
            "ABC Traders,1,2026-01-06,900.00,open,,,,\n")
        out1, out2 = folder / "o1", folder / "o2"
        with redirect_stdout(io.StringIO()):
            main(["scan", str(folder / "invoices.csv"), "--out", str(out1)])
            main(["scan", str(folder / "invoices.csv"), "--out", str(out2)])
        self.assertEqual((out1 / "report.json").read_bytes(),
                         (out2 / "report.json").read_bytes())
        self.assertEqual((out1 / "report.txt").read_bytes(),
                         (out2 / "report.txt").read_bytes())
        data = json.loads((out1 / "report.json").read_text())
        self.assertEqual(data["summary"]["block_findings"], 1)

    def test_json_report_carries_claim_line(self):
        report, _ = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                             vendors=VENDORS)
        payload = json.loads(render_json(report))
        self.assertIn("no patterns were found", payload["claim_scope"]["line"])
        self.assertIn("money_at_risk_note", payload["summary"])


if __name__ == "__main__":
    unittest.main()
