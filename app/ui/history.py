"""Collection History screen with date filters, search, and reversal workflow."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from app.money import date_range_for_preset, format_date, format_inr, parse_date, today_iso
from app.services import list_collections, reverse_collection
from app.ui.dialogs import DatePickerDialog, ReversalDialog
from app.ui.theme import COLORS, configure_treeview_status_tags
from app.validators import DuplicateEntryError, ValidationError


class HistoryPage(ttk.Frame):
    """View all saved collection payments & reversals and reverse entries safely."""

    def __init__(self, parent: tk.Misc, on_data_changed: Callable[[], None] | None = None):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.on_data_changed = on_data_changed
        self.preset_var = tk.StringVar(value="This Month")
        self._row_map: dict[str, dict[str, Any]] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Collection History", style="Heading.TLabel").pack(side="left")
        ttk.Button(hdr, text="Reverse Selected Collection", style="Danger.TButton", command=self._reverse_selected).pack(side="right")

        bar = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=10, pady=8
        )
        bar.pack(fill="x", pady=(0, 6))

        ttk.Label(bar, text="Period:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        for p in ("Today", "Yesterday", "This Week", "This Month", "Last Month", "Custom Range", "All"):
            ttk.Radiobutton(
                bar, text=p, variable=self.preset_var, value=p, command=self._on_preset_change
            ).pack(side="left", padx=4)

        self.custom_frame = ttk.Frame(self, style="Plain.TFrame")
        self.from_var = tk.StringVar(value=format_date(today_iso()))
        self.to_var = tk.StringVar(value=format_date(today_iso()))
        ttk.Label(self.custom_frame, text="From:").pack(side="left")
        ttk.Entry(self.custom_frame, textvariable=self.from_var, width=13).pack(side="left", padx=4)
        ttk.Button(self.custom_frame, text="📅", width=3, command=lambda: self._pick(self.from_var)).pack(side="left")
        ttk.Label(self.custom_frame, text="  To:").pack(side="left")
        ttk.Entry(self.custom_frame, textvariable=self.to_var, width=13).pack(side="left", padx=4)
        ttk.Button(self.custom_frame, text="📅", width=3, command=lambda: self._pick(self.to_var)).pack(side="left")
        ttk.Button(self.custom_frame, text="Apply", command=self.refresh).pack(side="left", padx=(8, 0))

        self.search_row = ttk.Frame(self, style="Plain.TFrame")
        self.search_row.pack(fill="x", pady=(0, 6))
        ttk.Label(self.search_row, text="Search:").pack(side="left", padx=(0, 6))
        self.search_var = tk.StringVar()
        ttk.Entry(self.search_row, textvariable=self.search_var, width=32).pack(side="left", padx=(0, 6))
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ttk.Button(self.search_row, text="Clear", command=lambda: self.search_var.set("")).pack(side="left")

        tk.Label(self.search_row, text=" Original Reversed = Grey ", bg="#F3F4F6", fg="#6B7280", relief="solid", borderwidth=1).pack(side="right", padx=3)
        tk.Label(self.search_row, text=" Reversal Entry = Red ", bg="#FEE2E2", fg="#B91C1C", relief="solid", borderwidth=1).pack(side="right", padx=3)

        table_card = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=6, pady=6
        )
        table_card.pack(fill="both", expand=True)

        cols = ("date", "account_no", "customer", "loan_no", "amount", "kind", "rev_status", "remarks")
        self.tree = ttk.Treeview(table_card, columns=cols, show="headings", selectmode="browse")
        for cid, label, width, anch in [
            ("date", "Date", 100, "center"),
            ("account_no", "Account No", 100, "w"),
            ("customer", "Customer", 185, "w"),
            ("loan_no", "Loan No", 95, "center"),
            ("amount", "Amount", 115, "e"),
            ("kind", "Entry Type", 90, "center"),
            ("rev_status", "Reversal Status", 115, "center"),
            ("remarks", "Remarks", 230, "w"),
        ]:
            self.tree.heading(cid, text=label)
            self.tree.column(cid, width=width, anchor=anch)
        configure_treeview_status_tags(self.tree)

        vsb = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_card, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_card.rowconfigure(0, weight=1)
        table_card.columnconfigure(0, weight=1)

        footer = ttk.Frame(self, style="Plain.TFrame")
        footer.pack(fill="x", pady=(8, 0))
        self.summary_lbl = ttk.Label(footer, text="", style="TLabel")
        self.summary_lbl.pack(side="left")

    def _on_preset_change(self) -> None:
        if self.preset_var.get() == "Custom Range":
            self.custom_frame.pack(fill="x", pady=(0, 6), before=self.search_row)
        else:
            self.custom_frame.pack_forget()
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

    def _get_bounds(self) -> tuple[str | None, str | None]:
        preset = self.preset_var.get()
        if preset == "Custom Range":
            try:
                f_iso = parse_date(self.from_var.get())
                t_iso = parse_date(self.to_var.get())
                return f_iso, t_iso
            except ValueError as exc:
                messagebox.showwarning("Invalid Date Range", str(exc), parent=self)
                return None, None
        return date_range_for_preset(preset)

    def refresh(self) -> None:
        d_from, d_to = self._get_bounds()
        rows = list_collections(date_from=d_from, date_to=d_to, search=self.search_var.get())
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._row_map = {}

        net_total = 0
        for idx, r in enumerate(rows):
            iid = str(r["id"])
            self._row_map[iid] = r
            net_total += int(r["amount_paise"])
            if r["kind"] == "Reversal":
                rev_status = "Reversal Entry"
                tag = "reversal"
            elif r["reversed"]:
                rev_status = "Reversed"
                tag = "reversed"
            else:
                rev_status = "Active"
                tag = "even" if idx % 2 == 0 else "odd"

            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    format_date(r["collection_date"]),
                    r["account_no"],
                    r["customer_name"],
                    r["loan_number"],
                    format_inr(int(r["amount_paise"])),
                    r["kind"],
                    rev_status,
                    r["remarks"],
                ),
                tags=(tag,),
            )

        self.summary_lbl.config(
            text=f"Showing {len(rows)} entry/entries   |   Net Total: {format_inr(net_total)}"
        )

    def _reverse_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Entry", "Please select a collection entry to reverse.", parent=self)
            return
        entry = self._row_map.get(sel[0])
        if not entry:
            return
        if entry["kind"] != "Payment":
            messagebox.showwarning("Cannot Reverse", "A reversal entry cannot be reversed.", parent=self)
            return
        if entry["reversed"]:
            messagebox.showwarning("Already Reversed", "This collection entry has already been reversed.", parent=self)
            return

        dlg = ReversalDialog(self, entry)
        self.wait_window(dlg)
        if not dlg.result:
            return

        try:
            res = reverse_collection(int(entry["id"]), dlg.result)
            self.refresh()
            if self.on_data_changed:
                self.on_data_changed()
            messagebox.showinfo(
                "Collection Reversed",
                f"Reversal entry created for {format_inr(res['amount_paise'])} on {format_date(res['collection_date'])}.\n"
                f"Updated Loan Balance: {format_inr(res['balance_paise'])} (Status: {res['loan_status']}).",
                parent=self,
            )
        except (ValidationError, DuplicateEntryError) as exc:
            messagebox.showwarning("Reversal Failed", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("Error", f"Could not reverse collection:\n{exc}", parent=self)
