"""Customers management screen with route ordering, archiving, and safe deletion."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from app.money import format_date, format_inr
from app.services import (
    archive_customer,
    can_delete_customer,
    delete_customer,
    get_customer,
    list_customers,
    list_loans,
    move_customer_down,
    move_customer_up,
    set_position,
    unarchive_customer,
)
from app.ui.dialogs import CustomerDialog, LoanDialog, MovePositionDialog
from app.ui.theme import COLORS, configure_treeview_status_tags
from app.validators import ValidationError


class CustomersPage(ttk.Frame):
    """Manage customers in physical route order."""

    def __init__(self, parent: tk.Misc, on_data_changed: Callable[[], None] | None = None):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.on_data_changed = on_data_changed
        self.show_archived_var = tk.BooleanVar(value=True)
        self._build_ui()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Customers", style="Heading.TLabel").pack(side="left")
        ttk.Button(
            hdr, text="+ Add New Customer", style="Success.TButton", command=self._add_customer
        ).pack(side="right")

        # Search & filter bar
        bar = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=10, pady=8
        )
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="Search:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.search_var = tk.StringVar()
        ttk.Entry(bar, textvariable=self.search_var, width=34).pack(side="left", padx=(0, 6))
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ttk.Button(bar, text="Clear", command=lambda: self.search_var.set("")).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(
            bar, text="Show Archived Customers", variable=self.show_archived_var, command=self.refresh
        ).pack(side="left")
        self.count_lbl = ttk.Label(bar, text="", style="CardMuted.TLabel")
        self.count_lbl.pack(side="right")

        # Table
        table_card = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=6, pady=6
        )
        table_card.pack(fill="both", expand=True)

        cols = ("route", "account_no", "name", "business", "place", "active_loans", "given", "collected", "balance", "status")
        self.tree = ttk.Treeview(table_card, columns=cols, show="headings", selectmode="browse")
        spec = [
            ("route", "S.No", 55, "center"),
            ("account_no", "Account No", 105, "w"),
            ("name", "Name", 190, "w"),
            ("business", "Business", 130, "w"),
            ("place", "Place", 125, "w"),
            ("active_loans", "Active Loans", 95, "center"),
            ("given", "Total Given", 110, "e"),
            ("collected", "Total Collected", 115, "e"),
            ("balance", "Outstanding", 115, "e"),
            ("status", "Status", 85, "center"),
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
        self.tree.bind("<Double-1>", lambda e: self._view_profile())

        # Action button bar
        btns = ttk.Frame(self, style="Plain.TFrame")
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Edit", command=self._edit_customer).pack(side="left", padx=(0, 5))
        ttk.Button(btns, text="View Profile", command=self._view_profile).pack(side="left", padx=(0, 5))
        ttk.Button(btns, text="Add Loan", style="Primary.TButton", command=self._add_loan).pack(side="left", padx=(0, 12))

        ttk.Button(btns, text="▲ Up", command=self._move_up).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="▼ Down", command=self._move_down).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="Move to No.", command=self._move_to).pack(side="left", padx=(0, 12))

        ttk.Button(btns, text="Delete Customer", style="Danger.TButton", command=self._delete_customer).pack(side="right")
        ttk.Button(btns, text="Archive / Restore", command=self._toggle_archive).pack(side="right", padx=(0, 6))

    def _selected_id(self) -> int | None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Customer", "Please select a customer from the list first.", parent=self)
            return None
        return int(sel[0])

    def refresh(self, *, select_id: int | None = None) -> None:
        rows = list_customers(
            include_archived=self.show_archived_var.get(),
            search=self.search_var.get(),
        )
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, r in enumerate(rows):
            tag = "completed" if r["status"] == "Archived" else ("even" if idx % 2 == 0 else "odd")
            self.tree.insert(
                "",
                "end",
                iid=str(r["id"]),
                values=(
                    r["route_order"],
                    r["account_no"],
                    r["name"],
                    r["business"],
                    r["place"],
                    r["active_loans"],
                    format_inr(int(r["total_given_paise"])),
                    format_inr(int(r["total_collected_paise"])),
                    format_inr(int(r["outstanding_balance_paise"])),
                    r["status"],
                ),
                tags=(tag,),
            )
        self.count_lbl.config(text=f"{len(rows)} customer(s)")
        if select_id is not None and self.tree.exists(str(select_id)):
            self.tree.selection_set(str(select_id))
            self.tree.see(str(select_id))

    def _notify_change(self) -> None:
        if self.on_data_changed:
            self.on_data_changed()

    def _add_customer(self) -> None:
        dlg = CustomerDialog(self)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh(select_id=dlg.result["id"])
            self._notify_change()

    def _edit_customer(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        if not cust:
            return
        dlg = CustomerDialog(self, customer=cust)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh(select_id=cid)
            self._notify_change()

    def _view_profile(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        if not cust:
            return
        loans = list_loans(customer_id=cid)

        win = tk.Toplevel(self)
        win.title(f"Customer Profile — {cust['name']}")
        win.geometry("760x480")
        win.transient(self)

        outer = ttk.Frame(win, padding=14, style="White.TFrame")
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text=f"{cust['route_order']}. {cust['name']}  [A/c {cust['account_no']}]", style="Subheading.TLabel").pack(anchor="w")
        details = (
            f"Business: {cust['business'] or '—'}    |    Place: {cust['place'] or '—'}    |    "
            f"Phone: {cust['phone'] or '—'}    |    Status: {cust['status']}\n"
            f"Added: {format_date(cust['created_at'][:10])}    |    Notes: {cust['notes'] or '—'}"
        )
        ttk.Label(outer, text=details, style="CardMuted.TLabel").pack(anchor="w", pady=(4, 10))

        summary_txt = (
            f"Total Given: {format_inr(int(cust['total_given_paise']))}   |   "
            f"Total Payable: {format_inr(int(cust['total_payable_paise']))}   |   "
            f"Collected: {format_inr(int(cust['total_collected_paise']))}   |   "
            f"Balance: {format_inr(int(cust['outstanding_balance_paise']))}"
        )
        tk.Label(outer, text=summary_txt, bg="#EFF6FF", fg=COLORS["primary"], padx=10, pady=8, relief="solid", borderwidth=1).pack(fill="x", pady=(0, 10))

        ttk.Label(outer, text=f"Loans ({len(loans)})", style="Subheading.TLabel").pack(anchor="w", pady=(0, 4))
        cols = ("loan_no", "freq", "given", "payable", "collected", "balance", "due", "status")
        tree = ttk.Treeview(outer, columns=cols, show="headings", height=9)
        for cid_col, lbl, w, anch in [
            ("loan_no", "Loan No", 95, "center"),
            ("freq", "Frequency", 80, "center"),
            ("given", "Given", 95, "e"),
            ("payable", "Payable", 95, "e"),
            ("collected", "Collected", 95, "e"),
            ("balance", "Balance", 95, "e"),
            ("due", "Due Date", 95, "center"),
            ("status", "Status", 90, "center"),
        ]:
            tree.heading(cid_col, text=lbl)
            tree.column(cid_col, width=w, anchor=anch)
        configure_treeview_status_tags(tree)
        for l in loans:
            tag = "completed" if l["loan_status"] == "Completed" else ("overdue" if l["due_status"] == "Overdue" else "even")
            tree.insert("", "end", values=(
                l["loan_number"], l["collection_frequency"],
                format_inr(int(l["given_paise"])), format_inr(int(l["payable_paise"])),
                format_inr(int(l["total_collected_paise"])), format_inr(int(l["balance_paise"])),
                format_date(l["due_date"]), l["loan_status"],
            ), tags=(tag,))
        tree.pack(fill="both", expand=True)

        ttk.Button(outer, text="Close", command=win.destroy).pack(anchor="e", pady=(10, 0))

    def _add_loan(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        if not cust:
            return
        if cust["status"] != "Active":
            messagebox.showwarning("Archived Customer", "Restore this customer before adding a new loan.", parent=self)
            return
        dlg = LoanDialog(self, preset_customer_id=cid)
        self.wait_window(dlg)
        if dlg.result:
            self.refresh(select_id=cid)
            self._notify_change()

    def _move_up(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        move_customer_up(cid)
        self.refresh(select_id=cid)
        self._notify_change()

    def _move_down(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        move_customer_down(cid)
        self.refresh(select_id=cid)
        self._notify_change()

    def _move_to(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        all_custs = list_customers(include_archived=True)
        if not cust or not all_custs:
            return
        dlg = MovePositionDialog(self, cust["name"], int(cust["route_order"]), len(all_custs))
        self.wait_window(dlg)
        if dlg.result is not None:
            set_position(cid, dlg.result)
            self.refresh(select_id=cid)
            self._notify_change()

    def _toggle_archive(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        if not cust:
            return
        if cust["status"] == "Active":
            if messagebox.askyesno(
                "Archive Customer",
                f"Archive '{cust['name']}'?\n\n"
                "They will be hidden from the active collection sheet, "
                "but all loan and collection records will be preserved for reports.",
                parent=self,
            ):
                archive_customer(cid)
                self.refresh()
                self._notify_change()
        else:
            if messagebox.askyesno("Restore Customer", f"Restore '{cust['name']}' back to Active?", parent=self):
                unarchive_customer(cid)
                self.refresh(select_id=cid)
                self._notify_change()

    def _delete_customer(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        cust = get_customer(cid)
        if not cust:
            return
        can_del, reason = can_delete_customer(cid)
        if not can_del:
            if messagebox.askyesno(
                "Cannot Delete — Archive Instead?",
                f"{reason}\n\nFinancial records must never be destroyed.\n"
                f"Would you like to Archive '{cust['name']}' instead?",
                parent=self,
            ):
                archive_customer(cid)
                self.refresh()
                self._notify_change()
            return
        if messagebox.askyesno(
            "Confirm Permanent Delete",
            f"Customer '{cust['name']}' has no loans or collection records.\n"
            "Are you sure you want to permanently delete this customer?",
            parent=self,
        ):
            try:
                delete_customer(cid)
                self.refresh()
                self._notify_change()
            except ValidationError as exc:
                messagebox.showwarning("Cannot Delete", str(exc), parent=self)
