# Changelog

## 1.1.0 — 2026-12-29
- **Day-End Entry Sheet Performance & Alignment Overhaul:** Replaced the dual-canvas `tk.Label`/`tk.Entry` widget grid (1,200+ widgets for 100 loans) with a single native `ttk.Treeview` plus inline floating `tk.Entry` overlay. Eliminates header/column misalignment permanently, adds drag-to-resize column width persistence, debounced search, selected-row helper strip, and loads 100 active loans in ~29 ms.
- **New Report — Customer Date Matrix (All Customers):** Lists all customers vertically (both **Active** and **Archived/Inactive**) in route order with every single calendar date in the selected Week, Month, or Custom Date Range across the header — keeping dates with no entry strictly blank. Includes row totals, bottom date-wise column totals, and dedicated exports for **XLSX** (frozen panes, `=SUM()` formulas, blank cells), **CSV** (UTF-8 BOM), and **PDF** (landscape multi-band pagination repeating customer columns).
- Added unit and UI smoke tests covering the Customer Date Matrix report and exporters (`27/27` tests passing).

## 1.0.0 — 2026-12-28
- Initial production release of **Daily Finance Collection** offline desktop application.
- Integer-paise exact financial engine with strict `parse_rupees`, Indian `format_inr`, and PDF-safe `format_rs`.
- SQLite schema with foreign keys, unique constraints, immutability triggers, `loan_summary` view, and pre-migration backups.
- Contiguous customer route ordering (`add_customer(..., insert_after=...)`, `set_position`, Up/Down/Move to No.).
- Daily (100-day default) and Weekly (70-day default) loans with manual due dates and multiple loans per customer.
- Unified Day-End Entry Sheet with keyboard navigation, draft preservation across search/column edits, due status colour indicators, flexible persistent columns, atomic `SAVE ALL` transactions, duplicate token protection, and Manager PIN overpayment override.
- Printable 3/4/5-day Excel field collection template export (LibreOffice Calc landscape print-ready).
- Collection History with permanent audit trail and reason-required Reversal workflow.
- All 8 required reports with XLSX, UTF-8 BOM CSV, and ReportLab PDF exports.
- Safe SQLite online backup API, `.partial` verification, 30-day archive retention, restore with safety copy, 30-minute auto-backup, backup-on-close, and live status footer.
- Settings page with Shop Name, Text Size, default export preferences, column settings, PBKDF2-hashed Manager PIN management, and data folder access.
- Linux Mint `install.sh` and `run.sh` scripts, automated `unittest` suite, and `xvfb` UI smoke test.
