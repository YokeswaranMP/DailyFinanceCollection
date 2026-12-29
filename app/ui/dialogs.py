"""Reusable modal dialogs and input widgets for Daily Finance Collection."""

from __future__ import annotations

import calendar
import datetime as dt
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from app.money import (
    default_due_date,
    format_date,
    format_inr,
    format_short_date,
    iso_to_date,
    paise_to_plain_input,
    parse_any_date,
    parse_date,
    parse_rupees,
    today_iso,
)
from app.services import (
    add_customer,
    add_loan,
    format_customer_label,
    generate_next_loan_number,
    get_export_default_days,
    get_export_template_columns,
    list_customers,
    reset_export_template_columns,
    save_export_template_columns,
    set_export_default_days,
    update_customer,
    update_loan,
)
from app.ui.theme import COLORS
from app.validators import DuplicateEntryError, ValidationError


def _center_dialog(dlg: tk.Toplevel, parent: tk.Misc, width: int, height: int) -> None:
    dlg.update_idletasks()
    try:
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        x = max(0, px + (pw - width) // 2)
        y = max(0, py + (ph - height) // 2)
    except Exception:
        x, y = 100, 60
    dlg.geometry(f"{width}x{height}+{x}+{y}")


# ---------------------------------------------------------------------------
# Offline Calendar Date Picker
# ---------------------------------------------------------------------------

class DatePickerDialog(tk.Toplevel):
    """Simple offline calendar picker returning ISO YYYY-MM-DD."""

    def __init__(self, parent: tk.Misc, initial_iso: str | None = None, *, allow_future: bool = True):
        super().__init__(parent)
        self.title("Select Date")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result: str | None = None
        self.allow_future = allow_future
        self.today = dt.date.today()

        try:
            init = iso_to_date(parse_any_date(initial_iso)) if initial_iso else self.today
        except Exception:
            init = self.today

        self.year = init.year
        self.month = init.month

        self._build_ui()
        _center_dialog(self, parent, 340, 320)
        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=10, style="White.TFrame")
        outer.pack(fill="both", expand=True)

        hdr = ttk.Frame(outer, style="White.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Button(hdr, text="◀", width=3, command=self._prev_month).pack(side="left")
        self.lbl_month = ttk.Label(hdr, text="", style="Subheading.TLabel", anchor="center")
        self.lbl_month.pack(side="left", fill="x", expand=True)
        ttk.Button(hdr, text="▶", width=3, command=self._next_month).pack(side="right")

        self.grid_frame = ttk.Frame(outer, style="White.TFrame")
        self.grid_frame.pack(fill="both", expand=True)

        btns = ttk.Frame(outer, style="White.TFrame")
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Today", command=self._pick_today).pack(side="left")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right")

        self._render_calendar()

    def _render_calendar(self) -> None:
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.lbl_month.config(text=f"{calendar.month_name[self.month]} {self.year}")

        days_hdr = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
        for c, d_name in enumerate(days_hdr):
            lbl = tk.Label(
                self.grid_frame,
                text=d_name,
                bg=COLORS["header_bg"],
                fg=COLORS["text"],
                width=4,
                pady=4,
            )
            lbl.grid(row=0, column=c, padx=1, pady=1, sticky="nsew")

        cal = calendar.Calendar(firstweekday=0)
        for r_idx, week in enumerate(cal.monthdayscalendar(self.year, self.month), start=1):
            for c_idx, day_num in enumerate(week):
                if day_num == 0:
                    tk.Label(self.grid_frame, text="", bg=COLORS["card_bg"], width=4).grid(
                        row=r_idx, column=c_idx, padx=1, pady=1
                    )
                    continue
                d_obj = dt.date(self.year, self.month, day_num)
                disabled = (not self.allow_future) and (d_obj > self.today)
                bg = "#DBEAFE" if d_obj == self.today else COLORS["card_bg"]
                btn = tk.Button(
                    self.grid_frame,
                    text=str(day_num),
                    width=4,
                    relief="solid",
                    borderwidth=1,
                    bg=bg,
                    fg="#94A3B8" if disabled else COLORS["text"],
                    state="disabled" if disabled else "normal",
                    command=lambda d=d_obj: self._select(d),
                )
                btn.grid(row=r_idx, column=c_idx, padx=1, pady=1, sticky="nsew")

    def _prev_month(self) -> None:
        if self.month == 1:
            self.month = 12
            self.year -= 1
        else:
            self.month -= 1
        self._render_calendar()

    def _next_month(self) -> None:
        if self.month == 12:
            self.month = 1
            self.year += 1
        else:
            self.month += 1
        self._render_calendar()

    def _select(self, d_obj: dt.date) -> None:
        self.result = d_obj.isoformat()
        self.destroy()

    def _pick_today(self) -> None:
        self.result = self.today.isoformat()
        self.destroy()


# ---------------------------------------------------------------------------
# Manager PIN Prompt Dialog
# ---------------------------------------------------------------------------

class PinPromptDialog(tk.Toplevel):
    """Prompt for Manager PIN (masked input)."""

    def __init__(self, parent: tk.Misc, title: str = "Manager PIN Required", message: str = "Enter Manager PIN to continue:"):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: str | None = None

        frame = ttk.Frame(self, padding=18, style="White.TFrame")
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=message, style="Card.TLabel", wraplength=340).pack(anchor="w", pady=(0, 10))
        self.pin_var = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.pin_var, show="●", width=22)
        entry.pack(anchor="w", pady=(0, 14))
        entry.focus_set()

        btns = ttk.Frame(frame, style="White.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Confirm", style="Primary.TButton", command=self._confirm).pack(side="right")

        self.bind("<Return>", lambda e: self._confirm())
        self.bind("<Escape>", lambda e: self.destroy())
        _center_dialog(self, parent, 380, 175)

    def _confirm(self) -> None:
        pin = self.pin_var.get().strip()
        if not pin:
            messagebox.showwarning("PIN Required", "Please enter the Manager PIN.", parent=self)
            return
        self.result = pin
        self.destroy()


# ---------------------------------------------------------------------------
# Searchable Customer Selector Widget
# ---------------------------------------------------------------------------

class SearchableCustomerSelector(ttk.Frame):
    """Searchable dropdown matching customer name, account no, business, or place."""

    def __init__(self, parent: tk.Misc, customers: list[dict[str, Any]], *, include_special: bool = False):
        super().__init__(parent, style="White.TFrame")
        self.all_customers = customers
        self.include_special = include_special
        self._label_to_id: dict[str, int | None] = {}
        self.selected_id: int | None = None

        self.search_var = tk.StringVar()
        search_row = ttk.Frame(self, style="White.TFrame")
        search_row.pack(fill="x", pady=(0, 4))
        ttk.Label(search_row, text="Search:", style="CardMuted.TLabel").pack(side="left", padx=(0, 4))
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", lambda *_: self._refresh_options())

        self.combo_var = tk.StringVar()
        self.combo = ttk.Combobox(self, textvariable=self.combo_var, state="readonly", width=54)
        self.combo.pack(fill="x")
        self.combo.bind("<<ComboboxSelected>>", self._on_select)

        self._refresh_options()

    def _refresh_options(self) -> None:
        needle = self.search_var.get().strip().lower()
        labels: list[str] = []
        self._label_to_id = {}

        if self.include_special:
            end_lbl = "— At the END of the route"
            beg_lbl = "— At the BEGINNING (Position 1)"
            labels.extend([end_lbl, beg_lbl])
            self._label_to_id[end_lbl] = None
            self._label_to_id[beg_lbl] = 0

        for c in self.all_customers:
            haystack = " ".join([
                str(c.get("name", "")),
                str(c.get("account_no", "")),
                str(c.get("business", "")),
                str(c.get("place", "")),
            ]).lower()
            if needle and needle not in haystack:
                continue
            lbl = format_customer_label(c)
            if self.include_special:
                lbl = f"After {lbl}"
            labels.append(lbl)
            self._label_to_id[lbl] = int(c["id"])

        self.combo["values"] = labels
        if labels:
            # Keep previous selection if still visible
            current = self.combo_var.get()
            if current in labels:
                return
            self.combo.current(0)
            self._on_select()
        else:
            self.combo_var.set("")
            self.selected_id = None

    def _on_select(self, _event=None) -> None:
        lbl = self.combo_var.get()
        self.selected_id = self._label_to_id.get(lbl)

    def get_value(self) -> int | None:
        lbl = self.combo_var.get()
        if lbl in self._label_to_id:
            return self._label_to_id[lbl]
        return self.selected_id

    def set_customer_id(self, customer_id: int | None) -> None:
        for lbl, cid in self._label_to_id.items():
            if cid == customer_id:
                self.combo_var.set(lbl)
                self.selected_id = cid
                return


# ---------------------------------------------------------------------------
# Add / Edit Customer Dialog (with Route Placement)
# ---------------------------------------------------------------------------

class CustomerDialog(tk.Toplevel):
    """Add or edit a customer with explicit route order placement and Place field."""

    def __init__(self, parent: tk.Misc, *, customer: dict[str, Any] | None = None):
        super().__init__(parent)
        self.customer = customer
        self.is_edit = customer is not None
        self.title("Edit Customer" if self.is_edit else "Add New Customer")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: dict[str, Any] | None = None

        self._build_ui()
        _center_dialog(self, parent, 600, 580 if not self.is_edit else 470)
        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=16, style="White.TFrame")
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text="Edit Customer Details" if self.is_edit else "Add New Customer",
            style="Subheading.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        fields = [
            ("Account Number *", "account_no"),
            ("Customer Name *", "name"),
            ("Business", "business"),
            ("Place (Area / Town)", "place"),
            ("Phone Number", "phone"),
        ]
        self.vars: dict[str, tk.StringVar] = {}
        r = 1
        for label, key in fields:
            ttk.Label(container, text=label, style="Card.TLabel").grid(
                row=r, column=0, sticky="w", pady=5, padx=(0, 10)
            )
            var = tk.StringVar(value=str(self.customer.get(key, "")) if self.customer else "")
            self.vars[key] = var
            entry = ttk.Entry(container, textvariable=var, width=40)
            entry.grid(row=r, column=1, sticky="ew", pady=5)
            if key == "account_no":
                self.first_entry = entry
            r += 1

        ttk.Label(container, text="Notes", style="Card.TLabel").grid(
            row=r, column=0, sticky="nw", pady=5, padx=(0, 10)
        )
        self.notes_text = tk.Text(container, height=3, width=40, wrap="word", relief="solid", borderwidth=1)
        self.notes_text.grid(row=r, column=1, sticky="ew", pady=5)
        if self.customer and self.customer.get("notes"):
            self.notes_text.insert("1.0", str(self.customer["notes"]))
        r += 1

        if not self.is_edit:
            route_box = ttk.LabelFrame(container, text="Place in Daily Route", padding=10)
            route_box.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(12, 6))
            all_custs = list_customers(include_archived=True)
            ttk.Label(
                route_box,
                text="Choose where this customer appears in your daily route:",
                style="CardMuted.TLabel",
            ).pack(anchor="w", pady=(0, 6))
            self.route_selector = SearchableCustomerSelector(
                route_box, all_custs, include_special=True
            )
            self.route_selector.pack(fill="x")
            r += 1
        else:
            self.route_selector = None

        btns = ttk.Frame(container, style="White.TFrame")
        btns.grid(row=r, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(
            btns,
            text="Save Changes" if self.is_edit else "Save Customer",
            style="Success.TButton",
            command=self._save,
        ).pack(side="right")

        container.columnconfigure(1, weight=1)
        self.first_entry.focus_set()

    def _save(self) -> None:
        acc = self.vars["account_no"].get().strip()
        name = self.vars["name"].get().strip()
        business = self.vars["business"].get().strip()
        place = self.vars["place"].get().strip()
        phone = self.vars["phone"].get().strip()
        notes = self.notes_text.get("1.0", "end").strip()

        try:
            if self.is_edit and self.customer:
                self.result = update_customer(
                    int(self.customer["id"]),
                    account_no=acc,
                    name=name,
                    business=business,
                    place=place,
                    phone=phone,
                    notes=notes,
                )
            else:
                insert_after = self.route_selector.get_value() if self.route_selector else None
                self.result = add_customer(
                    account_no=acc,
                    name=name,
                    business=business,
                    place=place,
                    phone=phone,
                    notes=notes,
                    insert_after=insert_after,
                )
            self.destroy()
        except (ValidationError, DuplicateEntryError) as exc:
            messagebox.showwarning("Cannot Save Customer", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("Error", f"Could not save customer:\n{exc}", parent=self)


# ---------------------------------------------------------------------------
# Move Customer to Position Dialog
# ---------------------------------------------------------------------------

class MovePositionDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, customer_name: str, current_pos: int, total_count: int):
        super().__init__(parent)
        self.title("Move Customer in Route")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: int | None = None

        frame = ttk.Frame(self, padding=18, style="White.TFrame")
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text=f"Move '{customer_name}' (currently No. {current_pos}) to position (1 to {total_count}):",
            style="Card.TLabel",
            wraplength=340,
        ).pack(anchor="w", pady=(0, 10))

        self.pos_var = tk.StringVar(value=str(current_pos))
        entry = ttk.Entry(frame, textvariable=self.pos_var, width=12)
        entry.pack(anchor="w", pady=(0, 14))
        entry.select_range(0, "end")
        entry.focus_set()

        self.total_count = total_count
        btns = ttk.Frame(frame, style="White.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Move", style="Primary.TButton", command=self._confirm).pack(side="right")

        self.bind("<Return>", lambda e: self._confirm())
        self.bind("<Escape>", lambda e: self.destroy())
        _center_dialog(self, parent, 380, 180)

    def _confirm(self) -> None:
        raw = self.pos_var.get().strip()
        if not raw.isdigit():
            messagebox.showwarning("Invalid Number", "Please enter a valid position number.", parent=self)
            return
        pos = int(raw)
        if pos < 1 or pos > self.total_count:
            messagebox.showwarning(
                "Out of Range",
                f"Please enter a number between 1 and {self.total_count}.",
                parent=self,
            )
            return
        self.result = pos
        self.destroy()


# ---------------------------------------------------------------------------
# Add / Edit Loan Dialog
# ---------------------------------------------------------------------------

class LoanDialog(tk.Toplevel):
    """Add or edit a loan with automatic default due dates (Daily +100, Weekly +70)."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        loan: dict[str, Any] | None = None,
        preset_customer_id: int | None = None,
    ):
        super().__init__(parent)
        self.loan = loan
        self.is_edit = loan is not None
        self.preset_customer_id = preset_customer_id
        self.title("Edit Loan" if self.is_edit else "Add New Loan")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: dict[str, Any] | None = None
        self._due_manually_edited = bool(self.is_edit)

        self._build_ui()
        _center_dialog(self, parent, 600, 560)
        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self) -> None:
        c = ttk.Frame(self, padding=16, style="White.TFrame")
        c.pack(fill="both", expand=True)

        ttk.Label(
            c,
            text="Edit Loan Details" if self.is_edit else "Add New Loan",
            style="Subheading.TLabel",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))

        # Customer selector
        ttk.Label(c, text="Customer *", style="Card.TLabel").grid(row=1, column=0, sticky="nw", pady=5)
        if self.is_edit and self.loan:
            lbl_text = f"{self.loan.get('route_order', '')}. {self.loan.get('customer_name', '')} [A/c {self.loan.get('account_no', '')}]"
            ttk.Label(c, text=lbl_text, style="Card.TLabel").grid(row=1, column=1, columnspan=2, sticky="w", pady=5)
            self.cust_selector = None
        else:
            active_custs = list_customers(include_archived=False)
            self.cust_selector = SearchableCustomerSelector(c, active_custs, include_special=False)
            self.cust_selector.grid(row=1, column=1, columnspan=2, sticky="ew", pady=5)
            if self.preset_customer_id is not None:
                self.cust_selector.set_customer_id(int(self.preset_customer_id))

        # Loan number
        ttk.Label(c, text="Loan Number *", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=5)
        init_ln = str(self.loan["loan_number"]) if self.loan else generate_next_loan_number()
        self.ln_var = tk.StringVar(value=init_ln)
        ttk.Entry(c, textvariable=self.ln_var, width=28).grid(row=2, column=1, columnspan=2, sticky="w", pady=5)

        # Total Given
        ttk.Label(c, text="Total Given (₹) *", style="Card.TLabel").grid(row=3, column=0, sticky="w", pady=5)
        init_given = paise_to_plain_input(self.loan["given_paise"]) if self.loan else ""
        self.given_var = tk.StringVar(value=init_given)
        ttk.Entry(c, textvariable=self.given_var, width=22).grid(row=3, column=1, sticky="w", pady=5)

        # Total Payable
        ttk.Label(c, text="Total Payable (₹) *", style="Card.TLabel").grid(row=4, column=0, sticky="w", pady=5)
        init_pay = paise_to_plain_input(self.loan["payable_paise"]) if self.loan else ""
        self.payable_var = tk.StringVar(value=init_pay)
        ttk.Entry(c, textvariable=self.payable_var, width=22).grid(row=4, column=1, sticky="w", pady=5)
        ttk.Label(c, text="(may differ from Given)", style="CardMuted.TLabel").grid(row=4, column=2, sticky="w")

        # Collection Frequency
        ttk.Label(c, text="Frequency *", style="Card.TLabel").grid(row=5, column=0, sticky="w", pady=5)
        init_freq = str(self.loan["collection_frequency"]) if self.loan else "Daily"
        self.freq_var = tk.StringVar(value=init_freq)
        freq_box = ttk.Frame(c, style="White.TFrame")
        freq_box.grid(row=5, column=1, columnspan=2, sticky="w", pady=5)
        ttk.Radiobutton(freq_box, text="Daily (default 100 days)", variable=self.freq_var, value="Daily", command=self._maybe_recalc_due).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(freq_box, text="Weekly (default 70 days)", variable=self.freq_var, value="Weekly", command=self._maybe_recalc_due).pack(side="left")

        # Start Date
        ttk.Label(c, text="Start Date *", style="Card.TLabel").grid(row=6, column=0, sticky="w", pady=5)
        init_start_iso = self.loan["start_date"] if self.loan else today_iso()
        self.start_var = tk.StringVar(value=format_date(init_start_iso))
        start_row = ttk.Frame(c, style="White.TFrame")
        start_row.grid(row=6, column=1, columnspan=2, sticky="w", pady=5)
        ttk.Entry(start_row, textvariable=self.start_var, width=16).pack(side="left")
        ttk.Button(start_row, text="📅", width=3, command=lambda: self._pick_date(self.start_var, is_start=True)).pack(side="left", padx=(4, 0))

        # Due Date
        ttk.Label(c, text="Due Date *", style="Card.TLabel").grid(row=7, column=0, sticky="w", pady=5)
        init_due_iso = self.loan["due_date"] if self.loan else default_due_date(init_start_iso, init_freq)
        self.due_var = tk.StringVar(value=format_date(init_due_iso))
        due_row = ttk.Frame(c, style="White.TFrame")
        due_row.grid(row=7, column=1, columnspan=2, sticky="w", pady=5)
        due_entry = ttk.Entry(due_row, textvariable=self.due_var, width=16)
        due_entry.pack(side="left")
        due_entry.bind("<KeyRelease>", lambda e: setattr(self, "_due_manually_edited", True))
        ttk.Button(due_row, text="📅", width=3, command=lambda: self._pick_date(self.due_var, is_start=False)).pack(side="left", padx=(4, 0))
        ttk.Button(due_row, text="Auto Default", command=self._force_recalc_due).pack(side="left", padx=(8, 0))

        # Notes
        ttk.Label(c, text="Notes", style="Card.TLabel").grid(row=8, column=0, sticky="nw", pady=5)
        self.notes_text = tk.Text(c, height=3, width=38, wrap="word", relief="solid", borderwidth=1)
        self.notes_text.grid(row=8, column=1, columnspan=2, sticky="ew", pady=5)
        if self.loan and self.loan.get("loan_notes"):
            self.notes_text.insert("1.0", str(self.loan["loan_notes"]))

        btns = ttk.Frame(c, style="White.TFrame")
        btns.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(16, 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(
            btns,
            text="Save Loan Changes" if self.is_edit else "Save Loan",
            style="Success.TButton",
            command=self._save,
        ).pack(side="right")

        c.columnconfigure(1, weight=1)

    def _pick_date(self, target_var: tk.StringVar, *, is_start: bool) -> None:
        try:
            cur_iso = parse_any_date(target_var.get())
        except Exception:
            cur_iso = today_iso()
        dlg = DatePickerDialog(self, cur_iso, allow_future=True)
        self.wait_window(dlg)
        if dlg.result:
            target_var.set(format_date(dlg.result))
            if is_start:
                self._maybe_recalc_due()
            else:
                self._due_manually_edited = True

    def _maybe_recalc_due(self) -> None:
        if self.is_edit or self._due_manually_edited:
            return
        self._force_recalc_due()

    def _force_recalc_due(self) -> None:
        try:
            s_iso = parse_date(self.start_var.get())
            due_iso = default_due_date(s_iso, self.freq_var.get())
            self.due_var.set(format_date(due_iso))
            self._due_manually_edited = False
        except Exception:
            pass

    def _save(self) -> None:
        try:
            given_paise = parse_rupees(self.given_var.get(), allow_zero=False)
        except ValueError as exc:
            messagebox.showwarning("Invalid Total Given", str(exc), parent=self)
            return
        try:
            payable_paise = parse_rupees(self.payable_var.get(), allow_zero=False)
        except ValueError as exc:
            messagebox.showwarning("Invalid Total Payable", str(exc), parent=self)
            return
        try:
            start_iso = parse_date(self.start_var.get())
        except ValueError as exc:
            messagebox.showwarning("Invalid Start Date", str(exc), parent=self)
            return
        try:
            due_iso = parse_date(self.due_var.get())
        except ValueError as exc:
            messagebox.showwarning("Invalid Due Date", str(exc), parent=self)
            return

        allow_less = False
        if payable_paise < given_paise:
            ok = messagebox.askyesno(
                "Confirm Lower Payable Amount",
                f"Total Payable ({format_inr(payable_paise)}) is less than "
                f"Total Given ({format_inr(given_paise)}).\n\n"
                "Do you still want to save this loan?",
                parent=self,
            )
            if not ok:
                return
            allow_less = True

        notes = self.notes_text.get("1.0", "end").strip()
        try:
            if self.is_edit and self.loan:
                self.result = update_loan(
                    int(self.loan["loan_id"]),
                    loan_number=self.ln_var.get(),
                    given_paise=given_paise,
                    payable_paise=payable_paise,
                    collection_frequency=self.freq_var.get(),
                    start_date=start_iso,
                    due_date=due_iso,
                    notes=notes,
                    allow_payable_less_than_given=allow_less,
                )
            else:
                cust_id = self.cust_selector.get_value() if self.cust_selector else None
                if cust_id is None:
                    messagebox.showwarning("Customer Required", "Please select a customer.", parent=self)
                    return
                self.result = add_loan(
                    customer_id=cust_id,
                    loan_number=self.ln_var.get(),
                    given_paise=given_paise,
                    payable_paise=payable_paise,
                    collection_frequency=self.freq_var.get(),
                    start_date=start_iso,
                    due_date=due_iso,
                    notes=notes,
                    allow_payable_less_than_given=allow_less,
                )
            self.destroy()
        except (ValidationError, DuplicateEntryError) as exc:
            messagebox.showwarning("Cannot Save Loan", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("Error", f"Could not save loan:\n{exc}", parent=self)


# ---------------------------------------------------------------------------
# Reversal Dialog
# ---------------------------------------------------------------------------

class ReversalDialog(tk.Toplevel):
    """Require confirmation and mandatory reason to reverse a collection."""

    def __init__(self, parent: tk.Misc, entry: dict[str, Any]):
        super().__init__(parent)
        self.title("Reverse Collection Entry")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: str | None = None

        f = ttk.Frame(self, padding=18, style="White.TFrame")
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="Reverse Collection Entry", style="Subheading.TLabel").pack(anchor="w", pady=(0, 8))
        info = (
            f"Customer: {entry.get('customer_name', '')} [A/c {entry.get('account_no', '')}]\n"
            f"Loan: {entry.get('loan_number', '')}\n"
            f"Date: {format_date(entry.get('collection_date'))}\n"
            f"Amount: {format_inr(int(entry.get('amount_paise', 0)))}"
        )
        tk.Label(
            f, text=info, justify="left", anchor="w", bg="#FEF2F2", fg="#7F1D1D",
            padx=10, pady=8, relief="solid", borderwidth=1
        ).pack(fill="x", pady=(0, 10))

        ttk.Label(
            f,
            text="A negative Reversal entry will be added on the same date. "
                 "The original entry will be preserved and marked as Reversed.",
            style="CardMuted.TLabel",
            wraplength=390,
        ).pack(anchor="w", pady=(0, 10))

        ttk.Label(f, text="Reason for Reversal (Required):", style="Card.TLabel").pack(anchor="w", pady=(0, 4))
        self.reason_var = tk.StringVar()
        e = ttk.Entry(f, textvariable=self.reason_var, width=48)
        e.pack(fill="x", pady=(0, 14))
        e.focus_set()

        btns = ttk.Frame(f, style="White.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Confirm Reversal", style="Danger.TButton", command=self._confirm).pack(side="right")

        self.bind("<Escape>", lambda ev: self.destroy())
        _center_dialog(self, parent, 440, 320)

    def _confirm(self) -> None:
        reason = self.reason_var.get().strip()
        if not reason:
            messagebox.showwarning("Reason Required", "Please enter a reason for reversing this collection.", parent=self)
            return
        self.result = reason
        self.destroy()


# ---------------------------------------------------------------------------
# Flexible Manage Columns Dialog (Reusable for Sheet & Printable Template)
# ---------------------------------------------------------------------------

class ManageColumnsDialog(tk.Toplevel):
    """Reorder, show/hide, resize width, and reset columns with persistence."""

    def __init__(
        self,
        parent: tk.Misc,
        columns: list[dict[str, Any]],
        *,
        title: str = "Manage Columns",
        width_label: str = "Width (px)",
        min_width: int = 40,
        max_width: int = 500,
        on_reset: Callable[[], list[dict[str, Any]]] | None = None,
    ):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.cols = [dict(c) for c in columns]
        self.width_label = width_label
        self.min_width = min_width
        self.max_width = max_width
        self.on_reset = on_reset
        self.result: list[dict[str, Any]] | None = None

        self._build_ui()
        _center_dialog(self, parent, 540, 480)
        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self) -> None:
        main = ttk.Frame(self, padding=14, style="White.TFrame")
        main.pack(fill="both", expand=True)

        ttk.Label(
            main,
            text="Select a column to move left/right, show/hide, or adjust its width:",
            style="CardMuted.TLabel",
        ).pack(anchor="w", pady=(0, 8))

        body = ttk.Frame(main, style="White.TFrame")
        body.pack(fill="both", expand=True)

        self.listbox = tk.Listbox(body, width=38, height=14, exportselection=False, activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        sb = ttk.Scrollbar(body, orient="vertical", command=self.listbox.yview)
        sb.pack(side="left", fill="y")
        self.listbox.config(yscrollcommand=sb.set)

        ctrl = ttk.Frame(body, style="White.TFrame", padding=(12, 0, 0, 0))
        ctrl.pack(side="left", fill="y")

        ttk.Button(ctrl, text="Move Left (▲)", command=lambda: self._move(-1)).pack(fill="x", pady=3)
        ttk.Button(ctrl, text="Move Right (▼)", command=lambda: self._move(1)).pack(fill="x", pady=3)
        self.btn_toggle = ttk.Button(ctrl, text="Show / Hide", command=self._toggle_vis)
        self.btn_toggle.pack(fill="x", pady=(10, 3))

        ttk.Label(ctrl, text=f"{self.width_label}:", style="Card.TLabel").pack(anchor="w", pady=(12, 2))
        self.width_var = tk.StringVar()
        w_row = ttk.Frame(ctrl, style="White.TFrame")
        w_row.pack(fill="x")
        ttk.Entry(w_row, textvariable=self.width_var, width=8).pack(side="left")
        ttk.Button(w_row, text="Apply", command=self._apply_width).pack(side="left", padx=(4, 0))

        ttk.Button(ctrl, text="Restore Defaults", command=self._restore_defaults).pack(fill="x", pady=(18, 3))

        bottom = ttk.Frame(main, style="White.TFrame")
        bottom.pack(fill="x", pady=(12, 0))
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(bottom, text="Save Columns", style="Success.TButton", command=self._save).pack(side="right")

        self._refresh_list(select_idx=0)

    def _refresh_list(self, select_idx: int | None = None) -> None:
        self.listbox.delete(0, "end")
        for col in self.cols:
            vis = "✓ Shown" if col.get("visible", True) else "✕ Hidden"
            lock = " (Required)" if col.get("locked") else ""
            self.listbox.insert("end", f"[{vis}]  {col['label']}  —  w:{col.get('width')}{lock}")
        if self.cols and select_idx is not None:
            idx = max(0, min(select_idx, len(self.cols) - 1))
            self.listbox.selection_set(idx)
            self.listbox.see(idx)
            self._on_select()

    def _selected_idx(self) -> int | None:
        sel = self.listbox.curselection()
        return int(sel[0]) if sel else None

    def _on_select(self, _event=None) -> None:
        idx = self._selected_idx()
        if idx is None:
            return
        col = self.cols[idx]
        self.width_var.set(str(col.get("width", "")))
        self.btn_toggle.config(state="disabled" if col.get("locked") else "normal")

    def _move(self, delta: int) -> None:
        idx = self._selected_idx()
        if idx is None:
            return
        target = idx + delta
        if target < 0 or target >= len(self.cols):
            return
        self.cols[idx], self.cols[target] = self.cols[target], self.cols[idx]
        self._refresh_list(select_idx=target)

    def _toggle_vis(self) -> None:
        idx = self._selected_idx()
        if idx is None:
            return
        col = self.cols[idx]
        if col.get("locked"):
            return
        col["visible"] = not col.get("visible", True)
        self._refresh_list(select_idx=idx)

    def _apply_width(self) -> None:
        idx = self._selected_idx()
        if idx is None:
            return
        raw = self.width_var.get().strip()
        if not raw.isdigit():
            messagebox.showwarning("Invalid Width", "Please enter a whole number for width.", parent=self)
            return
        w = max(self.min_width, min(self.max_width, int(raw)))
        self.cols[idx]["width"] = w
        self._refresh_list(select_idx=idx)

    def _restore_defaults(self) -> None:
        if self.on_reset:
            self.cols = [dict(c) for c in self.on_reset()]
            self._refresh_list(select_idx=0)

    def _save(self) -> None:
        if not any(c.get("visible", True) for c in self.cols):
            messagebox.showwarning("Columns Required", "At least one column must remain visible.", parent=self)
            return
        self.result = self.cols
        self.destroy()


# ---------------------------------------------------------------------------
# Printable Collection Template Export Dialog
# ---------------------------------------------------------------------------

class TemplateExportDialog(tk.Toplevel):
    """Configure starting date, number of days (3/4/5), and printable columns."""

    def __init__(self, parent: tk.Misc, initial_date_iso: str | None = None):
        super().__init__(parent)
        self.title("Download Printable Collection Template")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result: dict[str, Any] | None = None

        self.start_iso = initial_date_iso or today_iso()
        self.columns = get_export_template_columns()
        self.days_var = tk.IntVar(value=get_export_default_days())
        self.date_var = tk.StringVar(value=format_date(self.start_iso))

        self._build_ui()
        _center_dialog(self, parent, 600, 440)
        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self) -> None:
        f = ttk.Frame(self, padding=16, style="White.TFrame")
        f.pack(fill="both", expand=True)

        ttk.Label(f, text="Printable Field Collection Sheet (Excel)", style="Subheading.TLabel").pack(anchor="w")
        ttk.Label(
            f,
            text="Creates a landscape Excel sheet ready to print from LibreOffice Calc for handwritten field collection.",
            style="CardMuted.TLabel",
            wraplength=550,
        ).pack(anchor="w", pady=(2, 12))

        row1 = ttk.Frame(f, style="White.TFrame")
        row1.pack(fill="x", pady=6)
        ttk.Label(row1, text="Starting Date:", style="Card.TLabel", width=16).pack(side="left")
        ttk.Entry(row1, textvariable=self.date_var, width=16).pack(side="left")
        ttk.Button(row1, text="📅", width=3, command=self._pick_date).pack(side="left", padx=(4, 0))
        self.date_var.trace_add("write", lambda *_: self._update_preview())

        row2 = ttk.Frame(f, style="White.TFrame")
        row2.pack(fill="x", pady=6)
        ttk.Label(row2, text="Number of Days:", style="Card.TLabel", width=16).pack(side="left")
        for d in (3, 4, 5):
            ttk.Radiobutton(
                row2, text=f"{d} Days", variable=self.days_var, value=d, command=self._update_preview
            ).pack(side="left", padx=(0, 14))

        row3 = ttk.Frame(f, style="White.TFrame")
        row3.pack(fill="x", pady=(10, 6))
        ttk.Button(row3, text="Customize Columns...", command=self._customize_columns).pack(side="left")
        ttk.Button(row3, text="Restore Defaults", command=self._restore_defaults).pack(side="left", padx=(8, 0))

        ttk.Label(f, text="Layout Preview (Header Row):", style="Card.TLabel").pack(anchor="w", pady=(10, 4))
        self.preview_box = tk.Text(f, height=5, wrap="word", relief="solid", borderwidth=1, bg="#F8FAFC")
        self.preview_box.pack(fill="x", pady=(0, 14))
        self.preview_box.config(state="disabled")

        btns = ttk.Frame(f, style="White.TFrame")
        btns.pack(fill="x")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Generate Excel Template", style="Success.TButton", command=self._generate).pack(side="right")

        self._update_preview()

    def _pick_date(self) -> None:
        try:
            cur = parse_any_date(self.date_var.get())
        except Exception:
            cur = today_iso()
        dlg = DatePickerDialog(self, cur, allow_future=True)
        self.wait_window(dlg)
        if dlg.result:
            self.date_var.set(format_date(dlg.result))

    def _customize_columns(self) -> None:
        dlg = ManageColumnsDialog(
            self,
            self.columns,
            title="Customize Printable Template Columns",
            width_label="Excel Width (chars)",
            min_width=5,
            max_width=50,
            on_reset=reset_export_template_columns,
        )
        self.wait_window(dlg)
        if dlg.result:
            self.columns = save_export_template_columns(dlg.result)
            self._update_preview()

    def _restore_defaults(self) -> None:
        self.columns = reset_export_template_columns()
        self.days_var.set(3)
        set_export_default_days(3)
        self._update_preview()

    def _update_preview(self) -> None:
        visible = [c["label"] for c in self.columns if c.get("visible", True)]
        try:
            s_iso = parse_date(self.date_var.get())
            s_dt = iso_to_date(s_iso)
            n = self.days_var.get()
            date_headers = [format_short_date((s_dt + dt.timedelta(days=i)).isoformat()) for i in range(n)]
            full_line = " | ".join(visible + date_headers)
            detail = f"Columns ({len(visible) + len(date_headers)}):\n{full_line}\n\nDates: " + ", ".join(
                format_date((s_dt + dt.timedelta(days=i)).isoformat()) for i in range(n)
            )
        except Exception:
            detail = "Please enter a valid starting date (DD-MM-YYYY)."

        self.preview_box.config(state="normal")
        self.preview_box.delete("1.0", "end")
        self.preview_box.insert("1.0", detail)
        self.preview_box.config(state="disabled")

    def _generate(self) -> None:
        try:
            s_iso = parse_date(self.date_var.get())
        except ValueError as exc:
            messagebox.showwarning("Invalid Date", str(exc), parent=self)
            return
        n_days = self.days_var.get()
        set_export_default_days(n_days)
        save_export_template_columns(self.columns)
        self.result = {
            "start_date": s_iso,
            "num_days": n_days,
            "columns": self.columns,
        }
        self.destroy()
