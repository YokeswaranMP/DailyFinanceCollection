"""Unit tests for customers, route order, loans, batch collections, reversals, and column prefs."""

from __future__ import annotations

import os
import tempfile
import unittest

from app.db import init_db
from app.money import today_iso
from app.services import (
    add_customer,
    add_loan,
    archive_customer,
    change_manager_pin,
    delete_customer,
    format_customer_label,
    get_dashboard_summary,
    get_day_end_sheet_rows,
    get_loan_summary,
    get_sheet_columns,
    list_customers,
    move_customer_down,
    move_customer_up,
    reset_sheet_columns,
    reverse_collection,
    save_collection_batch,
    save_sheet_columns,
    set_position,
    update_loan,
    verify_manager_pin,
)
from app.validators import BatchValidationError, OverpaymentError, ValidationError


class TestServices(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("FINANCE_HOME")
        os.environ["FINANCE_HOME"] = self._tmp.name
        init_db()

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("FINANCE_HOME", None)
        else:
            os.environ["FINANCE_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_route_order_insertion_and_movement(self):
        c1 = add_customer(account_no="AC1", name="Alpha", business="Tea", place="Town")
        c2 = add_customer(account_no="AC2", name="Beta", business="Rice", place="Town")
        c3 = add_customer(account_no="AC3", name="Gamma", business="Oil", place="Town", insert_after=0)
        c4 = add_customer(account_no="AC4", name="Delta", business="Milk", place="Town", insert_after=c1["id"])

        ordered = [c["account_no"] for c in list_customers()]
        self.assertEqual(ordered, ["AC3", "AC1", "AC4", "AC2"])
        self.assertEqual([c["route_order"] for c in list_customers()], [1, 2, 3, 4])

        move_customer_up(c2["id"])
        self.assertEqual([c["account_no"] for c in list_customers()], ["AC3", "AC1", "AC2", "AC4"])
        move_customer_down(c3["id"])
        self.assertEqual([c["account_no"] for c in list_customers()], ["AC1", "AC3", "AC2", "AC4"])
        set_position(c4["id"], 1)
        self.assertEqual([c["account_no"] for c in list_customers()], ["AC4", "AC1", "AC3", "AC2"])
        self.assertEqual([c["route_order"] for c in list_customers()], [1, 2, 3, 4])

        lbl = format_customer_label(list_customers()[0])
        self.assertIn("1. Delta — Milk — Town [A/c AC4]", lbl)

    def test_archive_and_safe_deletion(self):
        c_empty = add_customer(account_no="E1", name="Empty Cust")
        c_used = add_customer(account_no="U1", name="Used Cust")
        add_loan(customer_id=c_used["id"], loan_number="LN-10", given_paise=100000, payable_paise=120000)

        # Cannot delete customer with loan history
        with self.assertRaises(ValidationError):
            delete_customer(c_used["id"])

        # Can archive customer with loan history
        archive_customer(c_used["id"])
        rows, _ = get_day_end_sheet_rows(today_iso())
        self.assertEqual(len(rows), 0)  # hidden from active sheet
        self.assertEqual(len(list_customers(include_archived=True)), 2)

        # Can delete customer with no loans/collections
        delete_customer(c_empty["id"])
        self.assertEqual(len(list_customers(include_archived=True)), 1)

    def test_loan_payable_differs_and_edit_preserves_due_date(self):
        c = add_customer(account_no="AC10", name="Lakshmi Mills Canteen", business="General Trade", place="Karanampettai")
        with self.assertRaises(ValidationError):
            add_loan(customer_id=c["id"], loan_number="LN-1", given_paise=100000, payable_paise=90000)

        loan = add_loan(
            customer_id=c["id"],
            loan_number="LN-1",
            given_paise=100000,
            payable_paise=120000,
            collection_frequency="Daily",
            start_date="2026-12-01",
            due_date="2027-02-15",
        )
        updated = update_loan(
            loan["loan_id"],
            loan_number="LN-1",
            given_paise=100000,
            payable_paise=120000,
            collection_frequency="Weekly",  # changed frequency; manual due date must stay intact
            start_date="2026-12-01",
            due_date="2027-02-15",
            notes="Updated note",
        )
        self.assertEqual(updated["due_date"], "2027-02-15")

    def test_collections_batch_completion_reversal_and_overpayment(self):
        c = add_customer(account_no="AC100", name="Karthik")
        l1 = add_loan(customer_id=c["id"], loan_number="LN-1", given_paise=50000, payable_paise=60000, start_date="2026-12-01")
        l2 = add_loan(customer_id=c["id"], loan_number="LN-2", given_paise=100000, payable_paise=100000, start_date="2026-12-01")

        # Day-End Sheet shows both loans separately
        sheet_rows, saved = get_day_end_sheet_rows("2026-12-10")
        self.assertEqual(len(sheet_rows), 2)
        self.assertEqual(saved, 0)

        # Batch all-or-nothing: one invalid row saves nothing
        with self.assertRaises(BatchValidationError):
            save_collection_batch(
                [
                    {"row_no": 1, "loan_id": l1["loan_id"], "amount_paise": 20000, "entry_token": "t1"},
                    {"row_no": 2, "loan_id": l2["loan_id"], "amount_paise": -500, "entry_token": "t2"},
                ],
                "2026-12-10",
                today_override="2026-12-28",
            )
        self.assertEqual(get_loan_summary(l1["loan_id"])["total_collected_paise"], 0)

        # Valid save completing l1
        res = save_collection_batch(
            [
                {"row_no": 1, "loan_id": l1["loan_id"], "amount_paise": 60000, "entry_token": "tok_complete"},
                {"row_no": 2, "loan_id": l2["loan_id"], "amount_paise": 25000, "entry_token": "tok_part"},
            ],
            "2026-12-10",
            today_override="2026-12-28",
        )
        self.assertEqual(res["saved_count"], 2)
        self.assertIn(l1["loan_id"], res["completed_loans"])
        self.assertEqual(get_loan_summary(l1["loan_id"])["loan_status"], "Completed")

        # Duplicate token rejected
        with self.assertRaises(BatchValidationError):
            save_collection_batch(
                [{"row_no": 1, "loan_id": l2["loan_id"], "amount_paise": 1000, "entry_token": "tok_part"}],
                "2026-12-10",
                today_override="2026-12-28",
            )

        # Overpayment refused by default
        with self.assertRaises(OverpaymentError):
            save_collection_batch(
                [{"row_no": 2, "loan_id": l2["loan_id"], "amount_paise": 90000, "entry_token": "tok_over"}],
                "2026-12-11",
                today_override="2026-12-28",
            )

        # Overpayment succeeds with valid Manager PIN override
        self.assertTrue(verify_manager_pin("1234"))
        with self.assertRaises(ValidationError):
            save_collection_batch(
                [{"row_no": 2, "loan_id": l2["loan_id"], "amount_paise": 90000, "entry_token": "tok_over_bad"}],
                "2026-12-11",
                allow_overpayment=True,
                pin_override="0000",
                today_override="2026-12-28",
            )
        save_collection_batch(
            [{"row_no": 2, "loan_id": l2["loan_id"], "amount_paise": 90000, "entry_token": "tok_over_ok"}],
            "2026-12-11",
            allow_overpayment=True,
            pin_override="1234",
            today_override="2026-12-28",
        )
        self.assertEqual(get_loan_summary(l2["loan_id"])["loan_status"], "Completed")

        # Reversing l1's payment reopens l1
        orig_id = res["inserted_ids"][0]
        rev = reverse_collection(orig_id, "Entered against wrong customer")
        self.assertEqual(rev["amount_paise"], -60000)
        self.assertEqual(rev["loan_status"], "Active")
        self.assertEqual(get_loan_summary(l1["loan_id"])["balance_paise"], 60000)

        # Cannot reverse twice
        with self.assertRaises(ValidationError):
            reverse_collection(orig_id, "Second try")

        # Dashboard net today collection includes reversal
        dash = get_dashboard_summary("2026-12-10")
        self.assertEqual(dash["today_collection_paise"], 25000)
        self.assertEqual(dash["today_entries_count"], 3)  # 2 payments + 1 reversal

    def test_pin_change_and_column_preferences(self):
        with self.assertRaises(ValidationError):
            change_manager_pin("9999", "5678", "5678")
        change_manager_pin("1234", "5678", "5678")
        self.assertFalse(verify_manager_pin("1234"))
        self.assertTrue(verify_manager_pin("5678"))

        cols = get_sheet_columns()
        cols[0], cols[1] = cols[1], cols[0]
        cols[3]["visible"] = False
        cols[2]["width"] = 280
        save_sheet_columns(cols)

        reloaded = get_sheet_columns()
        self.assertEqual(reloaded[0]["id"], cols[0]["id"])
        self.assertEqual(reloaded[2]["width"], 280)
        self.assertFalse(reloaded[3]["visible"])

        reset_cols = reset_sheet_columns()
        self.assertEqual(reset_cols[0]["id"], "sno")


if __name__ == "__main__":
    unittest.main()
