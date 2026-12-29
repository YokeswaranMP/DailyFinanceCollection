"""Settings screen for Shop Name, Text Size, Manager PIN, Column & Export defaults, and Data Folder."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from app.config import get_paths
from app.services import (
    change_manager_pin,
    get_export_default_days,
    get_export_template_columns,
    get_setting,
    get_sheet_columns,
    reset_export_template_columns,
    reset_sheet_columns,
    save_export_template_columns,
    save_sheet_columns,
    set_export_default_days,
    set_setting,
)
from app.ui.backup_page import open_folder_in_os
from app.ui.dialogs import ManageColumnsDialog
from app.ui.theme import COLORS
from app.validators import ValidationError


class SettingsPage(ttk.Frame):
    """Application preferences and Manager PIN configuration."""

    def __init__(self, parent: tk.Misc, *, on_theme_change: Callable[[str], None] | None = None, on_settings_saved: Callable[[], None] | None = None):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.on_theme_change = on_theme_change
        self.on_settings_saved = on_settings_saved
        self._build_ui()

    def _build_ui(self) -> None:
        ttk.Label(self, text="Settings", style="Heading.TLabel").pack(anchor="w", pady=(0, 10))

        # Scrollable container so 1366x768 never hides any button
        canvas = tk.Canvas(self, bg=COLORS["bg"], highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, style="Plain.TFrame")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win_id, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # 1. General Preferences
        gen = ttk.LabelFrame(inner, text="General Preferences", padding=14)
        gen.pack(fill="x", pady=(0, 10))

        ttk.Label(gen, text="Shop / Business Name:", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=6, padx=(0, 10))
        self.shop_var = tk.StringVar()
        ttk.Entry(gen, textvariable=self.shop_var, width=42).grid(row=0, column=1, sticky="w", pady=6)

        ttk.Label(gen, text="Text Size:", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=6, padx=(0, 10))
        self.text_size_var = tk.StringVar(value="Normal")
        sz_frame = ttk.Frame(gen, style="White.TFrame")
        sz_frame.grid(row=1, column=1, sticky="w", pady=6)
        for sz in ("Normal", "Large", "Extra Large"):
            ttk.Radiobutton(sz_frame, text=sz, variable=self.text_size_var, value=sz).pack(side="left", padx=(0, 14))

        ttk.Label(gen, text="Default Printable Sheet Days:", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=6, padx=(0, 10))
        self.export_days_var = tk.IntVar(value=3)
        days_frame = ttk.Frame(gen, style="White.TFrame")
        days_frame.grid(row=2, column=1, sticky="w", pady=6)
        for d in (3, 4, 5):
            ttk.Radiobutton(days_frame, text=f"{d} Days", variable=self.export_days_var, value=d).pack(side="left", padx=(0, 14))

        ttk.Button(gen, text="Save Preferences", style="Success.TButton", command=self._save_general).grid(
            row=3, column=1, sticky="w", pady=(10, 0)
        )

        # 2. Table & Export Columns
        col_box = ttk.LabelFrame(inner, text="Table & Printable Template Columns", padding=14)
        col_box.pack(fill="x", pady=(0, 10))
        ttk.Button(col_box, text="Configure Day-End Sheet Columns...", command=self._cfg_sheet_cols).pack(side="left", padx=(0, 10))
        ttk.Button(col_box, text="Configure Printable Export Columns...", command=self._cfg_export_cols).pack(side="left")

        # 3. Manager PIN
        pin_box = ttk.LabelFrame(inner, text="Manager PIN (Overpayment Override Protection)", padding=14)
        pin_box.pack(fill="x", pady=(0, 10))
        ttk.Label(
            pin_box,
            text="The Manager PIN is stored securely as a salted PBKDF2 hash. Default initial PIN is 1234.",
            style="CardMuted.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.old_pin_var = tk.StringVar()
        self.new_pin_var = tk.StringVar()
        self.confirm_pin_var = tk.StringVar()
        for r_idx, (lbl, var) in enumerate([
            ("Current PIN:", self.old_pin_var),
            ("New PIN (digits):", self.new_pin_var),
            ("Confirm New PIN:", self.confirm_pin_var),
        ], start=1):
            ttk.Label(pin_box, text=lbl, style="Card.TLabel").grid(row=r_idx, column=0, sticky="w", pady=4, padx=(0, 10))
            ttk.Entry(pin_box, textvariable=var, show="●", width=22).grid(row=r_idx, column=1, sticky="w", pady=4)

        ttk.Button(pin_box, text="Change Manager PIN", style="Primary.TButton", command=self._change_pin).grid(
            row=4, column=1, sticky="w", pady=(10, 0)
        )

        # 4. Data Storage Location
        data_box = ttk.LabelFrame(inner, text="Data Storage Location", padding=14)
        data_box.pack(fill="x", pady=(0, 10))
        self.paths_lbl = ttk.Label(data_box, text="", style="Card.TLabel", justify="left")
        self.paths_lbl.pack(anchor="w", pady=(0, 8))
        ttk.Button(data_box, text="Open Data Folder", command=self._open_data_folder).pack(anchor="w")

    def refresh(self) -> None:
        self.shop_var.set(get_setting("shop_name", "Daily Finance Collection"))
        self.text_size_var.set(get_setting("text_size", "Normal"))
        self.export_days_var.set(get_export_default_days())
        paths = get_paths()
        self.paths_lbl.config(
            text=(
                f"Main Data Folder: {paths['home']}\n"
                f"Database File: {paths['db_path']}\n"
                f"Backups Folder: {paths['backup_dir']}\n"
                f"Exports Folder: {paths['exports_dir']}\n"
                f"Logs Folder: {paths['logs_dir']}"
            )
        )

    def _save_general(self) -> None:
        shop = self.shop_var.get().strip() or "Daily Finance Collection"
        sz = self.text_size_var.get()
        days = self.export_days_var.get()
        set_setting("shop_name", shop)
        set_setting("text_size", sz)
        set_export_default_days(days)
        if self.on_theme_change:
            self.on_theme_change(sz)
        if self.on_settings_saved:
            self.on_settings_saved()
        messagebox.showinfo("Settings Saved", "Your preferences have been saved.", parent=self)

    def _cfg_sheet_cols(self) -> None:
        dlg = ManageColumnsDialog(
            self, get_sheet_columns(),
            title="Manage Day-End Entry Sheet Columns",
            width_label="Width (px)", min_width=45, max_width=450,
            on_reset=reset_sheet_columns,
        )
        self.wait_window(dlg)
        if dlg.result:
            save_sheet_columns(dlg.result)
            if self.on_settings_saved:
                self.on_settings_saved()

    def _cfg_export_cols(self) -> None:
        dlg = ManageColumnsDialog(
            self, get_export_template_columns(),
            title="Configure Printable Template Columns",
            width_label="Excel Width (chars)", min_width=5, max_width=50,
            on_reset=reset_export_template_columns,
        )
        self.wait_window(dlg)
        if dlg.result:
            save_export_template_columns(dlg.result)

    def _change_pin(self) -> None:
        try:
            change_manager_pin(self.old_pin_var.get(), self.new_pin_var.get(), self.confirm_pin_var.get())
            self.old_pin_var.set("")
            self.new_pin_var.set("")
            self.confirm_pin_var.set("")
            messagebox.showinfo("PIN Updated", "Manager PIN has been changed successfully.", parent=self)
        except ValidationError as exc:
            messagebox.showwarning("Cannot Change PIN", str(exc), parent=self)

    def _open_data_folder(self) -> None:
        try:
            open_folder_in_os(get_paths()["home"])
        except Exception as exc:
            messagebox.showerror("Could Not Open Folder", str(exc), parent=self)
