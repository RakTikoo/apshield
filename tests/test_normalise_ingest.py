import unittest
from pathlib import Path
import tempfile

from apshield import normalise as n
from apshield.errors import IngestError
from apshield.ingest import load_scan
from tests.helpers import write


class AmountTests(unittest.TestCase):
    def test_indian_grouping(self):
        self.assertEqual(n.parse_amount_minor("1,23,456.00"), 12345600)

    def test_currency_symbol_and_spaces(self):
        self.assertEqual(n.parse_amount_minor("₹ 50,000"), 5000000)
        self.assertEqual(n.parse_amount_minor("$1,234.56"), 123456)

    def test_parentheses_and_cr_are_negative(self):
        self.assertEqual(n.parse_amount_minor("(2,500.00)"), -250000)
        self.assertEqual(n.parse_amount_minor("2500.00 Cr"), -250000)
        self.assertEqual(n.parse_amount_minor("2500.00 Dr"), 250000)

    def test_sub_minor_precision_refused_not_rounded(self):
        self.assertIsNone(n.parse_amount_minor("100.005"))

    def test_garbage_is_none(self):
        self.assertIsNone(n.parse_amount_minor("abc"))
        self.assertIsNone(n.parse_amount_minor(""))


class InvoiceNumberTests(unittest.TestCase):
    def test_separators_and_case(self):
        self.assertEqual(n.normalise_invoice_number("inv-1042/a"), "INV1042A")

    def test_leading_zeros(self):
        self.assertEqual(n.normalise_invoice_number("001042"), "1042")
        self.assertEqual(n.normalise_invoice_number("INV-0042"), "INV42")
        self.assertEqual(n.normalise_invoice_number("0000"), "0")

    def test_series_prefix_only_when_proven(self):
        mapping = n.strip_series_prefixes(["INV1042", "1042"])
        self.assertEqual(mapping["INV1042"], "1042")
        mapping = n.strip_series_prefixes(["INV1042", "INV1043"])
        self.assertEqual(mapping["INV1042"], "INV1042")

    def test_levenshtein(self):
        self.assertEqual(n.levenshtein("1042", "1042"), 0)
        self.assertEqual(n.levenshtein("1042", "1043"), 1)
        self.assertEqual(n.levenshtein("1042", "1143"), 2)
        self.assertEqual(n.levenshtein("1042", "O042"), 1)

    def test_prefix_extension(self):
        self.assertTrue(n.is_prefix_extension("1042", "10421"))
        self.assertFalse(n.is_prefix_extension("1042", "104212345"))
        self.assertFalse(n.is_prefix_extension("1042", "1042"))


class NameTests(unittest.TestCase):
    def test_legal_suffixes_removed(self):
        self.assertEqual(n.normalise_name("ABC Traders Private Limited"),
                         "abc traders")
        self.assertEqual(n.normalise_name("A.B.C. Traders LLP"), "a b c traders")

    def test_account_masking(self):
        self.assertEqual(n.account_mask("123456789012"), "********9012")
        self.assertNotIn("12345678", n.account_hash("123456789012"))


class IngestTests(unittest.TestCase):
    def test_missing_amount_column_fails_cleanly(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "invoices.csv",
                     "vendor,invoice_no,date\nABC,1,2026-01-01\n")
        with self.assertRaises(IngestError):
            load_scan(path, None, None, None, {}, {})

    def test_missing_file_fails_cleanly(self):
        with self.assertRaises(IngestError):
            load_scan(Path("/nonexistent/invoices.csv"), None, None, None, {}, {})

    def test_tally_style_debit_credit(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "invoices.csv",
                     "Date,Particulars,Vch Type,Vch No.,Debit,Credit\n"
                     "05/01/2026,ABC Traders,Purchase,1042,\"12,500.00\",\n"
                     "06/01/2026,ABC Traders,Purchase,1042,\"12,500.00\",\n")
        data = load_scan(path, None, None, None, {}, {})
        self.assertEqual(len(data.invoices), 2)
        self.assertEqual(data.invoices[0].amount_minor, 1250000)
        self.assertEqual(data.invoices[0].vendor_ref, "ABC Traders")

    def test_unparseable_amount_counted_not_dropped(self):
        folder = Path(tempfile.mkdtemp())
        path = write(folder, "invoices.csv",
                     "vendor,invoice_no,date,amount\n"
                     "ABC,1,2026-01-01,not-a-number\n"
                     "ABC,2,2026-01-02,100.00\n")
        data = load_scan(path, None, None, None, {}, {})
        self.assertEqual(data.parse_issues.get("amount_unparseable"), 1)
        self.assertEqual(len(data.invoices), 2)


if __name__ == "__main__":
    unittest.main()
