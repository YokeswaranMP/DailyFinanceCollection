# Daily Finance Collection

A complete, offline desktop application for managing daily and weekly money-lending collections on Linux Mint. Designed specifically for simplicity, financial accuracy, and safe daily use by non-technical users.

## Key Principles

- **100% Offline** — No web server, no cloud database, no internet required after installation.
- **Exact Money Storage** — All money is stored and calculated strictly as integer **paise** (zero floating-point rounding errors).
- **Safe History** — Collection entries can never be deleted or edited after saving. Corrections use **Reversal** entries that keep a permanent audit trail.
- **Separate Data Storage** — Your financial records live outside the program folder in `~/FinanceCollection/` (override with the `FINANCE_HOME` environment variable). Updating or reinstalling the app will never delete your data.

---

## Folder Layout

Program folder (`DailyFinanceCollection/`):
- `main.py`, `run.sh`, `install.sh`, `requirements.txt`
- `app/` — Core logic, SQLite database, backup engine, reports, exporters, and UI
- `tests/` — Automated `unittest` suite and `xvfb` UI smoke test

User data folder (`~/FinanceCollection/`):
- `Data/finance.db` — Primary SQLite database
- `Data/backup_status.json` — Backup status footer metadata
- `Backup/Finance_Backup_YYYY-MM-DD.db` — Verified online SQLite backups
- `Backup/Archive/` — Older backups (>30 days, never deleted automatically)
- `Exports/` — Default destination for exported Excel, CSV, and PDF files
- `Logs/app.log` — Error logs (never contains plaintext Manager PIN)

---

## Installation (Linux Mint)

Open a terminal inside the `DailyFinanceCollection` folder and run:

```bash
chmod +x install.sh run.sh
./install.sh
```

The installer will:
1. Install `python3`, `python3-venv`, `python3-pip`, and `python3-tk`.
2. Create an isolated `.venv` virtual environment.
3. Install `openpyxl` (Excel) and `reportlab` (PDF).
4. Create Desktop and Application Menu shortcuts pointing to `run.sh` (and mark the Desktop launcher trusted where supported).
5. Run the automated unit test suite to verify everything works.

## First Launch

Double-click **Daily Finance Collection** on your Desktop (or run `./run.sh`).

On first launch:
- `~/FinanceCollection/` directories are created automatically.
- `finance.db` is created with all tables, constraints, triggers, and views.
- The default **Manager PIN** is set to **`1234`** (stored as a salted PBKDF2-HMAC-SHA256 hash). Change it anytime in **Settings**.
- A verified initial backup is created automatically.

---

## Daily Use Guide

### 1. Adding Customers
Open **3. Customers** → click **+ Add New Customer**.
- Enter **Account Number** (required and unique), **Customer Name**, **Business**, **Place**, **Phone**, and optional **Notes**.
- Choose **Place in Daily Route**: at the end, at the beginning (No. 1), or immediately after an existing customer.
- Use **▲ Up**, **▼ Down**, or **Move to No.** anytime to adjust physical route order. Route numbers stay contiguous (`1, 2, 3...`).
- Customers with loan/collection history cannot be deleted; use **Archive Customer** instead so all reports remain intact.

### 2. Adding Loans
Open **4. Loans** → click **+ Add New Loan** (or select a customer in **Customers** and click **Add Loan**).
- Pick the customer using the searchable selector (search by name, account number, business, or place).
- **Total Given** and **Total Payable** are stored separately. If Total Payable is less than Total Given, you will be asked to confirm.
- Choose **Daily** (default due date = Start Date + **100 days**) or **Weekly** (default due date = Start Date + **70 days**). You can manually change the due date anytime.
- Editing unrelated loan fields will never change the due date automatically.

### 3. Day-End Collection Entry (Primary Screen)
Open **2. Day-End Entry Sheet** (or click **OPEN DAY-END ENTRY SHEET** on the Dashboard).
- This is the **only** screen for entering daily collections.
- All active loans appear in your physical route order. Multiple active loans for the same customer appear separately.
- Colour indicators show loan status (with text labels in the **Due Status** column):
  - **Normal**: >7 days remaining (white)
  - **Due Soon**: 1–7 days remaining (yellow)
  - **Due Today**: due date is today with positive balance (orange-yellow)
  - **Overdue**: past due date with positive balance (red)
  - **Completed**: balance is ₹0 or less (grey; never marked overdue)
- Type amounts directly into **Amount Received**. Use **Enter** or **↓** to move down, **↑** to move up, and **Tab** across columns.
- Searching, hiding, reordering, or resizing columns **never erases** what you have already typed.
- Click the big green **SAVE ALL** button:
  - Every row is validated before anything is saved (all-or-nothing transaction).
  - Future dates and dates before a loan's start date are refused.
  - Amounts above the outstanding balance require warning confirmation + **Manager PIN** override.
  - Double-clicks cannot create duplicate entries (unique entry tokens).

### 4. Printable Collection Templates (Excel)
In **2. Day-End Entry Sheet**, click **Download Template (Excel)**.
- Choose **Starting Date** and **3, 4, or 5 Days**.
- Optionally add, remove, reorder, or resize columns (Phone, Loan Number, Loan Balance, Due Date, Collection Frequency, Remarks).
- Generates a landscape, LibreOffice Calc–compatible `.xlsx` sheet with generous writing height, borders, bold headers, repeated headers on every printed page, frozen panes, INR formatting, and text-formatted account numbers.
- **Note:** This is strictly a printable field collection sheet. There is no Excel/CSV import feature.

### 5. Reversing a Mistaken Collection
Open **5. Collection History**, select the payment entry, and click **Reverse Selected Collection**.
- Enter a mandatory reason and confirm.
- A negative **Reversal** entry is added on the same date.
- The original entry is preserved (marked **Reversed** in grey) and the reversal appears in red.
- The loan balance is recalculated automatically and a completed loan is reopened if its balance becomes positive again.

### 6. Reports & Exports
Open **6. Reports** to view:
1. Collection by Date
2. Customer-wise Collection
3. Business-wise Collection
4. Place-wise Collection
5. Outstanding Balance
6. Completed Loans
7. Customer Detailed Report (search by Account No, Loan No, or Name; 4-section XLSX export)
8. Customer Count Report (Total, New Added by `created_at`, Active, Archived — distinct customers)

Export any report to **Excel (XLSX)**, **CSV (UTF-8 with BOM for LibreOffice)**, or **PDF (ReportLab with `Rs.` formatting and page numbers)**.

---

## Backup & Restore

- **Automatic Backups:** At startup (if today's backup is missing), every 30 minutes while running, and on close if data changed.
- **Safe Method:** Always uses SQLite's online `backup()` API, writes to a `.partial` file, runs `PRAGMA integrity_check`, checks required tables and row counts, and only then renames to the final filename. Existing backups are never overwritten.
- **Retention:** Keeps recent backups (30 days) in `Backup/`; older backups can be moved to `Backup/Archive/` and are never deleted automatically.
- **Restore:** Open **7. Backup & Restore**, select a backup file, inspect verified record counts, and confirm. A safety copy of your current database is automatically saved before restoring, and corrupt/unrelated files are rejected safely.
- **Footer Indicator:** Every screen shows a green timestamp when healthy or a red warning if a backup is missing or failed.

---

## Updating the Application

To update to a newer version:
1. Close the application.
2. Replace only the program folder (`DailyFinanceCollection/`).
3. Do **not** touch `~/FinanceCollection/`.
4. Run `./install.sh` (or `./run.sh`). Any database migrations automatically create a pre-migration backup first.

---

## Troubleshooting

- **App won't open (`No module named tkinter`)**: Run `sudo apt-get install python3-tk`.
- **Forgot where data is stored**: Check **8. Settings → Data Storage Location** and click **Open Data Folder**.
- **Check error logs**: Open `~/FinanceCollection/Logs/app.log`.
- **Exported PDF shows `Rs.` instead of `₹`**: Intentional, so standard built-in PDF fonts render currency clearly on every Linux system without missing glyph boxes.
- **Run tests manually**:
  ```bash
  .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v
  xvfb-run -a .venv/bin/python tests/smoke_ui.py
  ```
