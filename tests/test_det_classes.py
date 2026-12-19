import unittest

from tests.helpers import findings, run_scan

VENDORS = (
    "V1,ABC Traders,TAX1,123456789012,accounts@abctraders.com,9810012345,Delhi,,\n"
    "V2,XYZ Systems,TAX2,555666777888,billing@xyzsystems.com,9810055555,Delhi,,\n"
)


class Det1Tests(unittest.TestCase):
    def test_exact_duplicate_blocks(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1042,2026-01-06,12500.00,open,,,,\n",
            vendors=VENDORS)
        blocks = findings(by, "DET-1", "BLOCK")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].money_at_risk_minor, 1250000)

    def test_prefix_variant_is_exact_after_series_proof(self):
        _, by = run_scan(
            "ABC Traders,INV-1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1042,2026-01-06,12500.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(len(findings(by, "DET-1", "BLOCK")), 1)

    def test_same_number_different_vendors_no_finding(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "XYZ Systems,1042,2026-01-05,12500.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-1"), [])

    def test_credit_note_is_counter_evidence_not_cluster(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1042,2026-01-07,-12500.00,credit note,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-1"), [])

    def test_void_excluded(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1042,2026-01-06,12500.00,void,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-1"), [])

    def test_blank_invoice_numbers_degrade_coverage(self):
        rows = "".join(
            f"ABC Traders,,2026-01-{d:02d},100.00,open,,,,\n" for d in range(1, 8))
        _, by = run_scan(rows, vendors=VENDORS)
        self.assertEqual(by["DET-1"].coverage, "degraded")
        self.assertEqual(findings(by, "DET-1"), [])


class Det2Tests(unittest.TestCase):
    def test_one_edit_equal_amount_blocks(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1043,2026-01-06,12500.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(len(findings(by, "DET-2", "BLOCK")), 1)

    def test_two_edits_flag_only(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1143,2026-01-06,12500.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2", "BLOCK"), [])
        self.assertEqual(len(findings(by, "DET-2", "FLAG")), 1)

    def test_near_amount_flag_only(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1043,2026-01-06,12540.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2", "BLOCK"), [])
        self.assertEqual(len(findings(by, "DET-2", "FLAG")), 1)

    def test_amount_beyond_half_percent_no_finding(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1043,2026-01-06,12700.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2"), [])

    def test_monthly_rent_never_pairs(self):
        rows = "".join(
            f"ABC Traders,R-{m},2026-{m:02d}-01,30000.00,paid,,,,\n"
            for m in range(1, 7))
        _, by = run_scan(rows, vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2"), [])

    def test_weekly_cadence_suppressed(self):
        rows = (
            "ABC Traders,W-101,2026-01-05,5000.00,paid,,,,\n"
            "ABC Traders,W-102,2026-01-12,5000.00,paid,,,,\n"
            "ABC Traders,W-103,2026-01-19,5000.00,paid,,,,\n")
        _, by = run_scan(rows, vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2"), [])
        self.assertTrue(by["DET-2"].suppressed)

    def test_distinct_service_periods_never_pair(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,Jan 2026,,,\n"
            "ABC Traders,1043,2026-01-06,12500.00,open,,Feb 2026,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2"), [])
        self.assertEqual(by["DET-2"].suppressed.get("distinct_service_periods"), 1)

    def test_partial_payments_suppressed(self):
        _, by = run_scan(
            "ABC Traders,501,2026-01-05,6000.00,part payment,PO-9,,,\n"
            "ABC Traders,502,2026-01-06,6000.00,part payment,PO-9,,,\n"
            "ABC Traders,500,2026-01-04,12000.00,open,PO-9,,,\n",
            vendors=VENDORS)
        det2 = [f for f in findings(by, "DET-2")
                if {r["invoice_no"] for r in f.rows} == {"501", "502"}]
        self.assertEqual(det2, [])

    def test_dates_beyond_window_no_finding(self):
        _, by = run_scan(
            "ABC Traders,1042,2026-01-05,12500.00,open,,,,\n"
            "ABC Traders,1043,2026-01-20,12500.00,open,,,,\n",
            vendors=VENDORS)
        self.assertEqual(findings(by, "DET-2"), [])


class Det3Tests(unittest.TestCase):
    def test_no_threshold_not_covered(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n", vendors=VENDORS)
        self.assertEqual(by["DET-3"].coverage, "not_covered")

    def test_split_cluster_flags(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n"
            "ABC Traders,2,2026-01-05,9000.00,open,,,,\n"
            "ABC Traders,3,2026-01-06,9000.00,open,,,,\n",
            vendors=VENDORS, config={"thresholds": [10000]})
        flags = findings(by, "DET-3", "FLAG")
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].money_at_risk_minor, 2700000)

    def test_split_never_blocks(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n"
            "ABC Traders,2,2026-01-05,9000.00,open,,,,\n"
            "ABC Traders,3,2026-01-06,9000.00,open,,,,\n",
            vendors=VENDORS, config={"thresholds": [10000]})
        self.assertEqual(findings(by, "DET-3", "BLOCK"), [])

    def test_staged_billing_suppressed(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,GRN-1,,\n"
            "ABC Traders,2,2026-01-05,9000.00,open,,,GRN-2,,\n"
            "ABC Traders,3,2026-01-06,9000.00,open,,,GRN-3,,\n",
            vendors=VENDORS, config={"thresholds": [10000]})
        self.assertEqual(findings(by, "DET-3"), [])
        self.assertTrue(by["DET-3"].suppressed)

    def test_shared_po_pair_flags(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,7000.00,open,PO-5,,,\n"
            "ABC Traders,2,2026-01-06,7000.00,open,PO-5,,,\n",
            vendors=VENDORS, config={"thresholds": [10000]})
        self.assertEqual(len(findings(by, "DET-3", "FLAG")), 1)


class Det4Tests(unittest.TestCase):
    def test_no_history_not_covered(self):
        report, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n", vendors=VENDORS)
        self.assertEqual(by["DET-4"].coverage, "not_covered")
        self.assertIn("DET-4", report["claim_scope"]["not_covered"])

    def test_unverified_change_then_payment_blocks(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n",
            vendors=VENDORS,
            payments="ABC Traders,2026-02-10,9000.00,999888777666\n",
            changes="ABC Traders,bank_account,123456789012,999888777666,2026-02-01,no\n")
        blocks = findings(by, "DET-4", "BLOCK")
        self.assertEqual(len(blocks), 1)
        self.assertIn("999888777666"[-4:], blocks[0].rows[0]["new_masked"])
        self.assertNotIn("999888777", str(blocks[0].rows))

    def test_verified_change_no_finding(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n",
            vendors=VENDORS,
            payments="ABC Traders,2026-02-10,9000.00,999888777666\n",
            changes="ABC Traders,bank_account,123456789012,999888777666,2026-02-01,yes\n")
        self.assertEqual(findings(by, "DET-4"), [])

    def test_payment_outside_window_no_finding(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n",
            vendors=VENDORS,
            payments="ABC Traders,2026-05-10,9000.00,999888777666\n",
            changes="ABC Traders,bank_account,123456789012,999888777666,2026-02-01,no\n")
        self.assertEqual(findings(by, "DET-4"), [])

    def test_first_vendor_details_are_not_a_change(self):
        _, by = run_scan(
            "ABC Traders,1,2026-01-05,9000.00,open,,,,\n",
            vendors=VENDORS,
            payments="ABC Traders,2026-02-10,9000.00,123456789012\n")
        self.assertEqual(by["DET-4"].coverage, "not_covered")


class Det5Tests(unittest.TestCase):
    def test_shared_tax_id_block_tier(self):
        vendors = (
            "V1,ABC Traders,TAX1,123456789012,a@abc.com,9810012345,Delhi,,\n"
            "V2,A.B.C. Traders,TAX1,999999999999,b@abc.com,9810012345,Delhi,,\n")
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        self.assertEqual(len(findings(by, "DET-5", "BLOCK")), 1)

    def test_shared_bank_block_tier(self):
        vendors = (
            "V1,ABC Traders,TAX1,123456789012,a@abc.com,9810012345,Delhi,,\n"
            "V2,ABC Trading Co,TAX9,123456789012,b@abc.com,9810012345,Delhi,,\n")
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        self.assertEqual(len(findings(by, "DET-5", "BLOCK")), 1)

    def test_name_only_flag(self):
        vendors = (
            "V1,ABC Traders,,,,,,,\n"
            "V2,ABC Traders,,,,,,,\n")
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        self.assertEqual(findings(by, "DET-5", "BLOCK"), [])
        self.assertEqual(len(findings(by, "DET-5", "FLAG")), 1)

    def test_no_vendor_master_not_covered(self):
        _, by = run_scan("ABC Traders,1,2026-01-05,900.00,open,,,,\n")
        self.assertEqual(by["DET-5"].coverage, "not_covered")

    def test_distinct_group_entities_flag_with_counter_evidence(self):
        vendors = (
            "V1,Zenith Alpha Components Trading Enterprises North,TAXA,111122223333,a@zenith.com,9810012345,Delhi,,\n"
            "V2,Zenith Alpha Components Trading Enterprises North West,TAXB,444455556666,b@zenith.com,9810012345,Delhi,,\n")
        _, by = run_scan("Zenith Alpha Components Trading Enterprises North,1,2026-01-05,900.00,open,,,,\n",
                         vendors=vendors)
        flags = findings(by, "DET-5", "FLAG")
        self.assertTrue(any("distinct entities" in c
                            for f in flags for c in f.counter_evidence))


if __name__ == "__main__":
    unittest.main()
