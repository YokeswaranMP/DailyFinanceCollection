"""Reports screen supporting all 8 required reports and XLSX / CSV / PDF exports."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from app.exporter import (
    export_customer_detailed_xlsx,
    export_customer_matrix_csv,
    export_customer_matrix_pdf,
    export_customer_matrix_xlsx,
    export_report_csv,
    export_report_pdf,
    export_report_xlsx,
)
from app.money import date_range_for_preset, format_date, format_inr, format_short_date, parse_date, today_iso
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
from app.ui.dialogs import DatePickerDialog
from app.ui.theme import COLORS, configure_treeview_status_tags

REPORT_TYPES = [
    "Collection by Date",
    "Customer-wise Collection",
    "Business-wise Collection",
    "Place-wise Collection",
    "Outstanding Balance",
    "Completed Loans",
    "Customer Detailed Report",
    "Customer Count Report",
    "Customer Date Matrix (All Customers)",
]


class ReportsPage(ttk.Frame):
    """Unified Reports view with date filters, Customer Detailed lookup, and exports."""

    def __init__(self, parent: tk.Misc):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.report_var = tk.StringVar(value=REPORT_TYPES[0])
        self.preset_var = tk.StringVar(value="This Month")
        self._last_export_spec: dict[str, Any] | None = None
        self._last_detail_data: dict[str, Any] | None = None
        self._last_matrix_data: dict[str, Any] | None = None
        self._detail_matches: dict[str, int] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Reports", style="Heading.TLabel").pack(side="left")

        ttk.Button(hdr, text="Export PDF", command=lambda: self._export("pdf")).pack(side="right", padx=(4, 0))
        ttk.Button(hdr, text="Export CSV", command=lambda: self._export("csv")).pack(side="right", padx=(4, 0))
        ttk.Button(hdr, text="Export Excel (XLSX)", style="Primary.TButton", command=lambda: self._export("xlsx")).pack(side="right", padx=(4, 0))

        # Report selector + date filter bar
        bar = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=10, pady=8
        )
        bar.pack(fill="x", pady=(0, 8))

        row1 = ttk.Frame(bar, style="White.TFrame")
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="Report Type:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.report_combo = ttk.Combobox(row1, textvariable=self.report_var, values=REPORT_TYPES, state="readonly", width=36)
        self.report_combo.pack(side="left", padx=(0, 14))
        self.report_combo.bind("<<ComboboxSelected>>", lambda e: self._on_report_change())

        ttk.Label(row1, text="Date Filter:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.preset_combo = ttk.Combobox(
            row1,
            textvariable=self.preset_var,
            values=("Today", "Yesterday", "This Week", "This Month", "Last Month", "Custom Date Range"),
            state="readonly",
            width=20,
        )
        self.preset_combo.pack(side="left", padx=(0, 8))
        self.preset_combo.bind("<<ComboboxSelected>>", lambda e: self._on_preset_change())
        ttk.Button(row1, text="Run Report", style="Success.TButton", command=self.refresh).pack(side="left")

        # Custom date range row (shown only when Custom Date Range is chosen)
        self.custom_row = ttk.Frame(bar, style="White.TFrame")
        self.from_var = tk.StringVar(value=format_date(today_iso()))
        self.to_var = tk.StringVar(value=format_date(today_iso()))
        ttk.Label(self.custom_row, text="From Date:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(self.custom_row, textvariable=self.from_var, width=13).pack(side="left")
        ttk.Button(self.custom_row, text="📅", width=3, command=lambda: self._pick(self.from_var)).pack(side="left", padx=(2, 12))
        ttk.Label(self.custom_row, text="To Date:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        ttk.Entry(self.custom_row, textvariable=self.to_var, width=13).pack(side="left")
        ttk.Button(self.custom_row, text="📅", width=3, command=lambda: self._pick(self.to_var)).pack(side="left", padx=(2, 10))
        ttk.Button(self.custom_row, text="Apply Dates", command=self.refresh).pack(side="left")

        # Customer Detailed search row (shown only for Customer Detailed Report)
        self.detail_search_row = ttk.Frame(bar, style="White.TFrame")
        ttk.Label(self.detail_search_row, text="Find Customer (Account / Loan / Name):", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.detail_query_var = tk.StringVar()
        q_ent = ttk.Entry(self.detail_search_row, textvariable=self.detail_query_var, width=26)
        q_ent.pack(side="left", padx=(0, 6))
        q_ent.bind("<Return>", lambda e: self._search_detail_customers())
        ttk.Button(self.detail_search_row, text="Search", command=self._search_detail_customers).pack(side="left", padx=(0, 10))
        self.detail_pick_var = tk.StringVar()
        self.detail_combo = ttk.Combobox(self.detail_search_row, textvariable=self.detail_pick_var, state="readonly", width=36)
        self.detail_combo.pack(side="left", padx=(0, 6))
        self.detail_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        # Display container
        self.body_card = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=8, pady=8
        )
        self.body_card.pack(fill="both", expand=True)

        # Inline status / empty message banner
        self.msg_lbl = ttk.Label(self.body_card, text="", style="CardMuted.TLabel", anchor="center")

        # Standard report summary + treeview
        self.std_frame = ttk.Frame(self.body_card, style="White.TFrame")
        self.tree = ttk.Treeview(self.std_frame, show="headings", selectmode="browse")
        configure_treeview_status_tags(self.tree)
        self.tree.tag_configure("total_row", background="#E2E8F0", foreground="#0F172A", font=("DejaVu Sans", 9, "bold"))
        vsb = ttk.Scrollbar(self.std_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self.std_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.std_frame.rowconfigure(0, weight=1)
        self.std_frame.columnconfigure(0, weight=1)

        self.total_bar = tk.Label(
            self.body_card, text="", bg="#F1F5F9", fg=COLORS["text"],
            font=("DejaVu Sans", 10, "bold"), anchor="w", padx=10, pady=8, relief="solid", borderwidth=1
        )

        # Detailed customer report container (info + loans + history)
        self.detail_frame = ttk.Frame(self.body_card, style="White.TFrame")

    def _on_report_change(self) -> None:
        rtype = self.report_var.get()
        if rtype == "Customer Detailed Report":
            self.detail_search_row.pack(fill="x", pady=(6, 0))
            self._search_detail_customers()
        else:
            self.detail_search_row.pack_forget()
        self.refresh()

    def _on_preset_change(self) -> None:
        if self.preset_var.get() == "Custom Date Range":
            self.custom_row.pack(fill="x", pady=(6, 0))
        else:
            self.custom_row.pack_forget()
            self.refresh()

    def _pick(self, var: tk.StringVar) -> None:
        try:
            iso = parse_date(var.get())
        except Exception:
            iso = today_iso()
        dlg = DatePickerDialog(self, iso, allow_future=True)
        self.wait_window(dlg)
        if dlg.result:
            var.set(format_date(dlg.result))

    def _date_bounds(self) -> tuple[str | None, str | None, str]:
        preset = self.preset_var.get()
        if preset == "Custom Date Range":
            f_iso = parse_date(self.from_var.get())
            t_iso = parse_date(self.to_var.get())
            if f_iso > t_iso:
                raise ValueError("From Date cannot be after To Date.")
            return f_iso, t_iso, f"{format_date(f_iso)} to {format_date(t_iso)}"
        f_iso, t_iso = date_range_for_preset(preset)
        lbl = f"{preset}: {format_date(f_iso)} to {format_date(t_iso)}" if f_iso and t_iso else preset
        return f_iso, t_iso, lbl

    def _search_detail_customers(self) -> None:
        matches = find_customers_for_detail(self.detail_query_var.get())
        self._detail_matches = {}
        labels = []
        for c in matches:
            lbl = f"{c['route_order']}. {c['name']} [A/c {c['account_no']}]"
            if c.get("place"):
                lbl += f" — {c['place']}"
            labels.append(lbl)
            self._detail_matches[lbl] = int(c["id"])
        self.detail_combo["values"] = labels
        if labels:
            self.detail_combo.current(0)
            self.refresh()
        else:
            self.detail_pick_var.set("")
            self._show_empty("No customers match that Account Number, Loan Number, or Name.")

    def _show_empty(self, text: str) -> None:
        self.std_frame.pack_forget()
        self.detail_frame.pack_forget()
        self.total_bar.pack_forget()
        self.msg_lbl.config(text=text)
        self.msg_lbl.pack(fill="both", expand=True, pady=30)
        self._last_export_spec = None
        self._last_detail_data = None
        self._last_matrix_data = None

    def _populate_tree(
        self,
        col_defs: list[dict[str, Any]],
        display_rows: list[list[Any]],
        tags: list[str] | None = None,
        *,
        stretch: bool = True,
    ) -> None:
        self.detail_frame.pack_forget()
        self.msg_lbl.pack_forget()
        self.std_frame.pack(fill="both", expand=True)

        col_ids = [c["id"] for c in col_defs]
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = col_ids
        for c in col_defs:
            self.tree.heading(c["id"], text=c["label"], anchor="center")
            self.tree.column(
                c["id"],
                width=c.get("width", 120),
                minwidth=c.get("minwidth", 55),
                anchor=c.get("anchor", "w"),
                stretch=stretch,
            )

        for idx, vals in enumerate(display_rows):
            tag = tags[idx] if tags and idx < len(tags) else ("even" if idx % 2 == 0 else "odd")
            self.tree.insert("", "end", values=vals, tags=(tag,))

    def refresh(self) -> None:
        rtype = self.report_var.get()
        try:
            d_from, d_to, range_label = self._date_bounds()
        except ValueError as exc:
            self._show_empty(f"Invalid date filter: {exc}")
            return

        if rtype == "Customer Detailed Report":
            self._last_matrix_data = None
            self._render_customer_detailed()
            return

        self._last_detail_data = None
        self._last_matrix_data = None

        if rtype == "Collection by Date":
            res = collection_by_date(d_from, d_to)
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("No collections found for the selected date range.")
                return
            col_defs = [
                {"id": "date", "label": "Date", "width": 120, "anchor": "center", "type": "str"},
                {"id": "pay_cnt", "label": "Payments", "width": 100, "anchor": "e", "type": "int"},
                {"id": "rev_cnt", "label": "Reversals", "width": 100, "anchor": "e", "type": "int"},
                {"id": "gross", "label": "Gross Collected", "width": 140, "anchor": "e", "type": "money"},
                {"id": "rev_amt", "label": "Reversals Amt", "width": 140, "anchor": "e", "type": "money"},
                {"id": "net", "label": "Net Collection", "width": 150, "anchor": "e", "type": "money"},
            ]
            disp = [
                [format_date(r["collection_date"]), r["payment_count"], r["reversal_count"],
                 format_inr(int(r["gross_paise"])), format_inr(int(r["reversal_paise"])), format_inr(int(r["net_paise"]))]
                for r in rows
            ]
            raw = [
                [format_date(r["collection_date"]), int(r["payment_count"]), int(r["reversal_count"]),
                 int(r["gross_paise"]), int(r["reversal_paise"]), int(r["net_paise"])]
                for r in rows
            ]
            total_raw = ["TOTAL", tot["payment_count"], tot["reversal_count"], tot["gross_paise"], tot["reversal_paise"], tot["net_paise"]]
            self._populate_tree(col_defs, disp)
            self.total_bar.config(
                text=f"{range_label}   |   Payments: {tot['payment_count']}   |   Reversals: {tot['reversal_count']}   |   Net Total: {format_inr(tot['net_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": range_label, "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Customer-wise Collection":
            res = customer_wise_collection(d_from, d_to)
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("No customer collections found for the selected date range.")
                return
            col_defs = [
                {"id": "acc", "label": "Account No", "width": 100, "anchor": "w", "type": "text"},
                {"id": "name", "label": "Customer Name", "width": 200, "anchor": "w", "type": "str"},
                {"id": "business", "label": "Business", "width": 130, "anchor": "w", "type": "str"},
                {"id": "place", "label": "Place", "width": 120, "anchor": "w", "type": "str"},
                {"id": "entries", "label": "Entries", "width": 80, "anchor": "e", "type": "int"},
                {"id": "net", "label": "Net Collected", "width": 140, "anchor": "e", "type": "money"},
            ]
            disp = [
                [r["account_no"], r["customer_name"], r["business"], r["place"], r["entry_count"], format_inr(int(r["net_paise"]))]
                for r in rows
            ]
            raw = [
                [r["account_no"], r["customer_name"], r["business"], r["place"], int(r["entry_count"]), int(r["net_paise"])]
                for r in rows
            ]
            total_raw = ["TOTAL", f"{tot['customer_count']} customers", "", "", tot["entry_count"], tot["net_paise"]]
            self._populate_tree(col_defs, disp)
            self.total_bar.config(
                text=f"{range_label}   |   Customers: {tot['customer_count']}   |   Entries: {tot['entry_count']}   |   Net Total: {format_inr(tot['net_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": range_label, "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Business-wise Collection":
            res = business_wise_collection(d_from, d_to)
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("No business-wise collections found for the selected date range.")
                return
            col_defs = [
                {"id": "business", "label": "Business", "width": 240, "anchor": "w", "type": "str"},
                {"id": "customers", "label": "Customers", "width": 110, "anchor": "e", "type": "int"},
                {"id": "entries", "label": "Entries", "width": 110, "anchor": "e", "type": "int"},
                {"id": "net", "label": "Net Collected", "width": 160, "anchor": "e", "type": "money"},
            ]
            disp = [[r["business"], r["customer_count"], r["entry_count"], format_inr(int(r["net_paise"]))] for r in rows]
            raw = [[r["business"], int(r["customer_count"]), int(r["entry_count"]), int(r["net_paise"])] for r in rows]
            total_raw = ["TOTAL", tot["customer_count"], tot["entry_count"], tot["net_paise"]]
            self._populate_tree(col_defs, disp)
            self.total_bar.config(
                text=f"{range_label}   |   Entries: {tot['entry_count']}   |   Net Total: {format_inr(tot['net_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": range_label, "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Place-wise Collection":
            res = place_wise_collection(d_from, d_to)
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("No place-wise collections found for the selected date range.")
                return
            col_defs = [
                {"id": "place", "label": "Place", "width": 240, "anchor": "w", "type": "str"},
                {"id": "customers", "label": "Customers", "width": 110, "anchor": "e", "type": "int"},
                {"id": "entries", "label": "Entries", "width": 110, "anchor": "e", "type": "int"},
                {"id": "net", "label": "Net Collected", "width": 160, "anchor": "e", "type": "money"},
            ]
            disp = [[r["place"], r["customer_count"], r["entry_count"], format_inr(int(r["net_paise"]))] for r in rows]
            raw = [[r["place"], int(r["customer_count"]), int(r["entry_count"]), int(r["net_paise"])] for r in rows]
            total_raw = ["TOTAL", tot["customer_count"], tot["entry_count"], tot["net_paise"]]
            self._populate_tree(col_defs, disp)
            self.total_bar.config(
                text=f"{range_label}   |   Entries: {tot['entry_count']}   |   Net Total: {format_inr(tot['net_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": range_label, "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Outstanding Balance":
            res = outstanding_balance_report()
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("All loans are completed. No outstanding balances.")
                return
            col_defs = [
                {"id": "acc", "label": "Account No", "width": 95, "anchor": "w", "type": "text"},
                {"id": "name", "label": "Customer", "width": 180, "anchor": "w", "type": "str"},
                {"id": "loan", "label": "Loan No", "width": 90, "anchor": "center", "type": "text"},
                {"id": "given", "label": "Given", "width": 105, "anchor": "e", "type": "money"},
                {"id": "payable", "label": "Payable", "width": 105, "anchor": "e", "type": "money"},
                {"id": "collected", "label": "Collected", "width": 105, "anchor": "e", "type": "money"},
                {"id": "balance", "label": "Balance", "width": 115, "anchor": "e", "type": "money"},
                {"id": "due", "label": "Due Date", "width": 95, "anchor": "center", "type": "str"},
                {"id": "status", "label": "Due Status", "width": 95, "anchor": "center", "type": "str"},
            ]
            disp, raw, tags = [], [], []
            for idx, r in enumerate(rows):
                ds = r["due_status"]
                tags.append("overdue" if ds == "Overdue" else ("due_today" if ds == "Due Today" else ("due_soon" if ds == "Due Soon" else ("even" if idx % 2 == 0 else "odd"))))
                disp.append([
                    r["account_no"], r["customer_name"], r["loan_number"],
                    format_inr(int(r["given_paise"])), format_inr(int(r["payable_paise"])),
                    format_inr(int(r["total_collected_paise"])), format_inr(int(r["balance_paise"])),
                    format_date(r["due_date"]), ds,
                ])
                raw.append([
                    r["account_no"], r["customer_name"], r["loan_number"],
                    int(r["given_paise"]), int(r["payable_paise"]),
                    int(r["total_collected_paise"]), int(r["balance_paise"]),
                    format_date(r["due_date"]), ds,
                ])
            total_raw = ["TOTAL", f"{tot['loan_count']} active loans", "", tot["given_paise"], tot["payable_paise"], tot["total_collected_paise"], tot["balance_paise"], "", ""]
            self._populate_tree(col_defs, disp, tags=tags)
            self.total_bar.config(
                text=f"Active Loans: {tot['loan_count']}   |   Payable: {format_inr(tot['payable_paise'])}   |   Collected: {format_inr(tot['total_collected_paise'])}   |   Total Outstanding: {format_inr(tot['balance_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": f"As of {format_date(res['ref_date'])}", "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Completed Loans":
            res = completed_loans_report(d_from, d_to)
            rows = res["rows"]
            tot = res["totals"]
            if not rows:
                self._show_empty("No completed loans found for the selected date range.")
                return
            col_defs = [
                {"id": "acc", "label": "Account No", "width": 95, "anchor": "w", "type": "text"},
                {"id": "name", "label": "Customer", "width": 190, "anchor": "w", "type": "str"},
                {"id": "loan", "label": "Loan No", "width": 95, "anchor": "center", "type": "text"},
                {"id": "given", "label": "Given", "width": 110, "anchor": "e", "type": "money"},
                {"id": "payable", "label": "Payable", "width": 110, "anchor": "e", "type": "money"},
                {"id": "collected", "label": "Collected", "width": 110, "anchor": "e", "type": "money"},
                {"id": "completed", "label": "Completed On", "width": 110, "anchor": "center", "type": "str"},
            ]
            disp = [
                [r["account_no"], r["customer_name"], r["loan_number"],
                 format_inr(int(r["given_paise"])), format_inr(int(r["payable_paise"])),
                 format_inr(int(r["total_collected_paise"])), format_date(r.get("completion_date") or r.get("closed_date"))]
                for r in rows
            ]
            raw = [
                [r["account_no"], r["customer_name"], r["loan_number"],
                 int(r["given_paise"]), int(r["payable_paise"]), int(r["total_collected_paise"]),
                 format_date(r.get("completion_date") or r.get("closed_date"))]
                for r in rows
            ]
            total_raw = ["TOTAL", f"{tot['loan_count']} loans", "", tot["given_paise"], tot["payable_paise"], tot["total_collected_paise"], ""]
            self._populate_tree(col_defs, disp)
            self.total_bar.config(
                text=f"{range_label}   |   Completed Loans: {tot['loan_count']}   |   Total Collected: {format_inr(tot['total_collected_paise'])}"
            )
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {"title": rtype, "subtitle": range_label, "columns": col_defs, "rows": raw, "total_row": total_raw}

        elif rtype == "Customer Count Report":
            res = customer_count_report(d_from, d_to)
            new_rows = res["new_customer_rows"]
            col_defs = [
                {"id": "acc", "label": "Account No", "width": 110, "anchor": "w", "type": "text"},
                {"id": "name", "label": "Customer Name", "width": 220, "anchor": "w", "type": "str"},
                {"id": "business", "label": "Business", "width": 140, "anchor": "w", "type": "str"},
                {"id": "place", "label": "Place", "width": 140, "anchor": "w", "type": "str"},
                {"id": "status", "label": "Status", "width": 95, "anchor": "center", "type": "str"},
                {"id": "added", "label": "Date Added", "width": 115, "anchor": "center", "type": "str"},
            ]
            disp = [
                [r["account_no"], r["name"], r["business"], r["place"], r["status"], format_date(r["created_at"][:10])]
                for r in new_rows
            ]
            raw = [
                [r["account_no"], r["name"], r["business"], r["place"], r["status"], format_date(r["created_at"][:10])]
                for r in new_rows
            ]
            summary_line = (
                f"Period: {format_date(res['start_date'])} to {format_date(res['end_date'])}   |   "
                f"Total Customers (All): {res['total_customers']}   |   "
                f"New Customers Added: {res['new_customers_added']}   |   "
                f"Active: {res['active_customers']}   |   Archived: {res['archived_customers']}"
            )
            self._populate_tree(col_defs, disp)
            self.total_bar.config(text=summary_line)
            self.total_bar.pack(fill="x", pady=(6, 0))
            if not new_rows:
                self.msg_lbl.config(text="No new customers were added during this date range (see total customer counts below).")
                self.msg_lbl.pack(fill="x", pady=(4, 2))
            self._last_export_spec = {
                "title": rtype,
                "subtitle": summary_line,
                "columns": col_defs,
                "rows": raw,
                "total_row": [
                    "SUMMARY",
                    f"Total: {res['total_customers']}",
                    f"New: {res['new_customers_added']}",
                    f"Active: {res['active_customers']}",
                    f"Archived: {res['archived_customers']}",
                    "",
                ],
            }

        elif rtype == "Customer Date Matrix (All Customers)":
            try:
                matrix = customer_date_matrix_report(d_from, d_to)
            except ValueError as exc:
                self._show_empty(f"Invalid date range: {exc}")
                return
            self._last_matrix_data = matrix
            dates = matrix["dates"]
            m_rows = matrix["rows"]
            if not m_rows:
                self._show_empty("No customers found in the database.")
                return

            multi_year = len({d[:4] for d in dates}) > 1
            col_defs = [
                {"id": "sno", "label": "S.No", "width": 52, "minwidth": 45, "anchor": "center"},
                {"id": "acc", "label": "Acc.No", "width": 88, "minwidth": 70, "anchor": "w"},
                {"id": "name", "label": "Customer Name", "width": 175, "minwidth": 130, "anchor": "w"},
                {"id": "business", "label": "Business", "width": 115, "minwidth": 85, "anchor": "w"},
                {"id": "place", "label": "Place", "width": 110, "minwidth": 85, "anchor": "w"},
                {"id": "status", "label": "Status", "width": 78, "minwidth": 65, "anchor": "center"},
            ]
            for d_iso in dates:
                col_defs.append({
                    "id": f"d_{d_iso}",
                    "label": format_date(d_iso) if multi_year else format_short_date(d_iso),
                    "width": 88 if multi_year else 76,
                    "minwidth": 66,
                    "anchor": "e",
                })
            col_defs.append({"id": "row_total", "label": "Total", "width": 108, "minwidth": 85, "anchor": "e"})

            disp: list[list[Any]] = []
            tags: list[str] = []
            for idx, r in enumerate(m_rows):
                date_cells = [
                    "" if r["amounts_by_date"].get(d) is None else format_inr(int(r["amounts_by_date"][d]))
                    for d in dates
                ]
                disp.append(
                    [r["sno"], r["account_no"], r["customer_name"], r["business"], r["place"], r["status"]]
                    + date_cells
                    + [format_inr(int(r["row_total_paise"]))]
                )
                tags.append("completed" if r["status"] != "Active" else ("even" if idx % 2 == 0 else "odd"))

            # Bottom column totals row inside the scrollable grid so totals align under every date
            tot_cells = [
                "" if matrix["date_totals"].get(d) is None else format_inr(int(matrix["date_totals"][d]))
                for d in dates
            ]
            disp.append(
                ["", "", "DATE TOTALS", "", "", ""]
                + tot_cells
                + [format_inr(int(matrix["grand_total_paise"]))]
            )
            tags.append("total_row")

            self._populate_tree(col_defs, disp, tags=tags, stretch=False)
            summary_line = (
                f"{format_date(matrix['date_from'])} to {format_date(matrix['date_to'])} ({len(dates)} days)   |   "
                f"Customers: {matrix['total_customers']} (Active: {matrix['active_customers']}, Archived: {matrix['archived_customers']})   |   "
                f"Grand Total: {format_inr(int(matrix['grand_total_paise']))}"
            )
            self.total_bar.config(text=summary_line)
            self.total_bar.pack(fill="x", pady=(6, 0))
            self._last_export_spec = {
                "title": f"Customer_Date_Matrix_{matrix['date_from']}_to_{matrix['date_to']}",
                "subtitle": summary_line,
            }

    def _render_customer_detailed(self) -> None:
        lbl = self.detail_pick_var.get()
        cid = self._detail_matches.get(lbl)
        if cid is None:
            self._show_empty("Search and select a customer by Account Number, Loan Number, or Name.")
            return

        detail = customer_detailed_report(cid)
        self._last_detail_data = detail
        cust = detail["customer"]
        loans = detail["loans"]
        history = detail["history"]
        summary = detail["summary"]

        self.std_frame.pack_forget()
        self.msg_lbl.pack_forget()
        self.total_bar.pack_forget()

        for w in self.detail_frame.winfo_children():
            w.destroy()
        self.detail_frame.pack(fill="both", expand=True)

        # Customer info banner
        info_txt = (
            f"Customer: {cust['name']}   |   A/c: {cust['account_no']}   |   "
            f"Business: {cust['business'] or '—'}   |   Place: {cust['place'] or '—'}   |   "
            f"Phone: {cust['phone'] or '—'}   |   Status: {cust['status']}"
        )
        tk.Label(
            self.detail_frame, text=info_txt, bg="#EFF6FF", fg=COLORS["primary"],
            font=("DejaVu Sans", 10, "bold"), anchor="w", padx=10, pady=8, relief="solid", borderwidth=1
        ).pack(fill="x", pady=(0, 8))

        # Loans table
        ttk.Label(self.detail_frame, text=f"Loans ({len(loans)})", style="Subheading.TLabel").pack(anchor="w")
        l_cols = ("loan_no", "freq", "start", "due", "given", "payable", "collected", "balance", "status")
        l_tree = ttk.Treeview(self.detail_frame, columns=l_cols, show="headings", height=4)
        for cid_c, label, w, anch in [
            ("loan_no", "Loan No", 85, "center"),
            ("freq", "Freq", 70, "center"),
            ("start", "Start", 90, "center"),
            ("due", "Due", 90, "center"),
            ("given", "Given", 95, "e"),
            ("payable", "Payable", 95, "e"),
            ("collected", "Collected", 95, "e"),
            ("balance", "Balance", 95, "e"),
            ("status", "Status", 85, "center"),
        ]:
            l_tree.heading(cid_c, text=label)
            l_tree.column(cid_c, width=w, anchor=anch)
        configure_treeview_status_tags(l_tree)
        for l in loans:
            tag = "completed" if l["loan_status"] == "Completed" else ("overdue" if l["due_status"] == "Overdue" else "even")
            l_tree.insert("", "end", values=(
                l["loan_number"], l["collection_frequency"], format_date(l["start_date"]), format_date(l["due_date"]),
                format_inr(int(l["given_paise"])), format_inr(int(l["payable_paise"])),
                format_inr(int(l["total_collected_paise"])), format_inr(int(l["balance_paise"])), l["loan_status"],
            ), tags=(tag,))
        l_tree.pack(fill="x", pady=(2, 8))

        # Collection History table
        ttk.Label(self.detail_frame, text=f"Complete Collection History ({len(history)} entries)", style="Subheading.TLabel").pack(anchor="w")
        h_wrap = ttk.Frame(self.detail_frame, style="White.TFrame")
        h_wrap.pack(fill="both", expand=True, pady=(2, 8))
        h_cols = ("sno", "date", "loan_no", "amount", "kind", "rev_status", "remarks")
        h_tree = ttk.Treeview(h_wrap, columns=h_cols, show="headings", height=7)
        for cid_c, label, w, anch in [
            ("sno", "S.No", 50, "center"),
            ("date", "Date", 95, "center"),
            ("loan_no", "Loan No", 85, "center"),
            ("amount", "Amount", 110, "e"),
            ("kind", "Entry Type", 90, "center"),
            ("rev_status", "Reversal Status", 115, "center"),
            ("remarks", "Remarks", 230, "w"),
        ]:
            h_tree.heading(cid_c, text=label)
            h_tree.column(cid_c, width=w, anchor=anch)
        configure_treeview_status_tags(h_tree)
        for idx, h in enumerate(history, start=1):
            rev_s = "Reversed" if h["reversed"] else ("Reversal Entry" if h["kind"] == "Reversal" else "Active")
            tag = "reversal" if h["kind"] == "Reversal" else ("reversed" if h["reversed"] else ("even" if idx % 2 == 0 else "odd"))
            h_tree.insert("", "end", values=(
                idx, format_date(h["collection_date"]), h["loan_number"],
                format_inr(int(h["amount_paise"])), h["kind"], rev_s, h["remarks"],
            ), tags=(tag,))
        vsb = ttk.Scrollbar(h_wrap, orient="vertical", command=h_tree.yview)
        h_tree.configure(yscrollcommand=vsb.set)
        h_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        sum_txt = (
            f"Total Given: {format_inr(summary['total_given_paise'])}   |   "
            f"Total Payable: {format_inr(summary['total_payable_paise'])}   |   "
            f"Total Collected: {format_inr(summary['total_collected_paise'])}   |   "
            f"Outstanding Balance: {format_inr(summary['outstanding_balance_paise'])}   |   "
            f"Entries: {summary['entry_count']}"
        )
        self.total_bar.config(text=sum_txt)
        self.total_bar.pack(fill="x", pady=(4, 0))

        # Build generic export spec for CSV / PDF fallback (XLSX uses dedicated 4-section exporter)
        col_defs = [
            {"id": "sno", "label": "S.No", "type": "int"},
            {"id": "date", "label": "Date", "type": "str"},
            {"id": "loan_no", "label": "Loan No", "type": "text"},
            {"id": "amount", "label": "Amount", "type": "money"},
            {"id": "kind", "label": "Entry Type", "type": "str"},
            {"id": "rev", "label": "Reversal Status", "type": "str"},
            {"id": "remarks", "label": "Remarks", "type": "str"},
        ]
        raw_rows = [
            [
                idx, format_date(h["collection_date"]), h["loan_number"], int(h["amount_paise"]),
                h["kind"], "Reversed" if h["reversed"] else ("Reversal Entry" if h["kind"] == "Reversal" else "Active"),
                h["remarks"],
            ]
            for idx, h in enumerate(history, start=1)
        ]
        self._last_export_spec = {
            "title": f"Customer Detailed Report - {cust['name']} ({cust['account_no']})",
            "subtitle": sum_txt,
            "columns": col_defs,
            "rows": raw_rows,
            "total_row": ["TOTAL", "", "", summary["total_collected_paise"], "", f"{summary['entry_count']} entries", ""],
        }

    def _export(self, fmt: str) -> None:
        if not self._last_export_spec and not self._last_detail_data and not self._last_matrix_data:
            messagebox.showinfo("Nothing to Export", "Run a report with data first before exporting.", parent=self)
            return

        ext_map = {"xlsx": ("Excel Workbook", "*.xlsx"), "csv": ("CSV File", "*.csv"), "pdf": ("PDF Document", "*.pdf")}
        label, pattern = ext_map[fmt]
        stem = (self._last_export_spec["title"] if self._last_export_spec else "Report").replace(" ", "_")
        chosen = filedialog.asksaveasfilename(
            parent=self,
            title=f"Export Report as {fmt.upper()}",
            initialfile=f"{stem}.{fmt}",
            defaultextension=f".{fmt}",
            filetypes=[(label, pattern)],
        )
        if not chosen:
            return

        try:
            if self._last_matrix_data is not None:
                if fmt == "xlsx":
                    path = export_customer_matrix_xlsx(self._last_matrix_data, output_path=chosen)
                elif fmt == "csv":
                    path = export_customer_matrix_csv(self._last_matrix_data, output_path=chosen)
                else:
                    path = export_customer_matrix_pdf(self._last_matrix_data, output_path=chosen)
            elif fmt == "xlsx" and self._last_detail_data is not None:
                path = export_customer_detailed_xlsx(self._last_detail_data, output_path=chosen)
            else:
                spec = self._last_export_spec
                assert spec is not None
                if fmt == "xlsx":
                    path = export_report_xlsx(
                        spec["title"], spec["columns"], spec["rows"],
                        total_row=spec.get("total_row"), subtitle=spec.get("subtitle", ""), output_path=chosen,
                    )
                elif fmt == "csv":
                    path = export_report_csv(
                        spec["title"], spec["columns"], spec["rows"],
                        total_row=spec.get("total_row"), subtitle=spec.get("subtitle", ""), output_path=chosen,
                    )
                else:
                    path = export_report_pdf(
                        spec["title"], spec["columns"], spec["rows"],
                        total_row=spec.get("total_row"), subtitle=spec.get("subtitle", ""), output_path=chosen,
                    )
            messagebox.showinfo("Export Complete", f"Report saved successfully to:\n{path}", parent=self)
        except Exception as exc:
            messagebox.showerror("Export Failed", f"Could not export report:\n{exc}", parent=self)
