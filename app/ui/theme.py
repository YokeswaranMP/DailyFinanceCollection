"""Centralized theme, font scaling, colour palette, and ttk styling."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# ---------------------------------------------------------------------------
# Colour Palette (high contrast for elderly readability)
# ---------------------------------------------------------------------------
COLORS = {
    "sidebar_bg": "#1E293B",
    "sidebar_fg": "#F1F5F9",
    "sidebar_hover": "#334155",
    "sidebar_active": "#2563EB",
    "sidebar_active_fg": "#FFFFFF",
    "bg": "#F1F5F9",
    "card_bg": "#FFFFFF",
    "card_border": "#CBD5E1",
    "text": "#0F172A",
    "muted": "#475569",
    "primary": "#1D4ED8",
    "primary_hover": "#1E40AF",
    "success": "#15803D",
    "success_hover": "#166534",
    "success_bg": "#DCFCE7",
    "warning": "#B45309",
    "warning_bg": "#FEF08A",
    "warning_fg": "#713F12",
    "due_today_bg": "#FED7AA",
    "due_today_fg": "#7C2D12",
    "danger": "#B91C1C",
    "danger_hover": "#991B1B",
    "danger_bg": "#FECACA",
    "danger_fg": "#7F1D1D",
    "completed_bg": "#E5E7EB",
    "completed_fg": "#4B5563",
    "neutral_btn": "#E2E8F0",
    "neutral_btn_hover": "#CBD5E1",
    "header_bg": "#E2E8F0",
    "row_even": "#FFFFFF",
    "row_odd": "#F8FAFC",
    "input_bg": "#FFFFFF",
    "entry_active_bg": "#EFF6FF",
    "footer_bg": "#FFFFFF",
}

FONT_SCALES = {
    "Normal": {"body": 10, "small": 9, "button": 10, "heading": 15, "subheading": 12, "card_val": 17, "row_h": 28, "sidebar": 11},
    "Large": {"body": 12, "small": 10, "button": 11, "heading": 17, "subheading": 13, "card_val": 19, "row_h": 34, "sidebar": 12},
    "Extra Large": {"body": 13, "small": 11, "button": 12, "heading": 19, "subheading": 14, "card_val": 21, "row_h": 38, "sidebar": 13},
}

FONT_FAMILY = "DejaVu Sans"


def get_scale(text_size: str = "Normal") -> dict[str, int]:
    return FONT_SCALES.get(text_size, FONT_SCALES["Normal"])


def fonts(text_size: str = "Normal") -> dict[str, tuple]:
    s = get_scale(text_size)
    return {
        "body": (FONT_FAMILY, s["body"]),
        "body_bold": (FONT_FAMILY, s["body"], "bold"),
        "small": (FONT_FAMILY, s["small"]),
        "small_bold": (FONT_FAMILY, s["small"], "bold"),
        "button": (FONT_FAMILY, s["button"], "bold"),
        "heading": (FONT_FAMILY, s["heading"], "bold"),
        "subheading": (FONT_FAMILY, s["subheading"], "bold"),
        "card_val": (FONT_FAMILY, s["card_val"], "bold"),
        "sidebar": (FONT_FAMILY, s["sidebar"], "bold"),
    }


def apply_theme(root: tk.Tk, text_size: str = "Normal") -> dict[str, tuple]:
    """Configure ttk theme and styles cleanly for Linux Mint / X11."""
    s = get_scale(text_size)
    f = fonts(text_size)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=COLORS["bg"])
    root.option_add("*Font", f["body"])
    root.option_add("*TCombobox*Listbox.font", f["body"])

    style.configure(".", font=f["body"], background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Card.TFrame", background=COLORS["card_bg"], relief="solid", borderwidth=1)
    style.configure("Plain.TFrame", background=COLORS["bg"])
    style.configure("White.TFrame", background=COLORS["card_bg"])

    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=f["body"])
    style.configure("Card.TLabel", background=COLORS["card_bg"], foreground=COLORS["text"], font=f["body"])
    style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=f["small"])
    style.configure("CardMuted.TLabel", background=COLORS["card_bg"], foreground=COLORS["muted"], font=f["small"])
    style.configure("Heading.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=f["heading"])
    style.configure("Subheading.TLabel", background=COLORS["card_bg"], foreground=COLORS["text"], font=f["subheading"])
    style.configure("CardVal.TLabel", background=COLORS["card_bg"], foreground=COLORS["text"], font=f["card_val"])

    style.configure(
        "TButton",
        font=f["body_bold"],
        padding=(12, 7),
        background=COLORS["neutral_btn"],
        foreground=COLORS["text"],
        borderwidth=1,
        relief="solid",
    )
    style.map("TButton", background=[("active", COLORS["neutral_btn_hover"]), ("disabled", "#E2E8F0")])

    style.configure(
        "Primary.TButton",
        font=f["button"],
        padding=(14, 8),
        background=COLORS["primary"],
        foreground="#FFFFFF",
        borderwidth=0,
    )
    style.map("Primary.TButton", background=[("active", COLORS["primary_hover"]), ("disabled", "#93C5FD")])

    style.configure(
        "Success.TButton",
        font=f["button"],
        padding=(16, 10),
        background=COLORS["success"],
        foreground="#FFFFFF",
        borderwidth=0,
    )
    style.map("Success.TButton", background=[("active", COLORS["success_hover"]), ("disabled", "#86EFAC")])

    style.configure(
        "Danger.TButton",
        font=f["button"],
        padding=(12, 7),
        background=COLORS["danger"],
        foreground="#FFFFFF",
        borderwidth=0,
    )
    style.map("Danger.TButton", background=[("active", COLORS["danger_hover"]), ("disabled", "#FCA5A5")])

    style.configure("TEntry", padding=(6, 5), fieldbackground=COLORS["input_bg"], font=f["body"])
    style.configure("TCombobox", padding=(6, 5), fieldbackground=COLORS["input_bg"], font=f["body"])
    style.configure("TLabelframe", background=COLORS["card_bg"], bordercolor=COLORS["card_border"])
    style.configure("TLabelframe.Label", background=COLORS["card_bg"], foreground=COLORS["text"], font=f["body_bold"])

    style.configure(
        "Treeview",
        background=COLORS["card_bg"],
        fieldbackground=COLORS["card_bg"],
        foreground=COLORS["text"],
        rowheight=s["row_h"],
        font=f["body"],
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["header_bg"],
        foreground=COLORS["text"],
        font=f["body_bold"],
        padding=(6, 6),
        relief="flat",
    )
    style.map("Treeview", background=[("selected", "#BFDBFE")], foreground=[("selected", "#0F172A")])

    style.configure("TNotebook", background=COLORS["bg"])
    style.configure("TNotebook.Tab", font=f["body_bold"], padding=(12, 6))

    return f


def due_status_colors(due_status: str) -> tuple[str, str]:
    """Return (bg, fg) colours matching due status rules."""
    if due_status == "Overdue":
        return COLORS["danger_bg"], COLORS["danger_fg"]
    if due_status == "Due Today":
        return COLORS["due_today_bg"], COLORS["due_today_fg"]
    if due_status == "Due Soon":
        return COLORS["warning_bg"], COLORS["warning_fg"]
    if due_status == "Completed":
        return COLORS["completed_bg"], COLORS["completed_fg"]
    return COLORS["card_bg"], COLORS["text"]


def configure_treeview_status_tags(tree: ttk.Treeview) -> None:
    """Register standard due-status and reversal tags on a Treeview."""
    tree.tag_configure("even", background=COLORS["row_even"], foreground=COLORS["text"])
    tree.tag_configure("odd", background=COLORS["row_odd"], foreground=COLORS["text"])
    tree.tag_configure("due_soon", background=COLORS["warning_bg"], foreground=COLORS["warning_fg"])
    tree.tag_configure("due_today", background=COLORS["due_today_bg"], foreground=COLORS["due_today_fg"])
    tree.tag_configure("overdue", background=COLORS["danger_bg"], foreground=COLORS["danger_fg"])
    tree.tag_configure("completed", background=COLORS["completed_bg"], foreground=COLORS["completed_fg"])
    tree.tag_configure("reversed", background="#F3F4F6", foreground="#6B7280")
    tree.tag_configure("reversal", background="#FEE2E2", foreground="#B91C1C")
