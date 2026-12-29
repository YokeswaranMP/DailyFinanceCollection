#!/usr/bin/env python3
"""Daily Finance Collection — application entry point."""

from __future__ import annotations

import sys
import traceback
import tkinter as tk
from tkinter import messagebox

from app.backup import create_backup, ensure_daily_backup
from app.config import configure_logging, ensure_dirs
from app.db import init_db


def _safe_backup_for_migration(reason: str = "pre-migration") -> None:
    create_backup(reason=reason, mark_version=False)


def main() -> int:
    ensure_dirs()
    logger = configure_logging()

    try:
        # Back up before any pending migrations on an existing DB, then init schema & defaults.
        applied = init_db(backup_before_migrate=_safe_backup_for_migration)
        if applied:
            logger.info("Applied schema migrations: %s", applied)

        backup_warning = ""
        try:
            ensure_daily_backup()
        except Exception as exc:
            logger.error("Startup daily backup failed: %s", exc)
            backup_warning = (
                "Today's automatic backup could not be created.\n"
                f"Reason: {exc}\n\n"
                "You can still use the application, then try 'Backup Now' in Backup & Restore."
            )

        from app.ui.main_window import MainWindow

        app = MainWindow(startup_backup_warning=backup_warning)
        app.report_callback_exception = lambda exc_type, exc_val, exc_tb: _handle_tk_error(
            logger, app, exc_type, exc_val, exc_tb
        )
        app.mainloop()
        return 0
    except Exception:
        tb = traceback.format_exc()
        logger.critical("Fatal startup crash:\n%s", tb)
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Daily Finance Collection — Unexpected Error",
                "The application encountered an unexpected error and had to close.\n\n"
                "Your financial data is safe in your FinanceCollection folder.\n"
                "Please check Logs/app.log for technical details.",
            )
            root.destroy()
        except Exception:
            print(tb, file=sys.stderr)
        return 1


def _handle_tk_error(logger, app: tk.Tk, exc_type, exc_val, exc_tb) -> None:
    tb = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
    logger.error("Unhandled UI error:\n%s", tb)
    try:
        messagebox.showerror(
            "Unexpected Error",
            f"An unexpected error occurred:\n\n{exc_val}\n\n"
            "Details have been saved to Logs/app.log.",
            parent=app,
        )
    except Exception:
        print(tb, file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
