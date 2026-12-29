"""Unit tests for printable Excel templates (3/4/5 days), customer detailed XLSX, CSV BOM, and PDF."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from app.db import init_db
from app.exporter import (
    export_collection_template,
    export_customer_detailed_xlsx,
    export_customer_matrix_csv,
    export_customer_matrix_pdf,
    export_customer_matrix_xlsx,
    export_report_csv,
    export_report_pdf,
    export_report_xlsx,
    generate_template_dates,
)
from app.reports import customer_date_matrix_report, customer_detailed_report
from app.services import add_customer, add_loan, get_export_template_columns, save_collection_batch


class TestExporter(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("FINANCE_HOME")
        os.environ["FINANCE_HOME"] = self._tmp.name
        init_db()

        self.c = add_customer(account_no="00123", name="Lakshmi Mills Canteen", business="General Trade", place="Karanampettai", phone="9876543210")
        self.l = add_loan(customer_id=self.c["id"], loan_number="LN-001", given_paise=100000, payable_paise=120000, start_date="2026-12-01")
        save_collection_batch(
            [{"row_no": 1, "loan_id": self.l["loan_id"], "amount_paise": 25000, "entry_token": "exp1"}],
            "2026-12-20",
            today_override="2026-12-28",
        )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("FINANCE_HOME", None)
        else:
            os.environ["FINANCE_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_printable_template_3_4_5_days_and_formatting(self):
        self.assertEqual(generate_template_dates("2026-12-27", 3), ["2026-12-27", "2026-12-28", "2026-12-29"])
        with self.assertRaises(ValueError):
            generate_template_dates("2026-12-27", 7)

        cols = get_export_template_columns()
        # Enable optional Phone & Loan Balance
        for col in cols:
            if col["id"] in ("phone", "loan_balance"):
                col["visible"] = True

        for n_days in (3, 4, 5):
            out = Path(self._tmp.name) / f"tmpl_{n_days}.xlsx"
            res_path = export_collection_template(start_date="2026-12-27", num_days=n_days, columns=cols, output_path=out)
            self.assertTrue(res_path.exists())

            wb = load_workbook(str(res_path))
            ws = wb.active
            self.assertEqual(ws.page_setup.orientation, ws.ORIENTATION_LANDSCAPE)
            self.assertEqual(ws.page_setup.fitToWidth, 1)
            self.assertIsNotNone(ws.freeze_panes)
            self.assertTrue(ws.print_title_rows)
            self.assertTrue(ws.print_area)

            # Account number preserved as text with leading zeros
            acc_cell = ws.cell(row=5, column=2)
            self.assertEqual(acc_cell.value, "00123")
            self.assertEqual(acc_cell.number_format, "@")

            # Verify date headers appended correctly
            headers = [ws.cell(row=4, column=c).value for c in range(1, ws.max_column + 1)]
            self.assertIn("27-12", headers)
            self.assertIn("Phone", headers)
            self.assertIn("Loan Balance", headers)
            expected_visible = sum(1 for c in cols if c["visible"])
            self.assertEqual(len(headers), expected_visible + n_days)

    def test_customer_detailed_xlsx_and_generic_exports(self):
        detail = customer_detailed_report(self.c["id"], "2026-12-28")
        xlsx_path = Path(self._tmp.name) / "cust_detail.xlsx"
        export_customer_detailed_xlsx(detail, output_path=xlsx_path)
        self.assertTrue(xlsx_path.exists())
        wb = load_workbook(str(xlsx_path))
        ws = wb.active
        all_text = " ".join(str(cell.value or "") for row in ws.iter_rows() for cell in row)
        self.assertIn("1. CUSTOMER INFORMATION", all_text)
        self.assertIn("2. LOAN INFORMATION", all_text)
        self.assertIn("3. COLLECTION HISTORY", all_text)
        self.assertIn("4. FINANCIAL SUMMARY", all_text)

        cols = [
            {"label": "Account", "type": "text"},
            {"label": "Name", "type": "str"},
            {"label": "Amount", "type": "money"},
        ]
        rows = [["00123", "Lakshmi", 25000]]
        tot = ["TOTAL", "", 25000]

        gen_xlsx = export_report_xlsx("Test Report", cols, rows, total_row=tot, output_path=Path(self._tmp.name) / "r.xlsx")
        self.assertTrue(gen_xlsx.exists())

        csv_path = export_report_csv("Test Report", cols, rows, total_row=tot, output_path=Path(self._tmp.name) / "r.csv")
        raw_bytes = csv_path.read_bytes()
        self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"))  # UTF-8 BOM for LibreOffice Calc

        pdf_path = export_report_pdf("Test Report", cols, rows, total_row=tot, output_path=Path(self._tmp.name) / "r.pdf")
        self.assertTrue(pdf_path.exists())
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))

    def test_customer_date_matrix_exports(self):
        matrix = customer_date_matrix_report("2026-12-01", "2026-12-31")
        mx_xlsx = export_customer_matrix_xlsx(matrix, output_path=Path(self._tmp.name) / "matrix.xlsx")
        self.assertTrue(mx_xlsx.exists())
        wb = load_workbook(str(mx_xlsx))
        ws = wb.active
        self.assertEqual(ws.freeze_panes, "G5")
        # 2026-12-01 (col 7) has no entry -> strictly blank None cell!
        self.assertIsNone(ws.cell(row=5, column=7).value)
        # 2026-12-20 (col 26) has 25000 paise = 250 rupees
        self.assertEqual(ws.cell(row=5, column=26).value, 250)

        mx_csv = export_customer_matrix_csv(matrix, output_path=Path(self._tmp.name) / "matrix.csv")
        self.assertTrue(mx_csv.read_bytes().startswith(b"\xef\xbb\xbf"))

        mx_pdf = export_customer_matrix_pdf(matrix, output_path=Path(self._tmp.name) / "matrix.pdf")
        self.assertTrue(mx_pdf.exists())
        self.assertTrue(mx_pdf.read_bytes().startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
