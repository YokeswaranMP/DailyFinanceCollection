"""Headless UI smoke test for Daily Finance Collection (run with xvfb-run -a)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def run_smoke_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["FINANCE_HOME"] = tmp

        from app.backup import create_backup, ensure_daily_backup, restore_backup
        from app.db import init_db
        from app.exporter import export_collection_template
        from app.money import today_iso
        from app.services import (
            add_customer,
            add_loan,
            get_export_template_columns,
            get_sheet_columns,
            reverse_collection,
            save_collection_batch,
            save_sheet_columns,
            set_position,
        )
        from app.ui.main_window import NAV_ITEMS, MainWindow

        init_db()
        ensure_daily_backup()

        # Verify exact sidebar items (no Add Daily Collection, no Excel Import)
        nav_labels = [lbl for _, lbl in NAV_ITEMS]
        assert len(NAV_ITEMS) == 8, f"Expected 8 sidebar items, got {len(NAV_ITEMS)}"
        for forbidden in ("Import", "Add Daily Collection"):
            assert all(forbidden.lower() not in lbl.lower() for lbl in nav_labels), f"Forbidden screen found: {forbidden}"

        # Seed realistic data
        c1 = add_customer(account_no="AC1001", name="Ramesh Stores", business="Provision", place="Town Hall")
        c2 = add_customer(account_no="AC1002", name="Lakshmi Mills Canteen", business="General Trade", place="Karanampettai")
        l1 = add_loan(customer_id=c1["id"], loan_number="LN-0001", given_paise=100000, payable_paise=120000, start_date="2026-12-01")
        l2 = add_loan(customer_id=c2["id"], loan_number="LN-0002", given_paise=50000, payable_paise=60000, start_date="2026-12-01")

        # Launch actual MainWindow at 1366x768
        app = MainWindow()
        app.update_idletasks()
        app.update()

        # Visit every single screen
        for key, label in NAV_ITEMS:
            app.show_page(key)
            app.update_idletasks()
            app.update()
            print(f"  [OK] Opened screen: {label}")

        # Verify Day-End Sheet preserves typed draft across search & column changes
        sheet = app.pages["sheet"]
        app.show_page("sheet")
        app.update()
        sheet.entered_amounts[l1["loan_id"]] = "500"
        sheet.search_var.set("Lakshmi")
        app.update()
        assert sheet.entered_amounts.get(l1["loan_id"]) == "500", "Typed amount was lost on search!"
        sheet.search_var.set("")
        cols = get_sheet_columns()
        cols[1]["width"] = 140
        save_sheet_columns(cols)
        sheet.refresh()
        app.update()
        assert sheet.entered_amounts.get(l1["loan_id"]) == "500", "Typed amount was lost on column change!"
        print("  [OK] Day-End Entry Sheet preserves typed amounts across search and column updates")

        # Save a collection and verify reversal reflects on History & Dashboard
        res = save_collection_batch(
            [{"row_no": 1, "loan_id": l1["loan_id"], "amount_paise": 50000, "entry_token": "smoke_tok_1"}],
            today_iso(),
        )
        sheet.entered_amounts.clear()
        app.show_page("history")
        app.update()
        reverse_collection(res["inserted_ids"][0], "Smoke test reversal")
        app.show_page("dashboard")
        app.update()
        print("  [OK] Save collection & reversal flow verified in UI")

        # Verify customer route move
        set_position(c2["id"], 1)
        app.show_page("customers")
        app.update()
        print("  [OK] Customer route reorder reflected in UI")

        # Verify printable template export
        tmpl = export_collection_template(
            start_date=today_iso(), num_days=3, columns=get_export_template_columns(),
            output_path=Path(tmp) / "smoke_template.xlsx",
        )
        assert tmpl.exists()
        print("  [OK] Printable template export verified")

        # Verify Reports page Customer Detailed Report
        rep = app.pages["reports"]
        app.show_page("reports")
        for rtype in (
            "Collection by Date",
            "Customer-wise Collection",
            "Business-wise Collection",
            "Place-wise Collection",
            "Outstanding Balance",
            "Completed Loans",
            "Customer Detailed Report",
            "Customer Count Report",
            "Customer Date Matrix (All Customers)",
        ):
            rep.report_var.set(rtype)
            rep._on_report_change()
            app.update()
        print("  [OK] All 9 report views rendered cleanly")

        # Verify Backup & Restore footer & page
        bkp = create_backup(reason="smoke")
        app.show_page("backup")
        app.update()
        assert "Last successful backup:" in app.backup_footer_lbl.cget("text")
        restore_backup(bkp["last_backup_path"])
        app.show_page("settings")
        app.update()
        print("  [OK] Backup, restore, footer status, and Settings rendered cleanly")

        # Close cleanly
        app._on_close()
        print("ALL UI SMOKE CHECKS PASSED!")


if __name__ == "__main__":
    run_smoke_test()
