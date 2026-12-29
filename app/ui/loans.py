"""Loans management screen with filters, search, due indicators, and loan history view."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from app.money import format_date, format_inr
from app.services import get_loan_summary, list_collections, list_loans
from app.ui.dialogs import LoanDialog
from app.ui.theme import COLORS, configure_treeview_status_tags


class LoansPage(ttk.Frame):
    """Manage Daily and Weekly loans with multiple loans per customer."""

    def __init__(self, parent: tk.Misc, on_data_changed: Callable[[], None] | None = None):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.on_data_changed = on_data_changed
        self.filter_var = tk.StringVar(value="All")
        self._build_ui()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Loans", style="Heading.TLabel").pack(side="left")
        ttk.Button(hdr, text="+ Add New Loan", style="Success.TButton", command=self._add_loan).pack(side="right")

        bar = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=10, pady=8
        )
        bar.pack(fill="x", pady=(0, 8))

        ttk.Label(bar, text="Filter:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        for f_name in ("All", "Active", "Completed", "Daily", "Weekly", "Overdue", "Due Soon"):
            ttk.Radiobutton(
                bar, text=f_name, variable=self.filter_var, value=f_name, command=self.refresh
            ).pack(side="left", padx=4)

        search_row = ttk.Frame(self, style="Plain.TFrame")
        search_row.pack(fill="x", pady=(0, 8))
        ttk.Label(search_row, text="Search:", style="TLabel").pack(side="left", padx=(0, 6))
        self.search_var = tk.StringVar()
        ttk.Entry(search_row, textvariable=self.search_var, width=32).pack(side="left", padx=(0, 6))
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ttk.Button(search_row, text="Clear", command=lambda: self.search_var.set("")).pack(side="left")
        self.count_lbl = ttk.Label(search_row, text="", style="Muted.TLabel")
        self.count_lbl.pack(side="right")

        table_card = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=6, pady=6
        )
        table_card.pack(fill="both", expand=True)

        cols = (
            "loan_no", "customer", "account_no", "freq", "given",
            "payable", "collected", "balance", "start_date", "due_date", "status", "due_status"
        )
        self.tree = ttk.Treeview(table_card, columns=cols, show="headings", selectmode="browse")
        spec = [
            ("loan_no", "Loan No", 90, "center"),
            ("customer", "Customer", 175, "w"),
            ("account_no", "Account No", 95, "w"),
            ("freq", "Frequency", 75, "center"),
            ("given", "Given", 95, "e"),
            ("payable", "Payable", 95, "e"),
            ("collected", "Collected", 95, "e"),
            ("balance", "Balance", 95, "e"),
            ("start_date", "Start Date", 90, "center"),
            ("due_date", "Due Date", 90, "center"),
            ("status", "Status", 85, "center"),
            ("due_status", "Due Status", 100, "center"),
        ]
        for cid, label, width, anchor in spec:
            self.tree.heading(cid, text=label)
            self.tree.column(cid, width=width, anchor=anchor)
        configure_treeview_status_tags(self.tree)

        vsb = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_card, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_card.rowconfigure(0, weight=1)
        table_card.columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda e: self._view_history())

        btns = ttk.Frame(self, style="Plain.TFrame")
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Edit Loan", command=self._edit_loan).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="View Loan History", style="Primary.TButton", command=self._view_history).pack(side="left")

    def _selected_loan_id(self) -> int | None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Loan", "Please select a loan from the list first.", parent=self)
            return None
        return int(sel[0])

    def refresh(self, *, select_id: int | None = None) -> None:
        rows = list_loans(status_filter=self.filter_var.get(), search=self.search_var.get())
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, r in enumerate(rows):
            ds = r["due_status"]
            if ds == "Completed":
                tag = "completed"
            elif ds == "Overdue":
                tag = "overdue"
            elif ds == "Due Today":
                tag = "due_today"
            elif ds == "Due Soon":
                tag = "due_soon"
            else:
                tag = "even" if idx % 2 == 0 else "odd"

            self.tree.insert(
                "",
                "end",
                iid=str(r["loan_id"]),
                values=(
                    r["loan_number"],
                    r["customer_name"],
                    r["account_no"],
                    r["collection_frequency"],
                    format_inr(int(r["given_paise"])),
                    format_inr(int(r["payable_paise"])),
                    format_inr(int(r["total_collected_paise"])),
                    format_inr(int(r["balance_paise"])),
                    format_date(r["start_date"]),
                    format_date(r["due_date"]),
                    r["loan_status"],
                    ds,
                ),
                tags=(tag,),
            )
        self.count_lbl.config(text=f"{len(rows)} loan(s)")
        if select_id is not None and self.tree.exists(str(select_id)):
            self.tree.selection_set(str(select_id))
            self.tree.see(str(select_id))

    def _add_loan(self) -> None:
        dlg = LoanDialog(self)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh(select_id=dlg.result["loan_id"])
            if self.on_data_changed:
                self.on_data_changed()

    def _edit_loan(self) -> None:
        lid = self._selected_loan_id()
        if lid is None:
            return
        loan = get_loan_summary(lid)
        if not loan:
            return
        dlg = LoanDialog(self, loan=loan)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh(select_id=lid)
            if self.on_data_changed:
                self.on_data_changed()

    def _view_history(self) -> None:
        lid = self._selected_loan_id()
        if lid is None:
            return
        loan = get_loan_summary(lid)
        if not loan:
            return
        history = list_collections(loan_id=lid)

        win = tk.Toplevel(self)
        win.title(f"Loan History — {loan['loan_number']} ({loan['customer_name']})")
        win.geometry("760x460")
        win.transient(self)

        f = ttk.Frame(win, padding=14, style="White.TFrame")
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"Loan {loan['loan_number']} — {loan['customer_name']} [A/c {loan['account_no']}]", style="Subheading.TLabel").pack(anchor="w")
        info = (
            f"Given: {format_inr(int(loan['given_paise']))}   |   Payable: {format_inr(int(loan['payable_paise']))}   |   "
            f"Collected: {format_inr(int(loan['total_collected_paise']))}   |   Balance: {format_inr(int(loan['balance_paise']))}   |   "
            f"Status: {loan['loan_status']}"
        )
        tk.Label(f, text=info, bg="#EFF6FF", fg=COLORS["primary"], padx=10, pady=8, relief="solid", borderwidth=1).pack(fill="x", pady=(6, 10))

        cols = ("date", "amount", "kind", "rev_status", "remarks")
        tree = ttk.Treeview(f, columns=cols, show="headings")
        for cid, lbl, w, anch in [
            ("date", "Date", 105, "center"),
            ("amount", "Amount", 115, "e"),
            ("kind", "Type", 90, "center"),
            ("rev_status", "Reversal Status", 115, "center"),
            ("remarks", "Remarks", 270, "w"),
        ]:
            tree.heading(cid, text=lbl)
            tree.column(cid, width=w, anchor=anch)
        configure_treeview_status_tags(tree)

        for idx, h in enumerate(history):
            rev_status = "Reversed" if h["reversed"] else ("Reversal Entry" if h["kind"] == "Reversal" else "Active")
            tag = "reversal" if h["kind"] == "Reversal" else ("reversed" if h["reversed"] else ("even" if idx % 2 == 0 else "odd"))
            tree.insert("", "end", values=(
                format_date(h["collection_date"]),
                format_inr(int(h["amount_paise"])),
                h["kind"],
                rev_status,
                h["remarks"],
            ), tags=(tag,))
        tree.pack(fill="both", expand=True)

        ttk.Button(f, text="Close", command=win.destroy).pack(anchor="e", pady=(10, 0))
