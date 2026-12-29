"""Unit tests for all 8 financial and customer reports."""

from __future__ import annotations

import os
import tempfile
import unittest

from app.db import init_db
from app.reports import (
    business_wise_collection,
    collection_by_date,
    completed_loans_report,
    customer_count_report,
    customer_date_matrix_report,
    customer_detailed_report,
    customer_wise_collection,
    find_customers_for_detail,
    outstanding_balance_report,
    place_wise_collection,
)
from app.services import add_customer, add_loan, archive_customer, reverse_collection, save_collection_batch


class TestReports(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("FINANCE_HOME")
        os.environ["FINANCE_HOME"] = self._tmp.name
        init_db()

        self.c1 = add_customer(account_no="AC1001", name="Ramesh", business="Tea Shop", place="West")
        self.c2 = add_customer(account_no="AC1002", name="Suresh", business="Tea Shop", place="East")
        self.l1 = add_loan(customer_id=self.c1["id"], loan_number="LN-101", given_paise=100000, payable_paise=120000, start_date="2026-12-01")
        self.l2 = add_loan(customer_id=self.c1["id"], loan_number="LN-102", given_paise=50000, payable_paise=50000, start_date="2026-12-01")
        self.l3 = add_loan(customer_id=self.c2["id"], loan_number="LN-201", given_paise=200000, payable_paise=220000, start_date="2026-12-01")

        r1 = save_collection_batch(
            [
                {"row_no": 1, "loan_id": self.l1["loan_id"], "amount_paise": 30000, "entry_token": "r1"},
                {"row_no": 2, "loan_id": self.l2["loan_id"], "amount_paise": 50000, "entry_token": "r2"},  # completes l2
                {"row_no": 3, "loan_id": self.l3["loan_id"], "amount_paise": 40000, "entry_token": "r3"},
            ],
            "2026-12-10",
            today_override="2026-12-28",
        )
        # Reverse l1's 30000 payment
        reverse_collection(r1["inserted_ids"][0], "Mistake")
        save_collection_batch(
            [{"row_no": 1, "loan_id": self.l1["loan_id"], "amount_paise": 20000, "entry_token": "r4"}],
            "2026-12-12",
            today_override="2026-12-28",
        )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("FINANCE_HOME", None)
        else:
            os.environ["FINANCE_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_all_collection_and_loan_reports(self):
        by_date = collection_by_date("2026-12-01", "2026-12-31")
        self.assertEqual(by_date["totals"]["net_paise"], 110000)  # 50k + 40k + 20k

        by_cust = customer_wise_collection("2026-12-01", "2026-12-31")
        self.assertEqual(by_cust["totals"]["net_paise"], 110000)

        by_biz = business_wise_collection("2026-12-01", "2026-12-31")
        self.assertEqual(len(by_biz["rows"]), 1)
        self.assertEqual(by_biz["totals"]["net_paise"], 110000)

        by_place = place_wise_collection("2026-12-01", "2026-12-31")
        self.assertEqual(len(by_place["rows"]), 2)
        self.assertEqual(by_place["totals"]["net_paise"], 110000)

        outstanding = outstanding_balance_report("2026-12-28")
        self.assertEqual(outstanding["totals"]["loan_count"], 2)  # l1 & l3
        self.assertEqual(outstanding["totals"]["balance_paise"], 100000 + 180000)

        completed = completed_loans_report("2026-12-01", "2026-12-31")
        self.assertEqual(completed["totals"]["loan_count"], 1)  # l2
        self.assertEqual(completed["rows"][0]["loan_number"], "LN-102")

    def test_customer_detailed_search_and_history(self):
        self.assertEqual(find_customers_for_detail("AC1001")[0]["name"], "Ramesh")
        self.assertEqual(find_customers_for_detail("LN-201")[0]["name"], "Suresh")

        detail = customer_detailed_report(self.c1["id"], "2026-12-28")
        self.assertEqual(detail["summary"]["loan_count"], 2)
        self.assertEqual(detail["summary"]["reversal_count"], 1)
        self.assertEqual(detail["summary"]["entry_count"], 4)  # 3 payments + 1 reversal
        self.assertEqual(detail["summary"]["total_collected_paise"], 70000)
        self.assertEqual(detail["summary"]["outstanding_balance_paise"], 100000)

    def test_customer_count_no_double_count(self):
        cnt = customer_count_report(preset="This Month")
        self.assertEqual(cnt["total_customers"], 2)  # Ramesh has 2 loans, still counted once!
        self.assertEqual(cnt["new_customers_added"], 2)
        self.assertEqual(cnt["active_customers"], 2)
        self.assertEqual(cnt["archived_customers"], 0)

    def test_customer_date_matrix_report(self):
        # Add an archived customer with NO entries in range to ensure inactive customers appear with blank cells
        c3 = add_customer(account_no="AC1003", name="Inactive Cust", business="Other", place="North")
        archive_customer(c3["id"])

        matrix = customer_date_matrix_report("2026-12-09", "2026-12-13")
        self.assertEqual(matrix["dates"], ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"])
        self.assertEqual(matrix["total_customers"], 3)
        self.assertEqual(matrix["active_customers"], 2)
        self.assertEqual(matrix["archived_customers"], 1)
        self.assertEqual(matrix["grand_total_paise"], 110000)

        by_acc = {r["account_no"]: r for r in matrix["rows"]}
        # Missing date is strictly None (blank)
        self.assertIsNone(by_acc["AC1001"]["amounts_by_date"]["2026-12-09"])
        # 2026-12-10 has l1 (30k - 30k reversed) + l2 (50k) = 50k net
        self.assertEqual(by_acc["AC1001"]["amounts_by_date"]["2026-12-10"], 50000)
        self.assertEqual(by_acc["AC1001"]["amounts_by_date"]["2026-12-12"], 20000)
        self.assertEqual(by_acc["AC1001"]["row_total_paise"], 70000)
        # Archived customer still included with blank dates and 0 total
        self.assertEqual(by_acc["AC1003"]["status"], "Archived")
        self.assertTrue(all(v is None for v in by_acc["AC1003"]["amounts_by_date"].values()))
        self.assertEqual(by_acc["AC1003"]["row_total_paise"], 0)
        # Date column totals
        self.assertIsNone(matrix["date_totals"]["2026-12-09"])
        self.assertEqual(matrix["date_totals"]["2026-12-10"], 90000)
        self.assertEqual(matrix["date_totals"]["2026-12-12"], 20000)


if __name__ == "__main__":
    unittest.main()
