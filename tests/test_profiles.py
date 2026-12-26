"""Export-profile tests (issue #1): one sample CSV per shipped
profile in that system's real column layout, made-up data only.

Each profile gets: the sample loads with the right field values,
the sample scans (a planted exact duplicate is found), and the
same file with the amount column removed fails with a plain
IngestError - never a guessed mapping.
"""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
import tempfile

from apshield import detect
from apshield.cli import (QUICKBOOKS_DATE_FORMATS, XERO_DATE_FORMATS,
                          ZOHO_DATE_FORMATS, main)
from apshield.errors import IngestError
from apshield.ingest import PROFILES, load_scan
from apshield.resolve import resolve_vendors
from tests.helpers import findings, write

FIXTURES = Path(__file__).parent / "fixtures"
QBO_SAMPLE = FIXTURES / "quickbooks_bills.csv"
ZOHO_SAMPLE = FIXTURES / "zoho_bills.csv"
XERO_SAMPLE = FIXTURES / "xero_bills.csv"


def _scan(path: Path, formats: list[str]):
    data = load_scan(path, None, None, None,
                     {"date_formats": formats}, {})
    resolution = resolve_vendors(data)
    results = detect.run_all(data, resolution)
    return data, {r.det: r for r in results}


class ProfileRegistryTests(unittest.TestCase):
    def test_all_profiles_registered(self):
        self.assertEqual(PROFILES,
                         ("generic", "tally", "quickbooks", "zoho", "xero"))


class QuickBooksProfileTests(unittest.TestCase):
    def test_sample_loads_with_profile_values(self):
        data, _ = _scan(QBO_SAMPLE, QUICKBOOKS_DATE_FORMATS)
        self.assertEqual(len(data.invoices), 4)
        first = data.invoices[0]
        self.assertEqual(first.vendor_ref, "Office Supplies Inc")
        self.assertEqual(first.invoice_no, "INV2041")
        # QuickBooks writes month-first: 01/05/2026 is 5 January.
        self.assertEqual(first.inv_date, date(2026, 1, 5))
        # The amount lives in "Line Amount", not a plain Amount column.
        self.assertEqual(first.amount_minor, 125000)

    def test_sample_scans_and_finds_the_duplicate(self):
        _, by = _scan(QBO_SAMPLE, QUICKBOOKS_DATE_FORMATS)
        blocks = findings(by, "DET-1", "BLOCK")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].money_at_risk_minor, 125000)

    def test_missing_amount_column_fails_plainly(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "qbo_no_amount.csv",
                     "Bill No,Vendor,Bill Date,Due Date,Terms,Location,"
                     "Memo,Account,Line Description\n"
                     "INV-2041,Office Supplies Inc,01/05/2026,02/04/2026,"
                     "Net 30,,Monthly stationery order,Office Supplies,"
                     "Printer paper and toner\n")
        with self.assertRaises(IngestError):
            load_scan(path, None, None, None,
                      {"date_formats": QUICKBOOKS_DATE_FORMATS}, {})

    def test_cli_profile_flag_runs_the_scan(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scan", str(QBO_SAMPLE),
                         "--profile", "quickbooks"])
        self.assertEqual(code, 1)  # the planted duplicate is a BLOCK


class ZohoProfileTests(unittest.TestCase):
    def test_sample_loads_with_profile_values(self):
        data, _ = _scan(ZOHO_SAMPLE, ZOHO_DATE_FORMATS)
        self.assertEqual(len(data.invoices), 3)
        first = data.invoices[0]
        self.assertEqual(first.vendor_ref, "ABC Traders")
        self.assertEqual(first.invoice_no, "ZB1042")
        # Zoho writes day-first here: 05/01/2026 is 5 January.
        self.assertEqual(first.inv_date, date(2026, 1, 5))
        self.assertEqual(first.amount_minor, 1250000)
        self.assertEqual(first.currency, "INR")
        self.assertEqual(first.po_ref, "PO-778")
        self.assertEqual(first.status, "open")

    def test_total_bcy_wins_over_balance_bcy(self):
        data, _ = _scan(ZOHO_SAMPLE, ZOHO_DATE_FORMATS)
        third = data.invoices[2]
        # Total (BCY) 8,000.00 is the bill amount; Balance (BCY)
        # 3,000.00 is only what is still owed and must not be used.
        self.assertEqual(third.amount_minor, 800000)
        self.assertEqual(third.status, "paid")
        self.assertTrue(third.part_payment)

    def test_sample_scans_and_finds_the_duplicate(self):
        _, by = _scan(ZOHO_SAMPLE, ZOHO_DATE_FORMATS)
        blocks = findings(by, "DET-1", "BLOCK")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].money_at_risk_minor, 1250000)

    def test_missing_total_fails_plainly_balance_not_guessed(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "zoho_no_total.csv",
                     "Bill Date,Bill Number,Vendor Name,Bill Status,"
                     "Currency Code,Purchase Order,Due Date,Balance (BCY)\n"
                     "05/01/2026,ZB-1042,ABC Traders,open,INR,PO-778,"
                     "04/02/2026,\"12,500.00\"\n")
        with self.assertRaises(IngestError):
            load_scan(path, None, None, None,
                      {"date_formats": ZOHO_DATE_FORMATS}, {})

    def test_cli_profile_flag_runs_the_scan(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scan", str(ZOHO_SAMPLE), "--profile", "zoho"])
        self.assertEqual(code, 1)  # the planted duplicate is a BLOCK

    def test_cli_bad_file_is_plain_error_not_traceback(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "zoho_no_total.csv",
                     "Bill Date,Bill Number,Vendor Name,Bill Status,"
                     "Currency Code,Purchase Order,Due Date,Balance (BCY)\n"
                     "05/01/2026,ZB-1042,ABC Traders,open,INR,PO-778,"
                     "04/02/2026,\"12,500.00\"\n")
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["scan", str(path), "--profile", "zoho"])
        self.assertEqual(code, 3)
        self.assertIn("no amount column found", err.getvalue())


class XeroProfileTests(unittest.TestCase):
    def test_sample_loads_with_profile_values(self):
        data, _ = _scan(XERO_SAMPLE, XERO_DATE_FORMATS)
        self.assertEqual(len(data.invoices), 4)
        first = data.invoices[0]
        # Xero names the supplier column "Contact".
        self.assertEqual(first.vendor_ref, "Office Supplies Inc")
        self.assertEqual(first.invoice_no, "INV2041")
        # Xero writes day-first here: 05/01/2026 is 5 January.
        self.assertEqual(first.inv_date, date(2026, 1, 5))
        self.assertEqual(first.amount_minor, 125000)
        self.assertEqual(first.currency, "USD")

    def test_total_wins_over_amount_due(self):
        data, _ = _scan(XERO_SAMPLE, XERO_DATE_FORMATS)
        third = data.invoices[3]
        # Total 240.50 is the bill amount; Amount Due 0.00 is only
        # what is still owed and must not be used.
        self.assertEqual(third.amount_minor, 24050)
        self.assertEqual(third.status, "paid")

    def test_sample_scans_and_finds_the_duplicate(self):
        _, by = _scan(XERO_SAMPLE, XERO_DATE_FORMATS)
        blocks = findings(by, "DET-1", "BLOCK")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].money_at_risk_minor, 125000)

    def test_missing_invoice_number_fails_plainly(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "xero_no_number.csv",
                     "Contact,Invoice Date,Due Date,Status,"
                     "Currency,Total,Amount Due\n"
                     "Office Supplies Inc,05/01/2026,04/02/2026,"
                     "AUTHORISED,USD,1250.00,1250.00\n")
        with self.assertRaises(IngestError) as ctx:
            load_scan(path, None, None, None,
                      {"date_formats": XERO_DATE_FORMATS}, {})
        self.assertIn("invoice_no", str(ctx.exception))

    def test_missing_total_fails_plainly_amount_due_not_guessed(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "xero_no_total.csv",
                     "Contact,Invoice Number,Reference,Invoice Date,"
                     "Due Date,Status,Currency,Amount Due\n"
                     "Office Supplies Inc,INV-2041,PO-2041,05/01/2026,"
                     "04/02/2026,AUTHORISED,USD,1250.00\n")
        with self.assertRaises(IngestError) as ctx:
            load_scan(path, None, None, None,
                      {"date_formats": XERO_DATE_FORMATS}, {})
        self.assertIn("no amount column found", str(ctx.exception))

    def test_cli_profile_flag_runs_the_scan(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scan", str(XERO_SAMPLE), "--profile", "xero"])
        self.assertEqual(code, 1)  # the planted duplicate is a BLOCK


if __name__ == "__main__":
    unittest.main()
