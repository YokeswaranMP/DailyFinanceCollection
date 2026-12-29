"""Dashboard screen with summary KPI cards, today's transactions, and quick entry button."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from app.money import format_date, format_inr
from app.services import get_dashboard_summary
from app.ui.theme import COLORS, configure_treeview_status_tags


class DashboardPage(ttk.Frame):
    """Primary landing screen showing business overview and today's collections."""

    def __init__(self, parent: tk.Misc, navigate_to: Callable[[str], None]):
        super().__init__(parent, style="Plain.TFrame", padding=16)
        self.navigate_to = navigate_to
        self.card_vars: dict[str, tk.StringVar] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        # Top header bar
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 12))

        left = ttk.Frame(hdr, style="Plain.TFrame")
        left.pack(side="left")
        ttk.Label(left, text="Dashboard", style="Heading.TLabel").pack(anchor="w")
        self.date_subtitle = ttk.Label(left, text="", style="Muted.TLabel")
        self.date_subtitle.pack(anchor="w")

        ttk.Button(
            hdr,
            text="OPEN DAY-END ENTRY SHEET  ▶",
            style="Success.TButton",
            command=lambda: self.navigate_to("sheet"),
        ).pack(side="right", padx=(8, 0))
        ttk.Button(hdr, text="Refresh", command=self.refresh).pack(side="right")

        # 8 Summary KPI Cards (2 rows x 4 columns)
        cards_grid = ttk.Frame(self, style="Plain.TFrame")
        cards_grid.pack(fill="x", pady=(0, 14))

        specs = [
            ("today_collection", "Today's Collection", COLORS["success"], "#F0FDF4"),
            ("today_entries", "Today's Entries", COLORS["primary"], "#EFF6FF"),
            ("total_given", "Total Given", COLORS["text"], "#FFFFFF"),
            ("total_collected", "Total Collected", COLORS["success"], "#FFFFFF"),
            ("outstanding", "Outstanding Balance", COLORS["danger"], "#FEF2F2"),
            ("active_loans", "Active Loans", COLORS["primary"], "#FFFFFF"),
            ("completed_loans", "Completed Loans", COLORS["completed_fg"], "#FFFFFF"),
            ("total_customers", "Total Customers", COLORS["text"], "#FFFFFF"),
        ]
        for idx, (key, label, accent, bg) in enumerate(specs):
            r, c = divmod(idx, 4)
            card = tk.Frame(
                cards_grid,
                bg=bg,
                highlightbackground=COLORS["card_border"],
                highlightthickness=1,
                padx=14,
                pady=12,
            )
            card.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)
            tk.Frame(card, bg=accent, height=4).pack(fill="x", pady=(0, 8))
            tk.Label(card, text=label, bg=bg, fg=COLORS["muted"], anchor="w").pack(fill="x")
            var = tk.StringVar(value="—")
            self.card_vars[key] = var
            tk.Label(
                card,
                textvariable=var,
                bg=bg,
                fg=accent,
                font=("DejaVu Sans", 16, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(4, 0))
            cards_grid.columnconfigure(c, weight=1, uniform="cards")

        # Today's Transactions List
        tx_card = tk.Frame(
            self,
            bg=COLORS["card_bg"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        tx_card.pack(fill="both", expand=True)

        tx_hdr = ttk.Frame(tx_card, style="White.TFrame")
        tx_hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(tx_hdr, text="Today's Collection Transactions", style="Subheading.TLabel").pack(side="left")
        self.tx_count_lbl = ttk.Label(tx_hdr, text="", style="CardMuted.TLabel")
        self.tx_count_lbl.pack(side="right")

        cols = ("date", "account_no", "customer_name", "loan_number", "amount", "kind", "remarks")
        tree_frame = ttk.Frame(tx_card, style="White.TFrame")
        tree_frame.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        headers = [
            ("date", "Date", 105, "center"),
            ("account_no", "Account No", 110, "w"),
            ("customer_name", "Customer Name", 220, "w"),
            ("loan_number", "Loan No", 105, "center"),
            ("amount", "Amount", 130, "e"),
            ("kind", "Type", 95, "center"),
            ("remarks", "Remarks", 220, "w"),
        ]
        for cid, label, width, anchor in headers:
            self.tree.heading(cid, text=label)
            self.tree.column(cid, width=width, anchor=anchor)

        configure_treeview_status_tags(self.tree)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.empty_lbl = ttk.Label(
            tx_card,
            text="No collections recorded yet today. Click 'OPEN DAY-END ENTRY SHEET' to start.",
            style="CardMuted.TLabel",
            anchor="center",
        )

    def refresh(self) -> None:
        summary = get_dashboard_summary()
        self.date_subtitle.config(text=f"Summary as of {format_date(summary['today_iso'])}")

        self.card_vars["today_collection"].set(format_inr(summary["today_collection_paise"]))
        self.card_vars["today_entries"].set(str(summary["today_entries_count"]))
        self.card_vars["total_given"].set(format_inr(summary["total_given_paise"]))
        self.card_vars["total_collected"].set(format_inr(summary["total_collected_paise"]))
        self.card_vars["outstanding"].set(format_inr(summary["outstanding_balance_paise"]))
        self.card_vars["active_loans"].set(str(summary["active_loans"]))
        self.card_vars["completed_loans"].set(str(summary["completed_loans"]))
        self.card_vars["total_customers"].set(str(summary["total_customers"]))

        for item in self.tree.get_children():
            self.tree.delete(item)

        txs = summary["today_transactions"]
        self.tx_count_lbl.config(text=f"{len(txs)} transaction(s)")
        if not txs:
            self.empty_lbl.pack(fill="x", pady=(6, 2))
        else:
            self.empty_lbl.pack_forget()
            for idx, tx in enumerate(txs):
                tag = "even" if idx % 2 == 0 else "odd"
                if tx["kind"] == "Reversal":
                    tag = "reversal"
                elif tx["reversed"]:
                    tag = "reversed"
                self.tree.insert(
                    "",
                    "end",
                    values=(
                        format_date(tx["collection_date"]),
                        tx["account_no"],
                        tx["customer_name"],
                        tx["loan_number"],
                        format_inr(int(tx["amount_paise"])),
                        tx["kind"],
                        tx["remarks"],
                    ),
                    tags=(tag,),
                )
