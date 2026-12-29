"""Unit tests for money parsing, Indian formatting, date handling, and due statuses."""

from __future__ import annotations

import datetime as dt
import unittest

from app.money import (
    MAX_PAISE,
    compute_due_status,
    date_range_for_preset,
    default_due_date,
    format_date,
    format_inr,
    format_rs,
    parse_date,
    parse_rupees,
    validate_collection_date,
)


class TestMoneyAndDates(unittest.TestCase):
    def test_parse_rupees_valid(self):
        self.assertEqual(parse_rupees("₹500"), 50000)
        self.assertEqual(parse_rupees("Rs.500"), 50000)
        self.assertEqual(parse_rupees("Rs. 1,250.50"), 125050)
        self.assertEqual(parse_rupees("1,250.50"), 125050)
        self.assertEqual(parse_rupees("500"), 50000)
        self.assertEqual(parse_rupees("0", allow_zero=True), 0)
        self.assertEqual(parse_rupees("₹12,34,567.5"), 123456750)
        self.assertEqual(parse_rupees("100.00"), 10000)

    def test_parse_rupees_rejects_invalid(self):
        invalid_cases = [
            "",
            "   ",
            "-500",
            "₹-100",
            "0",
            "0.00",
            "10.123",
            "1e5",
            "1E3",
            "1_000",
            "abc",
            "50..00",
            "1,,000",
            "100,",
            ",100",
            str(MAX_PAISE // 100 + 1),
        ]
        for raw in invalid_cases:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_rupees(raw)

        with self.assertRaises(ValueError):
            parse_rupees(12.5)  # type: ignore[arg-type]

    def test_format_inr_and_rs(self):
        self.assertEqual(format_inr(50000), "₹500")
        self.assertEqual(format_inr(125000), "₹1,250")
        self.assertEqual(format_inr(123456700), "₹12,34,567")
        self.assertEqual(format_inr(123456750), "₹12,34,567.50")
        self.assertEqual(format_inr(-50000), "-₹500")
        self.assertEqual(format_inr(0), "₹0")
        self.assertEqual(format_rs(123456750), "Rs. 12,34,567.50")
        self.assertEqual(format_rs(-10000), "-Rs. 100")

    def test_date_parse_and_display(self):
        self.assertEqual(parse_date("27-12-2026"), "2026-12-27")
        self.assertEqual(parse_date("27/12/2026"), "2026-12-27")
        self.assertEqual(parse_date("27.12.2026"), "2026-12-27")
        self.assertEqual(parse_date("5-1-2026"), "2026-01-05")
        self.assertEqual(format_date("2026-12-27"), "27-12-2026")
        with self.assertRaises(ValueError):
            parse_date("31-02-2026")
        with self.assertRaises(ValueError):
            parse_date("2026-12-27")  # display format parser rejects ISO
        with self.assertRaises(ValueError):
            parse_date("")

    def test_validate_collection_date(self):
        self.assertEqual(
            validate_collection_date("2026-12-20", loan_start_iso="2026-12-01", today="2026-12-28"),
            "2026-12-20",
        )
        # Future date rejected
        with self.assertRaises(ValueError):
            validate_collection_date("2026-12-29", loan_start_iso="2026-12-01", today="2026-12-28")
        # Before loan start date rejected
        with self.assertRaises(ValueError):
            validate_collection_date("2026-11-30", loan_start_iso="2026-12-01", today="2026-12-28")

    def test_due_dates_and_statuses(self):
        self.assertEqual(default_due_date("2026-01-01", "Daily"), (dt.date(2026, 1, 1) + dt.timedelta(days=100)).isoformat())
        self.assertEqual(default_due_date("2026-01-01", "Weekly"), (dt.date(2026, 1, 1) + dt.timedelta(days=70)).isoformat())

        self.assertEqual(compute_due_status("2026-12-10", 0, "2026-12-28")[0], "Completed")
        self.assertEqual(compute_due_status("2026-12-10", -500, "2026-12-28")[0], "Completed")
        self.assertEqual(compute_due_status("2026-12-27", 10000, "2026-12-28"), ("Overdue", -1))
        self.assertEqual(compute_due_status("2026-12-28", 10000, "2026-12-28"), ("Due Today", 0))
        self.assertEqual(compute_due_status("2026-12-29", 10000, "2026-12-28"), ("Due Soon", 1))
        self.assertEqual(compute_due_status("2027-01-04", 10000, "2026-12-28"), ("Due Soon", 7))
        self.assertEqual(compute_due_status("2027-01-05", 10000, "2026-12-28"), ("Normal", 8))

    def test_date_range_presets(self):
        # 2026-12-28 is Monday
        self.assertEqual(date_range_for_preset("This Week", "2026-12-28"), ("2026-12-28", "2026-12-28"))
        self.assertEqual(date_range_for_preset("This Week", "2026-12-30"), ("2026-12-28", "2026-12-30"))
        self.assertEqual(date_range_for_preset("Last Month", "2026-12-28"), ("2026-11-01", "2026-11-30"))


if __name__ == "__main__":
    unittest.main()
