"""Backup & Restore screen using verified SQLite online backups."""

from __future__ import annotations

import subprocess
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from app.backup import (
    archive_old_backups,
    create_backup,
    get_backup_status,
    inspect_backup_file,
    list_backups,
    restore_backup,
)
from app.config import ensure_dirs
from app.money import format_timestamp_display
from app.ui.theme import COLORS


def open_folder_in_os(path: Path) -> None:
    """Open a directory safely using xdg-open on Linux Mint."""
    path.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class BackupPage(ttk.Frame):
    """Backup management: Backup Now, Archive Old Backups, Open Folder, Backup List, Restore."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_backup_updated: Callable[[], None] | None = None,
        on_data_restored: Callable[[], None] | None = None,
    ):
        super().__init__(parent, style="Plain.TFrame", padding=14)
        self.on_backup_updated = on_backup_updated
        self.on_data_restored = on_data_restored
        self._path_map: dict[str, str] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        hdr = ttk.Frame(self, style="Plain.TFrame")
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Backup & Restore", style="Heading.TLabel").pack(side="left")

        # Status banner
        self.status_box = tk.Label(
            self, text="", anchor="w", justify="left", padx=12, pady=10,
            relief="solid", borderwidth=1, font=("DejaVu Sans", 10, "bold")
        )
        self.status_box.pack(fill="x", pady=(0, 10))

        # Action toolbar
        bar = ttk.Frame(self, style="Plain.TFrame")
        bar.pack(fill="x", pady=(0, 10))
        ttk.Button(bar, text="Backup Now", style="Success.TButton", command=self._backup_now).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Archive Old Backups (>30 days)", command=self._archive_old).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Open Backup Folder", command=self._open_folder).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Restore From File...", command=self._restore_from_browse).pack(side="right")
        ttk.Button(bar, text="Restore Selected Backup", style="Danger.TButton", command=self._restore_selected).pack(side="right", padx=(0, 8))

        # Backup list table
        card = tk.Frame(
            self, bg=COLORS["card_bg"], highlightbackground=COLORS["card_border"],
            highlightthickness=1, padx=6, pady=6
        )
        card.pack(fill="both", expand=True)

        cols = ("filename", "date", "size", "location")
        self.tree = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")
        for cid, label, w, anch in [
            ("filename", "Backup File", 360, "w"),
            ("date", "Created / Modified", 185, "center"),
            ("size", "Size", 100, "e"),
            ("location", "Folder / Type", 180, "center"),
        ]:
            self.tree.heading(cid, text=label)
            self.tree.column(cid, width=w, anchor=anch)

        vsb = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        ttk.Label(
            self,
            text="All backups use SQLite's online backup API and are verified with PRAGMA integrity_check. "
                 "Backups are never overwritten or automatically deleted.",
            style="Muted.TLabel",
            wraplength=980,
        ).pack(anchor="w", pady=(8, 0))

    def refresh(self) -> None:
        status = get_backup_status()
        if status.get("ok") and status.get("last_backup_at"):
            counts = status.get("counts", {})
            c_txt = (
                f"Customers: {counts.get('customers', '?')}  |  "
                f"Loans: {counts.get('loans', '?')}  |  "
                f"Collections: {counts.get('collections', '?')}"
            )
            self.status_box.config(
                text=f"✓ Last successful backup: {format_timestamp_display(status['last_backup_at'])}   "
                     f"({status.get('last_backup_file', '')})\n{c_txt}",
                bg=COLORS["success_bg"],
                fg="#14532D",
            )
        else:
            err = status.get("last_error") or "Backup missing or failed."
            self.status_box.config(
                text=f"⚠ Backup Warning: {err}",
                bg=COLORS["danger_bg"],
                fg=COLORS["danger_fg"],
            )

        backups = list_backups(include_archived=True)
        self.tree.delete(*self.tree.get_children())
        self._path_map = {}
        for idx, b in enumerate(backups):
            iid = str(idx)
            self._path_map[iid] = b["path"]
            size_kb = max(1, b["size_bytes"] // 1024)
            loc = "Archive" if b["is_archived"] else ("Safety Copy" if b["is_safety_copy"] else "Backup")
            self.tree.insert(
                "", "end", iid=iid,
                values=(b["filename"], format_timestamp_display(b["modified_at"]), f"{size_kb:,} KB", loc),
            )

    def _backup_now(self) -> None:
        try:
            res = create_backup(reason="manual")
            self.refresh()
            if self.on_backup_updated:
                self.on_backup_updated()
            messagebox.showinfo(
                "Backup Complete",
                f"Verified backup created:\n{res['last_backup_file']}\n\n"
                f"Customers: {res['counts'].get('customers', 0)}\n"
                f"Loans: {res['counts'].get('loans', 0)}\n"
                f"Collections: {res['counts'].get('collections', 0)}",
                parent=self,
            )
        except Exception as exc:
            self.refresh()
            if self.on_backup_updated:
                self.on_backup_updated()
            messagebox.showerror("Backup Failed", f"Could not create backup:\n{exc}", parent=self)

    def _archive_old(self) -> None:
        moved = archive_old_backups()
        self.refresh()
        if moved:
            messagebox.showinfo(
                "Archived Old Backups",
                f"Moved {len(moved)} backup file(s) older than 30 days to Backup/Archive/.",
                parent=self,
            )
        else:
            messagebox.showinfo(
                "Nothing to Archive",
                "No older backup files needed archiving. (The newest backup is always kept in Backup/.)",
                parent=self,
            )

    def _open_folder(self) -> None:
        try:
            open_folder_in_os(ensure_dirs()["backup_dir"])
        except Exception as exc:
            messagebox.showerror("Could Not Open Folder", str(exc), parent=self)

    def _restore_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select Backup", "Please select a backup file from the list to restore.", parent=self)
            return
        self._do_restore(Path(self._path_map[sel[0]]))

    def _restore_from_browse(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Select SQLite Backup File",
            initialdir=str(ensure_dirs()["backup_dir"]),
            filetypes=[("SQLite Backup", "*.db"), ("All Files", "*.*")],
        )
        if chosen:
            self._do_restore(Path(chosen))

    def _do_restore(self, path: Path) -> None:
        try:
            info = inspect_backup_file(path)
        except Exception as exc:
            messagebox.showerror(
                "Invalid Backup File",
                f"This file cannot be restored because verification failed:\n\n{exc}",
                parent=self,
            )
            return

        counts = info["counts"]
        ok = messagebox.askyesno(
            "Confirm Restore Database",
            f"Restore from backup:\n{info['filename']}\n\n"
            f"Records in this backup:\n"
            f"• Customers: {counts['customers']}\n"
            f"• Loans: {counts['loans']}\n"
            f"• Collections: {counts['collections']}\n\n"
            "A safety copy of your current database will be saved automatically before restoring.\n"
            "Do you want to proceed?",
            parent=self,
        )
        if not ok:
            return

        try:
            res = restore_backup(path)
            self.refresh()
            if self.on_backup_updated:
                self.on_backup_updated()
            if self.on_data_restored:
                self.on_data_restored()
            messagebox.showinfo(
                "Restore Successful",
                f"Database restored from {res['restored_from']}.\n"
                f"Safety copy created: {res['safety_copy'] or 'N/A'}\n\n"
                f"Current counts:\n"
                f"• Customers: {res['counts']['customers']}\n"
                f"• Loans: {res['counts']['loans']}\n"
                f"• Collections: {res['counts']['collections']}",
                parent=self,
            )
        except Exception as exc:
            messagebox.showerror(
                "Restore Failed",
                f"Restore could not be completed. Your existing database was NOT changed.\n\n{exc}",
                parent=self,
            )
