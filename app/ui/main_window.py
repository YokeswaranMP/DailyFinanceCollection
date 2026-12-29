"""Main application window with 256px left sidebar, all 8 screens, auto-backup timer, and backup footer."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from app import APP_NAME, APP_VERSION
from app.backup import backup_if_changed, create_backup, get_backup_status
from app.config import configure_logging
from app.money import format_timestamp_display
from app.services import get_setting
from app.ui.backup_page import BackupPage
from app.ui.customers import CustomersPage
from app.ui.dashboard import DashboardPage
from app.ui.history import HistoryPage
from app.ui.loans import LoansPage
from app.ui.reports_page import ReportsPage
from app.ui.settings_page import SettingsPage
from app.ui.sheet import DayEndSheetPage
from app.ui.theme import COLORS, apply_theme

AUTO_BACKUP_INTERVAL_MS = 30 * 60 * 1000  # 30 minutes

# Exact sidebar order required by specification (no Add Daily Collection, no Excel Import)
NAV_ITEMS = [
    ("dashboard", "1.  Dashboard"),
    ("sheet", "2.  Day-End Entry Sheet"),
    ("customers", "3.  Customers"),
    ("loans", "4.  Loans"),
    ("history", "5.  Collection History"),
    ("reports", "6.  Reports"),
    ("backup", "7.  Backup & Restore"),
    ("settings", "8.  Settings"),
]


class MainWindow(tk.Tk):
    """Primary desktop window targeting 1366 × 768 resolution."""

    def __init__(self, *, startup_backup_warning: str = ""):
        super().__init__()
        self.logger = configure_logging()
        self.title(APP_NAME)
        self.geometry("1366x768")
        self.minsize(1100, 680)

        self.text_size = get_setting("text_size", "Normal")
        self.app_fonts = apply_theme(self, self.text_size)
        self._active_key = "dashboard"
        self._nav_buttons: dict[str, tk.Button] = {}
        self.pages: dict[str, ttk.Frame] = {}
        self._auto_backup_after_id: str | None = None

        self._build_layout()
        self.show_page("dashboard")
        self.update_backup_footer()

        if startup_backup_warning:
            # Show friendly warning without blocking startup fatally.
            self.after(300, lambda: messagebox.showwarning("Backup Notice", startup_backup_warning, parent=self))

        self._schedule_auto_backup()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # Left Sidebar (256px)
        self.sidebar = tk.Frame(self, bg=COLORS["sidebar_bg"], width=256)
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="ns")
        self.sidebar.grid_propagate(False)

        brand = tk.Frame(self.sidebar, bg=COLORS["sidebar_bg"], padx=14, pady=18)
        brand.pack(fill="x")
        self.shop_title_lbl = tk.Label(
            brand,
            text=get_setting("shop_name", APP_NAME),
            bg=COLORS["sidebar_bg"],
            fg="#FFFFFF",
            font=("DejaVu Sans", 12, "bold"),
            anchor="w",
            wraplength=228,
            justify="left",
        )
        self.shop_title_lbl.pack(fill="x")
        tk.Label(
            brand,
            text=f"Offline Edition  •  v{APP_VERSION}",
            bg=COLORS["sidebar_bg"],
            fg="#94A3B8",
            font=("DejaVu Sans", 8),
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        tk.Frame(self.sidebar, bg="#334155", height=1).pack(fill="x", pady=(0, 8))

        for key, label in NAV_ITEMS:
            btn = tk.Button(
                self.sidebar,
                text=label,
                bg=COLORS["sidebar_bg"],
                fg=COLORS["sidebar_fg"],
                activebackground=COLORS["sidebar_hover"],
                activeforeground="#FFFFFF",
                relief="flat",
                borderwidth=0,
                anchor="w",
                padx=16,
                pady=11,
                font=self.app_fonts["sidebar"],
                cursor="hand2",
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x", pady=1)
            self._nav_buttons[key] = btn

        # Bottom tip inside sidebar
        tk.Label(
            self.sidebar,
            text="100% Offline • SQLite Safe",
            bg=COLORS["sidebar_bg"],
            fg="#64748B",
            font=("DejaVu Sans", 8),
        ).pack(side="bottom", pady=12)

        # Main content container
        self.content = tk.Frame(self, bg=COLORS["bg"])
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.rowconfigure(0, weight=1)
        self.content.columnconfigure(0, weight=1)

        # Persistent backup status footer on EVERY screen
        footer = tk.Frame(
            self, bg=COLORS["footer_bg"],
            highlightbackground=COLORS["card_border"], highlightthickness=1,
            height=30, padx=14,
        )
        footer.grid(row=1, column=1, sticky="ew")
        self.backup_footer_lbl = tk.Label(
            footer,
            text="",
            bg=COLORS["footer_bg"],
            fg=COLORS["success"],
            font=("DejaVu Sans", 9, "bold"),
            anchor="w",
        )
        self.backup_footer_lbl.pack(side="left", pady=4)
        self.footer_shop_lbl = tk.Label(
            footer,
            text=f"{APP_NAME} (Offline Desktop)",
            bg=COLORS["footer_bg"],
            fg=COLORS["muted"],
            font=("DejaVu Sans", 8),
            anchor="e",
        )
        self.footer_shop_lbl.pack(side="right", pady=4)

        # Instantiate all 8 pages
        self.pages = {
            "dashboard": DashboardPage(self.content, navigate_to=self.show_page),
            "sheet": DayEndSheetPage(self.content, on_data_changed=self._on_data_changed),
            "customers": CustomersPage(self.content, on_data_changed=self._on_data_changed),
            "loans": LoansPage(self.content, on_data_changed=self._on_data_changed),
            "history": HistoryPage(self.content, on_data_changed=self._on_data_changed),
            "reports": ReportsPage(self.content),
            "backup": BackupPage(
                self.content,
                on_backup_updated=self.update_backup_footer,
                on_data_restored=self._on_data_changed,
            ),
            "settings": SettingsPage(
                self.content,
                on_theme_change=self._apply_text_size,
                on_settings_saved=self._on_settings_saved,
            ),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self._active_key = key
        for k, btn in self._nav_buttons.items():
            if k == key:
                btn.config(bg=COLORS["sidebar_active"], fg=COLORS["sidebar_active_fg"])
            else:
                btn.config(bg=COLORS["sidebar_bg"], fg=COLORS["sidebar_fg"])
        page = self.pages[key]
        page.tkraise()
        if hasattr(page, "refresh"):
            page.refresh()  # type: ignore[attr-defined]
        self.update_backup_footer()

    def _on_data_changed(self) -> None:
        # Refresh current page and dashboard/sheet if needed without losing sheet drafts
        self.shop_title_lbl.config(text=get_setting("shop_name", APP_NAME))
        if self._active_key != "sheet" and hasattr(self.pages["sheet"], "refresh"):
            self.pages["sheet"].refresh()  # type: ignore[attr-defined]
        self.update_backup_footer()

    def _on_settings_saved(self) -> None:
        self.shop_title_lbl.config(text=get_setting("shop_name", APP_NAME))
        if hasattr(self.pages["sheet"], "refresh"):
            self.pages["sheet"].refresh()  # type: ignore[attr-defined]

    def _apply_text_size(self, size_name: str) -> None:
        self.text_size = size_name
        self.app_fonts = apply_theme(self, size_name)
        for btn in self._nav_buttons.values():
            btn.config(font=self.app_fonts["sidebar"])
        if hasattr(self.pages[self._active_key], "refresh"):
            self.pages[self._active_key].refresh()  # type: ignore[attr-defined]

    def update_backup_footer(self) -> None:
        status = get_backup_status()
        if status.get("ok") and status.get("last_backup_at"):
            disp = format_timestamp_display(status["last_backup_at"])
            self.backup_footer_lbl.config(
                text=f"●  Last successful backup: {disp}",
                fg=COLORS["success"],
            )
        else:
            err = status.get("last_error") or "No verified backup found"
            self.backup_footer_lbl.config(
                text=f"●  Backup missing or failed ({err})",
                fg=COLORS["danger"],
            )

    def _schedule_auto_backup(self) -> None:
        self._auto_backup_after_id = self.after(AUTO_BACKUP_INTERVAL_MS, self._run_auto_backup)

    def _run_auto_backup(self) -> None:
        try:
            create_backup(reason="auto-30min")
        except Exception as exc:
            self.logger.error("Periodic 30-minute auto-backup failed: %s", exc)
        self.update_backup_footer()
        self._schedule_auto_backup()

    def _on_close(self) -> None:
        if self._auto_backup_after_id:
            try:
                self.after_cancel(self._auto_backup_after_id)
            except Exception:
                pass
        try:
            backup_if_changed(reason="app-close")
        except Exception as exc:
            self.logger.error("Close backup failed: %s", exc)
        self.destroy()
