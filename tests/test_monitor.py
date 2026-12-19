"""Monitor-agent tests: cross-batch memory, no-op cycles, evidence
drafts, resolutions, overdue items. The core's 63 tests cover the
scanner; these cover the agent layer built on it."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from apshield import monitor
from apshield.cli import main
from tests.helpers import write

HEADER = "vendor,invoice_no,date,amount,status\n"
JAN = (
    "ABC Traders,1001,2026-01-05,900.00,open\n"
    "ABC Traders,1002,2026-01-06,450.00,open\n"
)
FEB_DUP = (
    "ABC Traders,1001,2026-01-05,900.00,open\n"
    "ABC Traders,1003,2026-01-07,120.00,open\n"
)


class MonitorCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="apshield-monitor-"))
        self.inbox = self.root / "inbox"
        self.inbox.mkdir()
        self.state = self.root / "state"

    def cycle(self, today, **kwargs):
        return monitor.run_cycle(self.inbox, self.state, today=today, **kwargs)

    def drop(self, name, rows, header=HEADER):
        return write(self.inbox, name, header + rows)


class CrossBatchTests(MonitorCase):
    def test_cross_batch_exact_duplicate_caught(self):
        self.drop("invoices_jan.csv", JAN)
        report1, _ = self.cycle(date(2026, 1, 31))
        self.assertEqual(report1["new_findings"], [])

        self.drop("invoices_feb.csv", FEB_DUP)
        report2, code = self.cycle(date(2026, 2, 28))
        self.assertEqual(code, 1)  # new BLOCK-tier finding
        self.assertEqual(len(report2["new_findings"]), 1)
        finding = report2["new_findings"][0]
        self.assertEqual(finding["det"], "DET-1")
        self.assertEqual(finding["tier"], "BLOCK")
        self.assertTrue(finding["cross_batch"])
        self.assertEqual(report2["cross_batch_findings"],
                         [finding["finding_id"]])
        self.assertEqual(finding["money_at_risk_minor"], 90000)
        files = {r["file"] for r in finding["rows"]}
        self.assertEqual(files, {"invoices_jan.csv", "invoices_feb.csv"})
        # The February file alone contains the number once: no
        # within-scan DET-1 in its scan report.
        feb_scan = report2["scans"][0]["report"]
        self.assertEqual([f for f in feb_scan["findings"]
                          if f["det"] == "DET-1"], [])

    def test_cross_batch_fuzzy_duplicate(self):
        self.drop("invoices_a.csv",
                  "ABC Traders,1042,2026-01-05,500.00,open\n")
        self.cycle(date(2026, 1, 5))
        self.drop("invoices_b.csv",
                  "ABC Traders,1043,2026-01-07,500.00,open\n")
        report, code = self.cycle(date(2026, 1, 7))
        fuzzy = [f for f in report["new_findings"] if f["det"] == "DET-2"]
        self.assertEqual(len(fuzzy), 1)
        self.assertEqual(fuzzy[0]["tier"], "BLOCK")
        self.assertTrue(fuzzy[0]["cross_batch"])
        self.assertEqual(code, 1)

    def test_same_file_rescan_does_not_refire(self):
        # A rolling export that gains a row: the old rows collapse
        # onto their ledger entries, nothing cross-batch fires.
        self.drop("invoices.csv", JAN)
        self.cycle(date(2026, 1, 31))
        self.drop("invoices.csv", JAN +
                  "ABC Traders,1004,2026-01-09,75.00,open\n")
        report, _ = self.cycle(date(2026, 2, 1))
        self.assertEqual(report["new_findings"], [])
        self.assertEqual(report["ledger"]["invoices_seen"], 3)


class NoOpTests(MonitorCase):
    def test_unchanged_inbox_is_noop(self):
        self.drop("invoices_jan.csv", JAN)
        self.cycle(date(2026, 1, 31))
        ledger_bytes = (self.state / "ledger.json").read_bytes()
        reports_before = sorted((self.state / "reports").glob("*"))
        report, code = self.cycle(date(2026, 2, 15))
        self.assertTrue(report["noop"])
        self.assertEqual(code, 0)
        self.assertEqual((self.state / "ledger.json").read_bytes(), ledger_bytes)
        self.assertEqual(sorted((self.state / "reports").glob("*")),
                         reports_before)


class EvidenceDraftTests(MonitorCase):
    def test_draft_written_with_content_rules(self):
        self.drop("invoices_jan.csv", JAN)
        self.cycle(date(2026, 1, 31))
        self.drop("invoices_feb.csv", FEB_DUP)
        report, _ = self.cycle(date(2026, 2, 28))
        finding = report["new_findings"][0]
        draft_path = self.state / "outbox" / f"{finding['finding_id']}.txt"
        self.assertTrue(draft_path.exists())
        text = draft_path.read_text(encoding="utf-8")
        self.assertIn("DRAFT, NOT SENT", text)
        self.assertIn("1001", text)
        self.assertIn("goods receipt", text)  # the clearing document
        self.assertIn("candidate amounts on rows matching a pattern", text)
        self.assertIn("does not state or imply that any person or vendor "
                      "acted wrongly", text)
        lowered = text.lower()
        self.assertNotIn("fraudster", lowered)
        self.assertNotIn("is committing fraud", lowered)
        self.assertNotIn("fraudulent vendor", lowered)
        # The cycle report itself follows the same wording rules.
        cycle_text = monitor.render_cycle_text(report).lower()
        self.assertNotIn("fraudster", cycle_text)
        self.assertNotIn("is committing fraud", cycle_text)


class ResolutionTests(MonitorCase):
    def _open_finding(self):
        self.drop("invoices_jan.csv", JAN)
        self.cycle(date(2026, 1, 31))
        self.drop("invoices_feb.csv", FEB_DUP)
        report, _ = self.cycle(date(2026, 2, 28))
        return report["new_findings"][0]

    def test_resolution_file_closes_item(self):
        finding = self._open_finding()
        write(self.state, "resolutions.csv",
              "finding_id,resolution,by,date\n"
              f"{finding['finding_id']},Confirmed clerical double entry; "
              "second entry voided in the ERP,Priya Nair,2026-03-02\n")
        report, code = self.cycle(date(2026, 3, 2))
        self.assertFalse(report["noop"])  # the resolutions change is a cycle
        self.assertEqual([c["finding_id"] for c in report["closed_findings"]],
                         [finding["finding_id"]])
        self.assertEqual(report["open_items"], [])
        self.assertEqual(report["ledger"]["closed_findings"], 1)
        self.assertEqual(code, 0)
        # And it stays closed on later cycles.
        self.drop("invoices_mar.csv",
                  "ABC Traders,1005,2026-03-05,60.00,open\n")
        report3, _ = self.cycle(date(2026, 3, 5))
        self.assertEqual(report3["open_items"], [])
        self.assertEqual(report3["reopened_findings"], [])

    def test_unknown_resolution_id_is_reported_not_silent(self):
        self.drop("invoices_jan.csv", JAN)
        self.cycle(date(2026, 1, 31))
        write(self.state, "resolutions.csv",
              "finding_id,resolution,by,date\n"
              "F-000000000000,Typo in the id,Pat,2026-02-01\n")
        report, _ = self.cycle(date(2026, 2, 1))
        self.assertEqual(len(report["unmatched_resolutions"]), 1)
        self.assertEqual(report["unmatched_resolutions"][0]["finding_id"],
                         "F-000000000000")


class OverdueTests(MonitorCase):
    def test_overdue_listing_and_boundary(self):
        self.drop("invoices_jan.csv", JAN)
        self.cycle(date(2026, 1, 1))
        self.drop("invoices_feb.csv", FEB_DUP)
        report, _ = self.cycle(date(2026, 1, 2))
        self.assertEqual(report["overdue_items"], [])

        # 14 days after first sighting: not yet overdue.
        self.drop("invoices_mar.csv",
                  "ABC Traders,1005,2026-01-10,60.00,open\n")
        report, _ = self.cycle(date(2026, 1, 16))
        items = {i["finding_id"]: i for i in report["open_items"]}
        self.assertEqual(len(items), 1)
        self.assertEqual(list(items.values())[0]["age_days"], 14)
        self.assertEqual(report["overdue_items"], [])

        # 15 days: overdue, listed separately.
        self.drop("invoices_apr.csv",
                  "ABC Traders,1006,2026-01-12,61.00,open\n")
        report, _ = self.cycle(date(2026, 1, 17))
        self.assertEqual(len(report["overdue_items"]), 1)
        self.assertEqual(report["overdue_items"][0]["age_days"], 15)
        text = monitor.render_cycle_text(report)
        self.assertIn("OVERDUE OPEN ITEMS", text)


class CliAndWatchTests(MonitorCase):
    def test_cli_monitor_cycle_and_noop(self):
        self.drop("invoices_jan.csv", JAN)
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["monitor", str(self.inbox), "--state", str(self.state)])
        self.assertEqual(code, 2)  # coverage gaps, no BLOCK
        self.assertIn("cycle 1", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["monitor", str(self.inbox), "--state", str(self.state)])
        self.assertEqual(code, 0)
        self.assertIn("no changes since cycle 1", out.getvalue())

    def test_cli_monitor_empty_inbox_exit_3(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["monitor", str(self.inbox), "--state", str(self.state)])
        self.assertEqual(code, 3)
        self.assertIn("error:", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_watch_runs_bounded_cycles(self):
        self.drop("invoices_jan.csv", JAN)
        out = io.StringIO()
        with redirect_stdout(out):
            code = monitor.watch(self.inbox, self.state, interval=0.01,
                                 max_cycles=2)
        self.assertEqual(code, 0)
        self.assertIn("cycle 1", out.getvalue())
        self.assertIn("no changes", out.getvalue())

    def test_no_network_code_in_package(self):
        import apshield
        package_dir = Path(apshield.__file__).parent
        offenders = []
        for path in package_dir.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for token in ("import socket", "import urllib", "import http",
                          "import requests", "urlopen"):
                if token in text:
                    offenders.append(f"{path.name}: {token}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
