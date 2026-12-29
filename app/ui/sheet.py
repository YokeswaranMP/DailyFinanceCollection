"""Day-End Entry Sheet — fast Treeview-based daily collection entry screen."""

from __future__ import annotations

import datetime as dt
import tkinter as tk
import uuid
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from app.exporter import export_collection_template
from app.money import (
    format_date,
    format_inr,
    iso_to_date,
    parse_date,
    parse_rupees,
    today_iso,
)
from app.services import (
    get_day_end_sheet_rows,
    get_sheet_columns,
    reset_sheet_columns,
    save_collection_batch,
    save_sheet_columns,
)
from app.ui.dialogs import (
    DatePickerDialog,
    ManageColumnsDialog,
    PinPromptDialog,
    TemplateExportDialog,
)
from app.ui.theme import COLORS, configure_treeview_status_tags
from app.validators import BatchValidationError, OverpaymentError, ValidationError

_RIGHT_ALIGN_COLS = {"loan_total", "loan_balance", "today_collection", "amount_received"}
_CENTER_ALIGN_COLS = {"sno", "due_date", "due_status", "loan_number", "frequency"}


class DayEndSheetPage(ttk.Frame):
    """Unified Day-End Entry Sheet using native ttk.Treeview + inline Entry overlay.

    This guarantees millisecond rendering even with 500+ loans and exact
    pixel alignment between header columns and data rows.
    """

    def __init__(self, parent: tk.Misc, on_data_changed: Callable[[], None] | None = None):
        super().__init__(parent, style="Plain.TFrame", padding=12)
        self.on_data_changed = on_data_changed
        self.selected_date_iso = today_iso()
        self.columns = get_sheet_columns()
        self.all_rows: list[dict[str, Any]] = []
        self.visible_rows: list[dict[str, Any]] = []
        self._row_by_loan: dict[int, dict[str, Any]] = {}
        self.total_saved_paise = 0

        # Persistent draft input state keyed by loan_id (survives search/column changes/refresh!)
        self.entered_amounts: dict[int, str] = {}
        self.entered_remarks: dict[int, str] = {}
        self.pending_tokens: dict[int, str] = {}

        # Inline overlay editor state
        self._editor: tk.Entry | None = None
        self._editing_loan_id: int | None = None
        self._editing_col_id: str | None = None
        self._visible_col_ids: list[str] = []
        self._search_after_id: str | None = None
        self._suppress_trace = False

        self._build_ui()

    def _build_ui(self) -> None:
        # Row 1: Title + primary action buttons
        top = ttk.Frame(self, style="Plain.TFrame")
        top.pack(fill="x", pady=(0, 8))

        ttk.Label(top, text="Day-End Entry Sheet", style="Heading.TLabel").pack(side="left")

        ttk.Button(
            top,
            text="Manage Columns",
            command=self._open_manage_columns,
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            top,
            text="Download Template (Excel)",
            style="Primary.TButton",
            command=self._open_template_export,
        ).pack(side="right", padx=(6, 0))

        # Row 2: Date selector + Search
        bar = tk.Frame(
            self,
            bg=COLORS["card_bg"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        bar.pack(fill="x", pady=(0, 6))

        ttk.Label(bar, text="Collection Date:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="◀", width=3, command=lambda: self._shift_date(-1)).pack(side="left")
        self.date_var = tk.StringVar(value=format_date(self.selected_date_iso))
        date_entry = ttk.Entry(bar, textvariable=self.date_var, width=13, justify="center")
        date_entry.pack(side="left", padx=4)
        date_entry.bind("<Return>", lambda e: self._apply_typed_date())
        date_entry.bind("<FocusOut>", lambda e: self._apply_typed_date(silent=True))
        ttk.Button(bar, text="📅", width=3, command=self._pick_date).pack(side="left")
        ttk.Button(bar, text="▶", width=3, command=lambda: self._shift_date(1)).pack(side="left", padx=(4, 6))
        ttk.Button(bar, text="Today", command=self._go_today).pack(side="left", padx=(0, 14))

        ttk.Label(bar, text="Find:", style="Card.TLabel").pack(side="left", padx=(4, 4))
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(bar, textvariable=self.search_var, width=26)
        search_entry.pack(side="left", padx=(0, 4))
        self.search_var.trace_add("write", lambda *_: self._schedule_filter())
        ttk.Button(bar, text="Clear", command=lambda: self.search_var.set("")).pack(side="left")

        # Status legend
        legend = ttk.Frame(self, style="Plain.TFrame")
        legend.pack(fill="x", pady=(0, 6))
        ttk.Label(legend, text="Status Legend:", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        for label, bg, fg in [
            ("Normal (>7 days)", COLORS["card_bg"], COLORS["text"]),
            ("Due Soon (1–7 days)", COLORS["warning_bg"], COLORS["warning_fg"]),
            ("Due Today", COLORS["due_today_bg"], COLORS["due_today_fg"]),
            ("Overdue", COLORS["danger_bg"], COLORS["danger_fg"]),
            ("Completed", COLORS["completed_bg"], COLORS["completed_fg"]),
        ]:
            tk.Label(
                legend,
                text=f" {label} ",
                bg=bg,
                fg=fg,
                relief="solid",
                borderwidth=1,
                font=("DejaVu Sans", 8, "bold"),
            ).pack(side="left", padx=3)

        ttk.Label(
            legend,
            text="Click any row to type Amount  •  Enter / ↓ next  •  ↑ prev  •  Tab Remarks",
            style="Muted.TLabel",
        ).pack(side="right")

        # Row 3: Native ttk.Treeview table (guaranteed header-to-column alignment)
        table_outer = tk.Frame(
            self,
            bg=COLORS["card_bg"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
        )
        table_outer.pack(fill="both", expand=True)
        table_outer.rowconfigure(0, weight=1)
        table_outer.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(table_outer, show="headings", selectmode="browse")
        configure_treeview_status_tags(self.tree)
        self.tree.tag_configure("invalid_input", background="#FEE2E2", foreground="#991B1B")

        vsb = ttk.Scrollbar(table_outer, orient="vertical", command=self._on_yscroll)
        hsb = ttk.Scrollbar(table_outer, orient="horizontal", command=self._on_xscroll)
        self.tree.configure(yscrollcommand=lambda *a: self._sync_vsb(vsb, *a), xscrollcommand=lambda *a: self._sync_hsb(hsb, *a))

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        # Interactions
        self.tree.bind("<Button-1>", self._on_tree_click, add="+")
        self.tree.bind("<Double-1>", self._on_tree_click, add="+")
        self.tree.bind("<ButtonRelease-1>", self._on_tree_release, add="+")
        self.tree.bind("<Return>", self._on_tree_return)
        self.tree.bind("<Configure>", lambda e: self._reposition_editor())
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Button-4>", lambda e: self._hide_editor_keep_draft(), add="+")
        self.tree.bind("<Button-5>", lambda e: self._hide_editor_keep_draft(), add="+")
        self.tree.bind("<MouseWheel>", lambda e: self._hide_editor_keep_draft(), add="+")

        # Empty message overlay (only shown when no rows match)
        self.empty_lbl = ttk.Label(
            table_outer,
            text="",
            style="CardMuted.TLabel",
            anchor="center",
        )

        # Row 4: Selected row helper strip (makes active customer unmistakable)
        self.selected_lbl = tk.Label(
            self,
            text="Select a row and start typing to enter an amount.",
            bg="#EFF6FF",
            fg=COLORS["primary"],
            font=("DejaVu Sans", 9, "bold"),
            anchor="w",
            padx=10,
            pady=4,
            relief="solid",
            borderwidth=1,
        )
        self.selected_lbl.pack(fill="x", pady=(6, 0))

        # Row 5: Live Totals & SAVE ALL Footer Bar
        totals_bar = tk.Frame(
            self,
            bg=COLORS["card_bg"],
            highlightbackground=COLORS["card_border"],
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        totals_bar.pack(fill="x", pady=(6, 0))

        self.lbl_count = tk.Label(
            totals_bar, text="Entries: 0", bg=COLORS["card_bg"], fg=COLORS["text"], font=("DejaVu Sans", 11, "bold")
        )
        self.lbl_count.pack(side="left", padx=(0, 20))

        self.lbl_entering = tk.Label(
            totals_bar, text="Entering Now: ₹0", bg=COLORS["card_bg"], fg=COLORS["primary"], font=("DejaVu Sans", 12, "bold")
        )
        self.lbl_entering.pack(side="left", padx=(0, 20))

        self.lbl_saved = tk.Label(
            totals_bar, text="Already Saved: ₹0", bg=COLORS["card_bg"], fg=COLORS["success"], font=("DejaVu Sans", 11, "bold")
        )
        self.lbl_saved.pack(side="left")

        self.btn_save = ttk.Button(
            totals_bar,
            text="SAVE ALL",
            style="Success.TButton",
            command=self._save_all,
        )
        self.btn_save.pack(side="right")

        ttk.Button(
            totals_bar,
            text="Clear Typed",
            command=self._clear_typed_confirm,
        ).pack(side="right", padx=(0, 10))

        # Inline error banner (hidden unless validation fails)
        self.error_banner = tk.Label(
            self, text="", bg=COLORS["danger_bg"], fg=COLORS["danger_fg"],
            anchor="w", justify="left", padx=10, pady=6, wraplength=1000
        )

    # ------------------------------------------------------------------
    # Scroll synchronization (keeps overlay aligned or hidden safely)
    # ------------------------------------------------------------------

    def _on_yscroll(self, *args) -> None:
        self._commit_editor()
        self._destroy_editor()
        self.tree.yview(*args)

    def _on_xscroll(self, *args) -> None:
        self._commit_editor()
        self._destroy_editor()
        self.tree.xview(*args)

    def _sync_vsb(self, vsb: ttk.Scrollbar, *args) -> None:
        vsb.set(*args)
        if self._editor is not None:
            self._reposition_editor()

    def _sync_hsb(self, hsb: ttk.Scrollbar, *args) -> None:
        hsb.set(*args)
        if self._editor is not None:
            self._reposition_editor()

    def _hide_editor_keep_draft(self) -> None:
        if self._editor is not None:
            self._commit_editor()
            self._destroy_editor()

    # ------------------------------------------------------------------
    # Debounced Search
    # ------------------------------------------------------------------

    def _schedule_filter(self) -> None:
        if self._search_after_id:
            try:
                self.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.after(80, self._apply_filter_and_render)

    # ------------------------------------------------------------------
    # Date Navigation
    # ------------------------------------------------------------------

    def _apply_typed_date(self, *, silent: bool = False) -> None:
        raw = self.date_var.get().strip()
        try:
            iso = parse_date(raw)
        except ValueError as exc:
            if not silent:
                messagebox.showwarning("Invalid Date", str(exc), parent=self)
            self.date_var.set(format_date(self.selected_date_iso))
            return
        if iso > today_iso():
            if not silent:
                messagebox.showwarning(
                    "Future Date Not Allowed",
                    f"Collection date cannot be in the future. Today is {format_date(today_iso())}.",
                    parent=self,
                )
            self.date_var.set(format_date(self.selected_date_iso))
            return
        if iso != self.selected_date_iso:
            self.selected_date_iso = iso
            self.date_var.set(format_date(iso))
            self.refresh()

    def _pick_date(self) -> None:
        dlg = DatePickerDialog(self, self.selected_date_iso, allow_future=False)
        self.wait_window(dlg)
        if dlg.result:
            self.selected_date_iso = dlg.result
            self.date_var.set(format_date(dlg.result))
            self.refresh()

    def _shift_date(self, days: int) -> None:
        new_dt = iso_to_date(self.selected_date_iso) + dt.timedelta(days=days)
        new_iso = new_dt.isoformat()
        if new_iso > today_iso():
            messagebox.showinfo(
                "Future Date Not Allowed",
                "Cannot move past today's date for daily collections.",
                parent=self,
            )
            return
        self.selected_date_iso = new_iso
        self.date_var.set(format_date(new_iso))
        self.refresh()

    def _go_today(self) -> None:
        self.selected_date_iso = today_iso()
        self.date_var.set(format_date(self.selected_date_iso))
        self.refresh()

    # ------------------------------------------------------------------
    # Refresh & Render (Ultra-fast single Treeview)
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Reload active loans and saved amounts while keeping any typed drafts."""
        self._commit_editor()
        self._destroy_editor()
        self.columns = get_sheet_columns()
        self.all_rows, self.total_saved_paise = get_day_end_sheet_rows(self.selected_date_iso)
        self._row_by_loan = {int(r["loan_id"]): r for r in self.all_rows}
        self._apply_filter_and_render()

    def _apply_filter_and_render(self) -> None:
        self._search_after_id = None
        self._commit_editor()
        self._destroy_editor()

        needle = self.search_var.get().strip().lower()
        if not needle:
            self.visible_rows = list(self.all_rows)
        else:
            self.visible_rows = [
                r for r in self.all_rows
                if any(
                    needle in str(r.get(k) or "").lower()
                    for k in ("account_no", "customer_name", "business", "place", "loan_number")
                )
            ]
        self._render_table()
        self._update_live_totals()

    def _configure_columns(self) -> None:
        visible_cols = [c for c in self.columns if c.get("visible", True)]
        col_ids = [c["id"] for c in visible_cols]
        if col_ids != self._visible_col_ids:
            self._visible_col_ids = col_ids
            self.tree["columns"] = col_ids
        for c in visible_cols:
            cid = c["id"]
            w_px = max(45, int(c.get("width", 110)))
            anchor = "e" if cid in _RIGHT_ALIGN_COLS else ("center" if cid in _CENTER_ALIGN_COLS else "w")
            self.tree.heading(cid, text=c["label"], anchor="center")
            self.tree.column(cid, width=w_px, minwidth=45, anchor=anchor, stretch=False)

    def _render_table(self) -> None:
        self._configure_columns()
        # Clear existing items in one fast C call
        children = self.tree.get_children()
        if children:
            self.tree.delete(*children)

        if not self._visible_col_ids:
            return

        if not self.visible_rows:
            msg = (
                "No active loans match your search."
                if self.all_rows
                else "No active loans found. Add a customer and loan first."
            )
            self.empty_lbl.config(text=msg)
            self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
            return
        self.empty_lbl.place_forget()

        for idx, row in enumerate(self.visible_rows):
            loan_id = int(row["loan_id"])
            values = [self._cell_text(cid, row) for cid in self._visible_col_ids]
            tag = self._row_tag(row, idx)
            self.tree.insert("", "end", iid=str(loan_id), values=values, tags=(tag,))

    def _row_tag(self, row: dict[str, Any], idx: int = 0) -> str:
        loan_id = int(row["loan_id"])
        typed = self.entered_amounts.get(loan_id, "").strip()
        if typed:
            try:
                parse_rupees(typed, allow_zero=False)
            except ValueError:
                return "invalid_input"
        due_status = row["due_status"]
        if due_status == "Overdue":
            return "overdue"
        if due_status == "Due Today":
            return "due_today"
        if due_status == "Due Soon":
            return "due_soon"
        if due_status == "Completed":
            return "completed"
        return "even" if idx % 2 == 0 else "odd"

    def _cell_text(self, cid: str, row: dict[str, Any]) -> str:
        loan_id = int(row["loan_id"])
        if cid == "sno":
            return str(row["sno"])
        if cid == "account_no":
            return str(row.get("account_no", ""))
        if cid == "customer_name":
            return str(row.get("customer_name", ""))
        if cid == "place":
            return str(row.get("place", ""))
        if cid == "business":
            return str(row.get("business", ""))
        if cid == "loan_total":
            return format_inr(int(row["loan_total_paise"]))
        if cid == "due_date":
            return format_date(row["due_date"])
        if cid == "due_status":
            status = row["due_status"]
            rem = row.get("days_remaining")
            if status == "Overdue" and rem is not None:
                return f"Overdue ({abs(rem)}d)"
            if status == "Due Soon" and rem is not None:
                return f"Due Soon ({rem}d)"
            return status
        if cid == "loan_balance":
            return format_inr(int(row["loan_balance_paise"]))
        if cid == "today_collection":
            amt = int(row.get("today_collection_paise", 0))
            return format_inr(amt) if amt != 0 else "—"
        if cid == "amount_received":
            raw = self.entered_amounts.get(loan_id, "").strip()
            if not raw:
                return ""
            try:
                return format_inr(parse_rupees(raw, allow_zero=False))
            except ValueError:
                return f"⚠ {raw}"
        if cid == "remarks":
            return self.entered_remarks.get(loan_id, "")
        if cid == "loan_number":
            return str(row.get("loan_number", ""))
        if cid == "frequency":
            return str(row.get("frequency", ""))
        if cid == "phone":
            return str(row.get("phone", ""))
        return ""

    # ------------------------------------------------------------------
    # Inline Cell Editor Overlay (Fast, keyboard-friendly, zero drift)
    # ------------------------------------------------------------------

    def _on_tree_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            self.selected_lbl.config(text="Select a row and start typing to enter an amount.")
            return
        lid = int(sel[0])
        row = self._row_by_loan.get(lid)
        if not row:
            return
        self.selected_lbl.config(
            text=(
                f"Selected: {row['sno']}. {row['customer_name']} "
                f"[A/c {row['account_no']}  |  {row['loan_number']}]   •   "
                f"Balance: {format_inr(int(row['loan_balance_paise']))}   •   "
                f"Saved Today: {format_inr(int(row['today_collection_paise']))}"
            )
        )

    def _on_tree_click(self, event: tk.Event) -> None:
        region = self.tree.identify_region(event.x, event.y)
        if region == "separator" or region == "heading":
            # User is resizing a header column — commit & close any editor first.
            self._commit_editor()
            self._destroy_editor()
            return
        if region != "cell":
            self._commit_editor()
            self._destroy_editor()
            return

        iid = self.tree.identify_row(event.y)
        col_ref = self.tree.identify_column(event.x)
        if not iid or not col_ref:
            return

        try:
            col_idx = int(col_ref.replace("#", "")) - 1
            clicked_col = self._visible_col_ids[col_idx]
        except (ValueError, IndexError):
            clicked_col = "amount_received"

        # Clicking anywhere on a row opens Amount Received, except clicking Remarks opens Remarks.
        target_col = "remarks" if clicked_col == "remarks" and "remarks" in self._visible_col_ids else "amount_received"
        if target_col not in self._visible_col_ids:
            return

        self.tree.selection_set(iid)
        self.tree.focus(iid)
        # Defer slightly so Treeview completes click handling before overlay maps.
        self.after_idle(lambda: self._open_editor(int(iid), target_col))

    def _on_tree_release(self, _event: tk.Event) -> None:
        """Persist dragged header column widths automatically when changed."""
        if not self._visible_col_ids:
            return
        changed = False
        col_map = {c["id"]: c for c in self.columns}
        for cid in self._visible_col_ids:
            actual_w = int(self.tree.column(cid, "width"))
            if cid in col_map and abs(int(col_map[cid].get("width", actual_w)) - actual_w) >= 3:
                col_map[cid]["width"] = max(45, min(500, actual_w))
                changed = True
        if changed:
            save_sheet_columns(self.columns)

    def _on_tree_return(self, _event=None) -> str:
        sel = self.tree.selection()
        if not sel and self.visible_rows:
            first_iid = str(self.visible_rows[0]["loan_id"])
            self.tree.selection_set(first_iid)
            self.tree.focus(first_iid)
            sel = (first_iid,)
        if sel and "amount_received" in self._visible_col_ids:
            self._open_editor(int(sel[0]), "amount_received")
        return "break"

    def _open_editor(self, loan_id: int, col_id: str) -> None:
        iid = str(loan_id)
        if not self.tree.exists(iid) or col_id not in self._visible_col_ids:
            return

        if self._editing_loan_id == loan_id and self._editing_col_id == col_id and self._editor is not None:
            self._editor.focus_set()
            return

        self._commit_editor()
        self._destroy_editor()

        self.tree.see(iid)
        bbox = self.tree.bbox(iid, col_id)
        if not bbox:
            # Column may be scrolled out of horizontal view — ensure editor stays safe
            return
        x, y, w, h = bbox

        self._editing_loan_id = loan_id
        self._editing_col_id = col_id

        initial = (
            self.entered_amounts.get(loan_id, "")
            if col_id == "amount_received"
            else self.entered_remarks.get(loan_id, "")
        )
        var = tk.StringVar(value=initial)
        editor = tk.Entry(
            self.tree,
            textvariable=var,
            justify="right" if col_id == "amount_received" else "left",
            relief="solid",
            borderwidth=2,
            bg="#DBEAFE" if col_id == "amount_received" else "#FFFFFF",
            fg=COLORS["text"],
            font=("DejaVu Sans", 10, "bold" if col_id == "amount_received" else "normal"),
        )
        editor.place(x=x, y=y, width=max(w, 60), height=h)
        editor.focus_set()
        if col_id == "amount_received":
            editor.select_range(0, "end")

        self._editor = editor
        self._suppress_trace = False
        var.trace_add("write", lambda *_, lid=loan_id, cid=col_id, v=var: self._on_editor_live_type(lid, cid, v))

        editor.bind("<Return>", lambda e: self._editor_move_row(1, "amount_received"))
        editor.bind("<Down>", lambda e: self._editor_move_row(1, col_id))
        editor.bind("<Up>", lambda e: self._editor_move_row(-1, col_id))
        editor.bind("<Tab>", lambda e: self._editor_tab(1))
        editor.bind("<Shift-Tab>", lambda e: self._editor_tab(-1))
        editor.bind("<Escape>", lambda e: self._cancel_editor_focus())
        editor.bind("<FocusOut>", lambda e: self._commit_editor())

    def _on_editor_live_type(self, loan_id: int, col_id: str, var: tk.StringVar) -> None:
        if self._suppress_trace:
            return
        raw = var.get()
        if col_id == "amount_received":
            if raw.strip():
                self.entered_amounts[loan_id] = raw
                if loan_id not in self.pending_tokens:
                    self.pending_tokens[loan_id] = uuid.uuid4().hex
            else:
                self.entered_amounts.pop(loan_id, None)
                self.pending_tokens.pop(loan_id, None)
            self._update_live_totals()
        else:
            if raw.strip():
                self.entered_remarks[loan_id] = raw
            else:
                self.entered_remarks.pop(loan_id, None)

    def _commit_editor(self) -> None:
        if self._editor is None or self._editing_loan_id is None or self._editing_col_id is None:
            return
        lid = self._editing_loan_id
        cid = self._editing_col_id
        try:
            raw = self._editor.get()
        except tk.TclError:
            return

        if cid == "amount_received":
            if raw.strip():
                self.entered_amounts[lid] = raw
                if lid not in self.pending_tokens:
                    self.pending_tokens[lid] = uuid.uuid4().hex
            else:
                self.entered_amounts.pop(lid, None)
                self.pending_tokens.pop(lid, None)
        else:
            if raw.strip():
                self.entered_remarks[lid] = raw
            else:
                self.entered_remarks.pop(lid, None)

        self._refresh_single_row(lid)
        self._update_live_totals()

    def _refresh_single_row(self, loan_id: int) -> None:
        iid = str(loan_id)
        if not self.tree.exists(iid):
            return
        row = self._row_by_loan.get(loan_id)
        if not row:
            return
        idx = self.tree.index(iid)
        values = [self._cell_text(cid, row) for cid in self._visible_col_ids]
        tag = self._row_tag(row, idx)
        self.tree.item(iid, values=values, tags=(tag,))

    def _destroy_editor(self) -> None:
        if self._editor is not None:
            try:
                self._editor.destroy()
            except Exception:
                pass
        self._editor = None
        self._editing_loan_id = None
        self._editing_col_id = None

    def _reposition_editor(self) -> None:
        if self._editor is None or self._editing_loan_id is None or self._editing_col_id is None:
            return
        iid = str(self._editing_loan_id)
        if not self.tree.exists(iid):
            self._destroy_editor()
            return
        bbox = self.tree.bbox(iid, self._editing_col_id)
        if not bbox:
            self._commit_editor()
            self._destroy_editor()
            return
        x, y, w, h = bbox
        self._editor.place(x=x, y=y, width=max(w, 60), height=h)

    def _cancel_editor_focus(self) -> str:
        self._commit_editor()
        self._destroy_editor()
        self.tree.focus_set()
        return "break"

    def _editor_move_row(self, delta: int, col_id: str) -> str:
        if self._editing_loan_id is None:
            return "break"
        children = self.tree.get_children()
        cur_iid = str(self._editing_loan_id)
        if cur_iid not in children:
            return "break"
        idx = children.index(cur_iid)
        target_idx = idx + delta
        self._commit_editor()
        if 0 <= target_idx < len(children):
            next_iid = children[target_idx]
            self.tree.selection_set(next_iid)
            self.tree.focus(next_iid)
            self._open_editor(int(next_iid), col_id)
        else:
            self._destroy_editor()
            self.tree.focus_set()
        return "break"

    def _editor_tab(self, delta: int) -> str:
        if self._editing_loan_id is None or self._editing_col_id is None:
            return "break"
        has_remarks = "remarks" in self._visible_col_ids
        if delta > 0:
            if self._editing_col_id == "amount_received" and has_remarks:
                self._open_editor(self._editing_loan_id, "remarks")
            else:
                self._editor_move_row(1, "amount_received")
        else:
            if self._editing_col_id == "remarks":
                self._open_editor(self._editing_loan_id, "amount_received")
            else:
                self._editor_move_row(-1, "remarks" if has_remarks else "amount_received")
        return "break"

    # ------------------------------------------------------------------
    # Live totals & draft clear
    # ------------------------------------------------------------------

    def _update_live_totals(self) -> None:
        count = 0
        total_entering = 0
        has_invalid = False
        for raw in self.entered_amounts.values():
            s = raw.strip()
            if not s:
                continue
            count += 1
            try:
                total_entering += parse_rupees(s, allow_zero=False)
            except ValueError:
                has_invalid = True

        self.lbl_count.config(text=f"Entries: {count}")
        suffix = " (check red row)" if has_invalid else ""
        self.lbl_entering.config(text=f"Entering Now: {format_inr(total_entering)}{suffix}")
        self.lbl_saved.config(
            text=f"Already Saved ({format_date(self.selected_date_iso)}): {format_inr(self.total_saved_paise)}"
        )

    def _clear_typed_confirm(self) -> None:
        self._commit_editor()
        if not self.entered_amounts and not self.entered_remarks:
            return
        if messagebox.askyesno("Clear Typed Amounts", "Clear all unsaved amounts and remarks you typed?", parent=self):
            self._destroy_editor()
            self.entered_amounts.clear()
            self.entered_remarks.clear()
            self.pending_tokens.clear()
            self.error_banner.pack_forget()
            self._apply_filter_and_render()

    # ------------------------------------------------------------------
    # SAVE ALL (All-or-Nothing Transaction + Overpayment Protection)
    # ------------------------------------------------------------------

    def _save_all(self) -> None:
        self._commit_editor()
        self._destroy_editor()
        self.error_banner.pack_forget()
        self._apply_typed_date(silent=False)

        entries: list[dict[str, Any]] = []
        parse_errors: list[tuple[int, str]] = []

        # Validate every typed row across ALL loans (even if currently filtered!)
        for loan_id, raw in sorted(
            self.entered_amounts.items(),
            key=lambda kv: self._row_by_loan.get(kv[0], {}).get("sno", 999999),
        ):
            if not raw.strip():
                continue
            row = self._row_by_loan.get(loan_id)
            row_no = int(row["sno"]) if row else loan_id
            cust_name = row["customer_name"] if row else f"Loan {loan_id}"
            try:
                paise = parse_rupees(raw, allow_zero=False)
            except ValueError as exc:
                parse_errors.append((row_no, f"{cust_name}: {exc}"))
                continue
            entries.append({
                "row_no": row_no,
                "loan_id": loan_id,
                "amount_paise": paise,
                "remarks": self.entered_remarks.get(loan_id, "").strip(),
                "entry_token": self.pending_tokens.get(loan_id) or uuid.uuid4().hex,
            })

        if parse_errors:
            msg = "Nothing was saved. Please fix these rows:\n" + "\n".join(
                f"• Row {rn}: {err}" for rn, err in parse_errors
            )
            self.error_banner.config(text=msg)
            self.error_banner.pack(fill="x", pady=(6, 0))
            messagebox.showwarning("Please Fix Errors", msg, parent=self)
            return

        if not entries:
            messagebox.showinfo(
                "Nothing to Save",
                "Please enter at least one amount in the 'Amount Received' column before clicking SAVE ALL.",
                parent=self,
            )
            return

        total_paise = sum(e["amount_paise"] for e in entries)
        confirm_msg = (
            f"Save {len(entries)} collection{'s' if len(entries) != 1 else ''} "
            f"totalling {format_inr(total_paise)} for {format_date(self.selected_date_iso)}?"
        )
        if not messagebox.askyesno("Confirm Save All", confirm_msg, parent=self):
            return

        try:
            result = save_collection_batch(entries, self.selected_date_iso)
        except OverpaymentError as exc:
            proceed = messagebox.askyesno(
                "Overpayment Protection",
                f"{exc}\n\n"
                "Amounts above the outstanding balance are refused by default.\n"
                "Do you want to request Manager PIN override to save these entries?",
                parent=self,
            )
            if not proceed:
                return
            pin_dlg = PinPromptDialog(
                self,
                title="Manager PIN Override",
                message="Enter Manager PIN to approve overpayment:",
            )
            self.wait_window(pin_dlg)
            if not pin_dlg.result:
                return
            try:
                result = save_collection_batch(
                    entries,
                    self.selected_date_iso,
                    allow_overpayment=True,
                    pin_override=pin_dlg.result,
                )
            except (ValidationError, BatchValidationError, OverpaymentError) as exc2:
                msg = f"Nothing was saved.\n{exc2}"
                self.error_banner.config(text=msg)
                self.error_banner.pack(fill="x", pady=(6, 0))
                messagebox.showerror("Save Refused", msg, parent=self)
                return
        except BatchValidationError as exc:
            msg = f"Nothing was saved. Please fix these rows:\n{exc}"
            self.error_banner.config(text=msg)
            self.error_banner.pack(fill="x", pady=(6, 0))
            messagebox.showwarning("Validation Failed", msg, parent=self)
            return
        except ValidationError as exc:
            messagebox.showwarning("Cannot Save", str(exc), parent=self)
            return
        except Exception as exc:
            messagebox.showerror("Save Failed", f"Database error; nothing was saved:\n{exc}", parent=self)
            return

        self.entered_amounts.clear()
        self.entered_remarks.clear()
        self.pending_tokens.clear()
        self.error_banner.pack_forget()
        self.refresh()
        if self.on_data_changed:
            self.on_data_changed()

        completed_note = ""
        if result["completed_loans"]:
            completed_note = f"\n\n{len(result['completed_loans'])} loan(s) reached ₹0 balance and were marked Completed."
        messagebox.showinfo(
            "Saved Successfully",
            f"Saved {result['saved_count']} collection(s) totalling "
            f"{format_inr(result['total_paise'])} for {format_date(result['collection_date'])}."
            + completed_note,
            parent=self,
        )

    # ------------------------------------------------------------------
    # Flexible Columns & Printable Template Export
    # ------------------------------------------------------------------

    def _open_manage_columns(self) -> None:
        self._commit_editor()
        self._destroy_editor()
        dlg = ManageColumnsDialog(
            self,
            self.columns,
            title="Manage Day-End Entry Sheet Columns",
            width_label="Width (px)",
            min_width=45,
            max_width=450,
            on_reset=reset_sheet_columns,
        )
        self.wait_window(dlg)
        if dlg.result:
            self.columns = save_sheet_columns(dlg.result)
            self._apply_filter_and_render()

    def _open_template_export(self) -> None:
        dlg = TemplateExportDialog(self, initial_date_iso=self.selected_date_iso)
        self.wait_window(dlg)
        if not dlg.result:
            return
        cfg = dlg.result
        default_name = f"Collection_Sheet_{cfg['start_date']}_{cfg['num_days']}Days.xlsx"
        chosen = filedialog.asksaveasfilename(
            parent=self,
            title="Save Printable Collection Sheet",
            initialfile=default_name,
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
        )
        if not chosen:
            return
        try:
            out_path = export_collection_template(
                start_date=cfg["start_date"],
                num_days=cfg["num_days"],
                columns=cfg["columns"],
                output_path=chosen,
            )
            messagebox.showinfo(
                "Template Created",
                f"Printable {cfg['num_days']}-day collection template saved to:\n{out_path}\n\n"
                "Open it in LibreOffice Calc to print.",
                parent=self,
            )
        except Exception as exc:
            messagebox.showerror("Export Failed", f"Could not create template:\n{exc}", parent=self)
