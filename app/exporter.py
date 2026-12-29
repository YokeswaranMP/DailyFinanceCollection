"""Excel (openpyxl), CSV (UTF-8 BOM), and PDF (ReportLab) export generators."""

from __future__ import annotations

import csv
import datetime as dt
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape, portrait
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import ensure_dirs
from app.money import (
    format_date,
    format_inr,
    format_rs,
    format_short_date,
    iso_to_date,
    paise_to_excel_number,
    parse_any_date,
)
from app.services import get_day_end_sheet_rows, get_setting

INR_EXCEL_FMT = '₹#,##,##0.00;-[Red]₹#,##,##0.00;"-"'
INR_EXCEL_WHOLE_FMT = '₹#,##,##0;-[Red]₹#,##,##0;"-"'

_THIN = Side(border_style="thin", color="333333")
_MED = Side(border_style="medium", color="000000")
_BORDER_CELL = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_BORDER_HEADER = Border(left=_THIN, right=_THIN, top=_MED, bottom=_MED)
_BORDER_TOTAL = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_MED)
_FILL_HEADER = PatternFill(start_color="E8ECF0", end_color="E8ECF0", fill_type="solid")
_FILL_SECTION = PatternFill(start_color="D9E2EC", end_color="D9E2EC", fill_type="solid")
_FILL_TOTAL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text.strip())
    return cleaned.strip("_") or "export"


def _default_export_path(stem: str, ext: str) -> Path:
    exports_dir = ensure_dirs()["exports_dir"]
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return exports_dir / f"{_safe_filename(stem)}_{stamp}.{ext}"


def _excel_inr_format(amount_paise: int | None) -> str:
    if amount_paise is not None and int(amount_paise) % 100 != 0:
        return INR_EXCEL_FMT
    return INR_EXCEL_WHOLE_FMT


def _auto_fit_columns(ws, min_width: int = 8, max_width: int = 40, skip_widths: set[int] | None = None) -> None:
    skip = skip_widths or set()
    for col_idx in range(1, ws.max_column + 1):
        if col_idx in skip:
            continue
        col_letter = get_column_letter(col_idx)
        max_len = min_width
        for row_idx in range(1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None:
                continue
            s = str(val)
            if len(s) > max_len:
                max_len = len(s)
        ws.column_dimensions[col_letter].width = min(max_width, max(min_width, max_len + 3))


# ---------------------------------------------------------------------------
# 1. Printable Field Collection Template (3, 4, or 5 days) — NOT for import
# ---------------------------------------------------------------------------

def generate_template_dates(start_date: str, num_days: int) -> list[str]:
    """Generate consecutive ISO date strings for printable template export."""
    if int(num_days) not in (3, 4, 5):
        raise ValueError("Number of days must be 3, 4, or 5.")
    start_dt = iso_to_date(parse_any_date(start_date))
    return [(start_dt + dt.timedelta(days=i)).isoformat() for i in range(int(num_days))]


def export_collection_template(
    *,
    start_date: str,
    num_days: int,
    columns: list[dict[str, Any]],
    output_path: str | Path | None = None,
    shop_name: str | None = None,
    rows: list[dict[str, Any]] | None = None,
) -> Path:
    """Export a LibreOffice-ready printable Excel collection template sheet."""
    dates = generate_template_dates(start_date, num_days)
    visible_cols = [c for c in columns if c.get("visible", True)]
    if not visible_cols:
        raise ValueError("At least one column must be visible in the printable template.")

    if rows is None:
        rows, _ = get_day_end_sheet_rows(dates[0])

    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(
        f"Collection_Sheet_{dates[0]}_{num_days}Days", "xlsx"
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Collection Sheet"

    total_cols = len(visible_cols) + len(dates)
    last_col_letter = get_column_letter(total_cols)

    # Title banner (Rows 1–2)
    ws.merge_cells(f"A1:{last_col_letter}1")
    title_cell = ws["A1"]
    title_cell.value = s_name or "Daily Finance Collection"
    title_cell.font = Font(name="Calibri", size=15, bold=True)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(f"A2:{last_col_letter}2")
    sub_cell = ws["A2"]
    sub_cell.value = (
        f"Field Collection Sheet  |  {format_date(dates[0])} to {format_date(dates[-1])} "
        f"({num_days} Days)  |  Total Active Loans: {len(rows)}"
    )
    sub_cell.font = Font(name="Calibri", size=10, italic=True)
    sub_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 18

    # Header row (Row 4)
    header_row = 4
    ws.row_dimensions[3].height = 6
    ws.row_dimensions[header_row].height = 30

    col_idx = 1
    for col in visible_cols:
        cell = ws.cell(row=header_row, column=col_idx, value=col["label"])
        cell.font = Font(name="Calibri", size=11, bold=True)
        cell.fill = _FILL_HEADER
        cell.border = _BORDER_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col_idx)].width = max(6, int(col.get("width", 14)))
        col_idx += 1

    date_start_col = col_idx
    for d_iso in dates:
        cell = ws.cell(row=header_row, column=col_idx, value=format_short_date(d_iso))
        cell.font = Font(name="Calibri", size=11, bold=True)
        cell.fill = _FILL_HEADER
        cell.border = _BORDER_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col_idx)].width = 14
        col_idx += 1

    # Field mapping
    field_key_map = {
        "sno": lambda r, i: i,
        "account_no": lambda r, i: str(r.get("account_no", "")),
        "customer_name": lambda r, i: str(r.get("customer_name", "")),
        "place": lambda r, i: str(r.get("place", "")),
        "business": lambda r, i: str(r.get("business", "")),
        "loan_total": lambda r, i: paise_to_excel_number(r.get("loan_total_paise", 0)),
        "loan_balance": lambda r, i: paise_to_excel_number(r.get("loan_balance_paise", 0)),
        "due_date": lambda r, i: format_date(r.get("due_date", "")),
        "frequency": lambda r, i: str(r.get("frequency", "")),
        "phone": lambda r, i: str(r.get("phone", "")),
        "loan_number": lambda r, i: str(r.get("loan_number", "")),
        "remarks": lambda r, i: "",
    }
    money_ids = {"loan_total", "loan_balance"}
    center_ids = {"sno", "due_date", "frequency", "loan_number"}
    text_ids = {"account_no", "phone"}

    # Data rows
    data_start_row = header_row + 1
    current_row = data_start_row
    for idx, r in enumerate(rows, start=1):
        ws.row_dimensions[current_row].height = 28  # Generous space for handwriting
        c_i = 1
        for col in visible_cols:
            cid = col["id"]
            val = field_key_map.get(cid, lambda _r, _i: "")(r, idx)
            cell = ws.cell(row=current_row, column=c_i, value=val)
            cell.font = Font(name="Calibri", size=11)
            cell.border = _BORDER_CELL
            if cid in text_ids:
                cell.number_format = "@"
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif cid in money_ids:
                paise_val = r.get("loan_total_paise" if cid == "loan_total" else "loan_balance_paise", 0)
                cell.number_format = _excel_inr_format(paise_val)
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif cid in center_ids:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            c_i += 1

        # Blank handwritten date columns
        for _ in dates:
            cell = ws.cell(row=current_row, column=c_i, value=None)
            cell.font = Font(name="Calibri", size=11)
            cell.border = _BORDER_CELL
            cell.number_format = INR_EXCEL_WHOLE_FMT
            cell.alignment = Alignment(horizontal="right", vertical="center")
            c_i += 1
        current_row += 1

    # Totals row at bottom for manual tallying
    total_row_idx = current_row
    ws.row_dimensions[total_row_idx].height = 26
    for c_i in range(1, total_cols + 1):
        cell = ws.cell(row=total_row_idx, column=c_i)
        cell.font = Font(name="Calibri", size=11, bold=True)
        cell.fill = _FILL_TOTAL
        cell.border = _BORDER_TOTAL
        if c_i == 1:
            cell.value = "TOTAL"
            cell.alignment = Alignment(horizontal="center", vertical="center")
        elif c_i >= date_start_col and rows:
            col_ltr = get_column_letter(c_i)
            cell.value = f"=SUM({col_ltr}{data_start_row}:{col_ltr}{total_row_idx - 1})"
            cell.number_format = INR_EXCEL_WHOLE_FMT
            cell.alignment = Alignment(horizontal="right", vertical="center")

    # Also sum Loan Total / Loan Balance if present in visible columns
    for idx_col, col in enumerate(visible_cols, start=1):
        if col["id"] in money_ids and rows:
            col_ltr = get_column_letter(idx_col)
            cell = ws.cell(row=total_row_idx, column=idx_col)
            cell.value = f"=SUM({col_ltr}{data_start_row}:{col_ltr}{total_row_idx - 1})"
            cell.number_format = INR_EXCEL_WHOLE_FMT
            cell.alignment = Alignment(horizontal="right", vertical="center")

    # Freeze headers & print settings for LibreOffice Calc
    ws.freeze_panes = f"A{data_start_row}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"1:{header_row}"
    ws.print_area = f"A1:{last_col_letter}{total_row_idx}"
    ws.page_margins.left = 0.3
    ws.page_margins.right = 0.3
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4
    ws.page_margins.header = 0.2
    ws.page_margins.footer = 0.2
    ws.oddFooter.right.text = "Page &P of &N"
    ws.oddFooter.left.text = "Generated by Daily Finance Collection"

    wb.save(str(out))
    return out


# ---------------------------------------------------------------------------
# 2. Customer Detailed Report Excel Export
# ---------------------------------------------------------------------------

def export_customer_detailed_xlsx(
    detail: dict[str, Any],
    *,
    output_path: str | Path | None = None,
    shop_name: str | None = None,
) -> Path:
    """Export Customer Detailed Report into a structured 4-section XLSX workbook."""
    cust = detail["customer"]
    loans = detail["loans"]
    history = detail["history"]
    summary = detail["summary"]

    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(
        f"Customer_Report_{cust.get('account_no') or cust.get('id')}_{cust.get('name', '')}",
        "xlsx",
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Report"
    max_col = 9
    last_ltr = get_column_letter(max_col)

    def section_header(row_idx: int, text: str) -> int:
        ws.merge_cells(f"A{row_idx}:{last_ltr}{row_idx}")
        c = ws.cell(row=row_idx, column=1, value=text)
        c.font = Font(name="Calibri", size=11, bold=True)
        c.fill = _FILL_SECTION
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[row_idx].height = 22
        return row_idx + 1

    # Main Title
    ws.merge_cells(f"A1:{last_ltr}1")
    t_cell = ws["A1"]
    t_cell.value = f"{s_name} — Customer Detailed Report"
    t_cell.font = Font(name="Calibri", size=14, bold=True)
    t_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(f"A2:{last_ltr}2")
    st_cell = ws["A2"]
    st_cell.value = f"Report Date: {format_date(detail.get('ref_date'))}"
    st_cell.font = Font(name="Calibri", size=10, italic=True)
    st_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 18

    r = 4
    # Section 1: Customer Information
    r = section_header(r, "1. CUSTOMER INFORMATION")
    info_pairs = [
        ("Account Number", str(cust.get("account_no", "")), "text"),
        ("Customer Name", str(cust.get("name", "")), "str"),
        ("Business", str(cust.get("business", "")), "str"),
        ("Place", str(cust.get("place", "")), "str"),
        ("Phone", str(cust.get("phone", "")), "text"),
        ("Status", str(cust.get("status", "")), "str"),
    ]
    for label, val, kind in info_pairs:
        lc = ws.cell(row=r, column=1, value=label)
        lc.font = Font(name="Calibri", size=10, bold=True)
        lc.fill = _FILL_TOTAL
        lc.border = _BORDER_CELL
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.cell(row=r, column=2).border = _BORDER_CELL

        vc = ws.cell(row=r, column=3, value=val)
        vc.font = Font(name="Calibri", size=10)
        vc.border = _BORDER_CELL
        if kind == "text":
            vc.number_format = "@"
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=max_col)
        for ci in range(4, max_col + 1):
            ws.cell(row=r, column=ci).border = _BORDER_CELL
        ws.row_dimensions[r].height = 20
        r += 1

    r += 1
    # Section 2: Loan Information
    r = section_header(r, "2. LOAN INFORMATION")
    loan_headers = [
        "Loan No", "Frequency", "Start Date", "Due Date",
        "Total Given", "Total Payable", "Total Collected", "Balance", "Status",
    ]
    ws.row_dimensions[r].height = 24
    for ci, h in enumerate(loan_headers, start=1):
        c = ws.cell(row=r, column=ci, value=h)
        c.font = Font(name="Calibri", size=10, bold=True)
        c.fill = _FILL_HEADER
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
    r += 1

    loan_start = r
    for l in loans:
        vals = [
            (str(l["loan_number"]), "@", "center"),
            (str(l["collection_frequency"]), "@", "center"),
            (format_date(l["start_date"]), "@", "center"),
            (format_date(l["due_date"]), "@", "center"),
            (paise_to_excel_number(l["given_paise"]), _excel_inr_format(l["given_paise"]), "right"),
            (paise_to_excel_number(l["payable_paise"]), _excel_inr_format(l["payable_paise"]), "right"),
            (paise_to_excel_number(l["total_collected_paise"]), _excel_inr_format(l["total_collected_paise"]), "right"),
            (paise_to_excel_number(l["balance_paise"]), _excel_inr_format(l["balance_paise"]), "right"),
            (str(l["loan_status"]), "@", "center"),
        ]
        for ci, (val, fmt, align) in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=ci, value=val)
            cell.font = Font(name="Calibri", size=10)
            cell.border = _BORDER_CELL
            cell.number_format = fmt
            cell.alignment = Alignment(horizontal=align, vertical="center")
        ws.row_dimensions[r].height = 20
        r += 1

    if loans:
        ws.cell(row=r, column=1, value="TOTAL").font = Font(name="Calibri", size=10, bold=True)
        for ci in range(1, max_col + 1):
            c = ws.cell(row=r, column=ci)
            c.fill = _FILL_TOTAL
            c.border = _BORDER_TOTAL
            c.font = Font(name="Calibri", size=10, bold=True)
        for ci in (5, 6, 7, 8):
            col_l = get_column_letter(ci)
            c = ws.cell(row=r, column=ci, value=f"=SUM({col_l}{loan_start}:{col_l}{r - 1})")
            c.number_format = INR_EXCEL_WHOLE_FMT
            c.alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[r].height = 22
        r += 1

    r += 1
    # Section 3: Collection History
    r = section_header(r, "3. COLLECTION HISTORY")
    hist_headers = [
        "S.No", "Date", "Loan No", "Amount", "Entry Type", "Reversal Status", "Remarks", "", ""
    ]
    ws.row_dimensions[r].height = 24
    for ci in range(1, 8):
        c = ws.cell(row=r, column=ci, value=hist_headers[ci - 1])
        c.font = Font(name="Calibri", size=10, bold=True)
        c.fill = _FILL_HEADER
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=max_col)
    for ci in (8, 9):
        ws.cell(row=r, column=ci).fill = _FILL_HEADER
        ws.cell(row=r, column=ci).border = _BORDER_HEADER
    r += 1

    hist_start = r
    for idx, h in enumerate(history, start=1):
        rev_status = "Reversed" if h["reversed"] else ("Reversal Entry" if h["kind"] == "Reversal" else "Active")
        vals = [
            (idx, "0", "center"),
            (format_date(h["collection_date"]), "@", "center"),
            (str(h["loan_number"]), "@", "center"),
            (paise_to_excel_number(h["amount_paise"]), _excel_inr_format(h["amount_paise"]), "right"),
            (str(h["kind"]), "@", "center"),
            (rev_status, "@", "center"),
            (str(h.get("remarks", "")), "@", "left"),
        ]
        for ci, (val, fmt, align) in enumerate(vals, start=1):
            c = ws.cell(row=r, column=ci, value=val)
            c.font = Font(name="Calibri", size=10)
            c.border = _BORDER_CELL
            c.number_format = fmt
            c.alignment = Alignment(horizontal=align, vertical="center", wrap_text=(ci == 7))
            if h["kind"] == "Reversal":
                c.font = Font(name="Calibri", size=10, color="B91C1C")
            elif h["reversed"]:
                c.font = Font(name="Calibri", size=10, color="6B7280")
        ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=max_col)
        for ci in (8, 9):
            ws.cell(row=r, column=ci).border = _BORDER_CELL
        ws.row_dimensions[r].height = 20
        r += 1

    if history:
        for ci in range(1, max_col + 1):
            c = ws.cell(row=r, column=ci)
            c.fill = _FILL_TOTAL
            c.border = _BORDER_TOTAL
            c.font = Font(name="Calibri", size=10, bold=True)
        ws.cell(row=r, column=1, value="NET TOTAL").alignment = Alignment(horizontal="center")
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        tot_cell = ws.cell(row=r, column=4, value=f"=SUM(D{hist_start}:D{r - 1})")
        tot_cell.number_format = INR_EXCEL_WHOLE_FMT
        tot_cell.alignment = Alignment(horizontal="right", vertical="center")
        ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=max_col)
        ws.row_dimensions[r].height = 22
        r += 1
    else:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=max_col)
        c = ws.cell(row=r, column=1, value="No collection entries found for this customer.")
        c.font = Font(name="Calibri", size=10, italic=True)
        c.alignment = Alignment(horizontal="center", vertical="center")
        r += 1

    r += 1
    # Section 4: Financial Summary
    r = section_header(r, "4. FINANCIAL SUMMARY")
    summary_rows = [
        ("Total Given", summary["total_given_paise"], True),
        ("Total Payable", summary["total_payable_paise"], True),
        ("Total Collected (Net)", summary["total_collected_paise"], True),
        ("Outstanding Balance", summary["outstanding_balance_paise"], True),
        ("Number of Collection Entries", summary["entry_count"], False),
    ]
    for label, val, is_money in summary_rows:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        lc = ws.cell(row=r, column=1, value=label)
        lc.font = Font(name="Calibri", size=10, bold=True)
        lc.fill = _FILL_TOTAL
        for ci in (1, 2, 3):
            ws.cell(row=r, column=ci).border = _BORDER_CELL

        vc = ws.cell(row=r, column=4, value=paise_to_excel_number(val) if is_money else val)
        vc.font = Font(name="Calibri", size=11, bold=True)
        vc.number_format = _excel_inr_format(val) if is_money else "0"
        vc.alignment = Alignment(horizontal="right", vertical="center")
        ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=5)
        for ci in (4, 5):
            ws.cell(row=r, column=ci).border = _BORDER_CELL
        ws.row_dimensions[r].height = 22
        r += 1

    ws.freeze_panes = "A4"
    _auto_fit_columns(ws, min_width=11, max_width=32)
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.oddFooter.right.text = "Page &P of &N"

    wb.save(str(out))
    return out


# ---------------------------------------------------------------------------
# 3. Generic Report Exporters (XLSX, CSV UTF-8 BOM, PDF ReportLab)
# ---------------------------------------------------------------------------

def export_report_xlsx(
    title: str,
    columns: list[dict[str, Any]],
    rows: list[list[Any]],
    *,
    total_row: list[Any] | None = None,
    subtitle: str = "",
    output_path: str | Path | None = None,
    shop_name: str | None = None,
) -> Path:
    """Export any tabular report to a formatted XLSX file.

    columns items: {"label": str, "type": "text"|"money"|"int"|"date"|"str", "align": "left"|"right"|"center"}
    For "money" columns, cell values are integer paise.
    """
    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(title, "xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = _safe_filename(title)[:31]
    n_cols = max(1, len(columns))
    last_ltr = get_column_letter(n_cols)

    ws.merge_cells(f"A1:{last_ltr}1")
    t1 = ws["A1"]
    t1.value = f"{s_name} — {title}"
    t1.font = Font(name="Calibri", size=14, bold=True)
    t1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(f"A2:{last_ltr}2")
    t2 = ws["A2"]
    t2.value = subtitle or f"Generated on {dt.datetime.now().strftime('%d-%m-%Y %I:%M %p')}"
    t2.font = Font(name="Calibri", size=10, italic=True)
    t2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 18

    header_row = 4
    ws.row_dimensions[header_row].height = 24
    for ci, col in enumerate(columns, start=1):
        c = ws.cell(row=header_row, column=ci, value=col["label"])
        c.font = Font(name="Calibri", size=10, bold=True)
        c.fill = _FILL_HEADER
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    r_idx = header_row + 1
    for row_vals in rows:
        ws.row_dimensions[r_idx].height = 20
        for ci, (col, val) in enumerate(zip(columns, row_vals), start=1):
            ctype = col.get("type", "str")
            align = col.get("align", "right" if ctype in ("money", "int") else "left")
            if ctype == "money" and val is not None and val != "":
                cell = ws.cell(row=r_idx, column=ci, value=paise_to_excel_number(int(val)))
                cell.number_format = _excel_inr_format(int(val))
            elif ctype == "text":
                cell = ws.cell(row=r_idx, column=ci, value="" if val is None else str(val))
                cell.number_format = "@"
            elif ctype == "int" and val is not None and val != "":
                cell = ws.cell(row=r_idx, column=ci, value=int(val))
                cell.number_format = "0"
            else:
                cell = ws.cell(row=r_idx, column=ci, value="" if val is None else str(val))
            cell.font = Font(name="Calibri", size=10)
            cell.border = _BORDER_CELL
            cell.alignment = Alignment(horizontal=align, vertical="center")
        r_idx += 1

    if total_row is not None:
        ws.row_dimensions[r_idx].height = 22
        for ci, (col, val) in enumerate(zip(columns, total_row), start=1):
            ctype = col.get("type", "str")
            align = col.get("align", "right" if ctype in ("money", "int") else "left")
            if ctype == "money" and isinstance(val, int):
                cell = ws.cell(row=r_idx, column=ci, value=paise_to_excel_number(val))
                cell.number_format = _excel_inr_format(val)
            elif ctype == "int" and isinstance(val, int):
                cell = ws.cell(row=r_idx, column=ci, value=val)
                cell.number_format = "0"
            else:
                cell = ws.cell(row=r_idx, column=ci, value="" if val is None else str(val))
            cell.font = Font(name="Calibri", size=10, bold=True)
            cell.fill = _FILL_TOTAL
            cell.border = _BORDER_TOTAL
            cell.alignment = Alignment(horizontal=align, vertical="center")

    ws.freeze_panes = f"A{header_row + 1}"
    _auto_fit_columns(ws, min_width=10, max_width=36)
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if n_cols >= 6 else ws.ORIENTATION_PORTRAIT
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"1:{header_row}"
    ws.oddFooter.right.text = "Page &P of &N"

    wb.save(str(out))
    return out


def export_report_csv(
    title: str,
    columns: list[dict[str, Any]],
    rows: list[list[Any]],
    *,
    total_row: list[Any] | None = None,
    subtitle: str = "",
    output_path: str | Path | None = None,
) -> Path:
    """Export any tabular report as UTF-8 with BOM CSV compatible with LibreOffice Calc."""
    out = Path(output_path) if output_path else _default_export_path(title, "csv")
    out.parent.mkdir(parents=True, exist_ok=True)

    def _fmt(col: dict[str, Any], val: Any) -> str:
        if val is None or val == "":
            return ""
        if col.get("type") == "money" and isinstance(val, int):
            return format_inr(val)
        return str(val)

    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([col["label"] for col in columns])
        for row_vals in rows:
            writer.writerow([_fmt(col, val) for col, val in zip(columns, row_vals)])
        if total_row is not None:
            writer.writerow([_fmt(col, val) for col, val in zip(columns, total_row)])
    return out


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding 'Page X of Y' footer to every PDF page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(num_pages)
            super().showPage()
        super().save()

    def _draw_page_number(self, page_count: int):
        width, _ = self._pagesize
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#475569"))
        self.drawString(12 * mm, 8 * mm, "Daily Finance Collection (Offline)")
        self.drawRightString(width - 12 * mm, 8 * mm, f"Page {self._pageNumber} of {page_count}")
        self.restoreState()


def export_report_pdf(
    title: str,
    columns: list[dict[str, Any]],
    rows: list[list[Any]],
    *,
    total_row: list[Any] | None = None,
    subtitle: str = "",
    output_path: str | Path | None = None,
    shop_name: str | None = None,
) -> Path:
    """Export any tabular report as PDF using ReportLab with ASCII 'Rs.' formatting."""
    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(title, "pdf")
    out.parent.mkdir(parents=True, exist_ok=True)

    page_size = landscape(A4) if len(columns) >= 5 else portrait(A4)
    doc = SimpleDocTemplate(
        str(out),
        pagesize=page_size,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        alignment=1,
        spaceAfter=2,
        textColor=colors.HexColor("#0F172A"),
    )
    sub_style = ParagraphStyle(
        "ReportSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        alignment=1,
        spaceAfter=8,
        textColor=colors.HexColor("#475569"),
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=10.5,
    )

    def _fmt_pdf(col: dict[str, Any], val: Any) -> str:
        if val is None or val == "":
            return ""
        if col.get("type") == "money" and isinstance(val, int):
            return format_rs(val)
        # Replace ₹ with Rs. in case any text value contains ₹.
        return str(val).replace("₹", "Rs. ")

    table_data: list[list[Any]] = [[col["label"] for col in columns]]
    for row_vals in rows:
        formatted_row = []
        for col, val in zip(columns, row_vals):
            txt = _fmt_pdf(col, val)
            if col.get("type") in ("money", "int"):
                formatted_row.append(txt)
            else:
                formatted_row.append(Paragraph(txt.replace("&", "&amp;").replace("<", "&lt;"), cell_style))
        table_data.append(formatted_row)

    if total_row is not None:
        table_data.append([_fmt_pdf(col, val) for col, val in zip(columns, total_row)])

    # Equal proportional widths filling usable page width
    usable_width = page_size[0] - 24 * mm
    weights = [float(col.get("pdf_weight", 1.2 if col.get("type") == "money" else 1.0)) for col in columns]
    total_w = sum(weights) or 1.0
    col_widths = [(w / total_w) * usable_width for w in weights]

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 1), (-1, -1), 8.5),
        ("TOPPADDING", (0, 1), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 4),
    ]
    for ci, col in enumerate(columns):
        if col.get("type") in ("money", "int"):
            style_cmds.append(("ALIGN", (ci, 1), (ci, -1), "RIGHT"))
        elif col.get("align") == "center":
            style_cmds.append(("ALIGN", (ci, 1), (ci, -1), "CENTER"))

    if total_row is not None:
        style_cmds.extend([
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("LINEABOVE", (0, -1), (-1, -1), 1.0, colors.HexColor("#334155")),
        ])

    tbl.setStyle(TableStyle(style_cmds))

    story = [
        Paragraph(s_name.replace("₹", "Rs. "), title_style),
        Paragraph(
            f"{title.replace('₹', 'Rs. ')}"
            + (f" — {subtitle.replace('₹', 'Rs. ')}" if subtitle else ""),
            sub_style,
        ),
        Spacer(1, 2 * mm),
        tbl,
    ]
    doc.build(story, canvasmaker=_NumberedCanvas)
    return out


# ---------------------------------------------------------------------------
# 4. Customer Date Matrix Exporters (XLSX, CSV UTF-8 BOM, PDF ReportLab)
# ---------------------------------------------------------------------------

def export_customer_matrix_xlsx(
    matrix: dict[str, Any],
    *,
    output_path: str | Path | None = None,
    shop_name: str | None = None,
) -> Path:
    """Export All-Customer Date Matrix as a formatted, LibreOffice-ready XLSX register.

    Dates with no entry remain truly blank cells. Customer details and header rows
    are frozen for easy scrolling.
    """
    dates: list[str] = matrix["dates"]
    rows: list[dict[str, Any]] = matrix["rows"]
    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(
        f"Customer_Date_Matrix_{matrix['date_from']}_to_{matrix['date_to']}", "xlsx"
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Date Matrix"

    fixed_headers = [
        ("S.No", 6, "center"),
        ("Acc.No", 12, "left"),
        ("Customer Name", 24, "left"),
        ("Business", 16, "left"),
        ("Place", 15, "left"),
        ("Status", 10, "center"),
    ]
    n_fixed = len(fixed_headers)
    date_start_col = n_fixed + 1
    total_col = n_fixed + len(dates) + 1
    last_ltr = get_column_letter(total_col)

    # Check if any cell has non-zero paise to pick clean INR format
    has_paise = any(
        val is not None and int(val) % 100 != 0
        for r in rows
        for val in r["amounts_by_date"].values()
    )
    money_fmt = INR_EXCEL_FMT if has_paise else INR_EXCEL_WHOLE_FMT

    # Title banner
    ws.merge_cells(f"A1:{last_ltr}1")
    t1 = ws["A1"]
    t1.value = f"{s_name} — Customer Date Matrix (All Customers)"
    t1.font = Font(name="Calibri", size=14, bold=True)
    t1.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(f"A2:{last_ltr}2")
    t2 = ws["A2"]
    t2.value = (
        f"Period: {format_date(matrix['date_from'])} to {format_date(matrix['date_to'])} "
        f"({len(dates)} Days)  |  Customers: {matrix['total_customers']} "
        f"(Active: {matrix['active_customers']}, Archived: {matrix['archived_customers']})"
    )
    t2.font = Font(name="Calibri", size=10, italic=True)
    t2.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 18

    ws.row_dimensions[3].height = 6
    header_row = 4
    ws.row_dimensions[header_row].height = 28

    for ci, (lbl, width, _align) in enumerate(fixed_headers, start=1):
        c = ws.cell(row=header_row, column=ci, value=lbl)
        c.font = Font(name="Calibri", size=10, bold=True)
        c.fill = _FILL_HEADER
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(ci)].width = width

    multi_year = len({d[:4] for d in dates}) > 1
    for di, d_iso in enumerate(dates):
        ci = date_start_col + di
        hdr_lbl = format_date(d_iso) if multi_year else format_short_date(d_iso)
        c = ws.cell(row=header_row, column=ci, value=hdr_lbl)
        c.font = Font(name="Calibri", size=9, bold=True)
        c.fill = _FILL_HEADER
        c.border = _BORDER_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(ci)].width = 11 if not has_paise else 13

    tc = ws.cell(row=header_row, column=total_col, value="Total")
    tc.font = Font(name="Calibri", size=10, bold=True)
    tc.fill = _FILL_HEADER
    tc.border = _BORDER_HEADER
    tc.alignment = Alignment(horizontal="center", vertical="center")
    ws.column_dimensions[get_column_letter(total_col)].width = 14

    archived_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    data_start_row = header_row + 1
    r_idx = data_start_row
    for r in rows:
        ws.row_dimensions[r_idx].height = 20
        is_archived = r["status"] != "Active"
        row_font = Font(name="Calibri", size=9.5, color="64748B" if is_archived else "0F172A")

        vals = [
            (r["sno"], "0", "center"),
            (str(r["account_no"]), "@", "left"),
            (str(r["customer_name"]), "@", "left"),
            (str(r["business"]), "@", "left"),
            (str(r["place"]), "@", "left"),
            (str(r["status"]), "@", "center"),
        ]
        for ci, (val, fmt, align) in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=ci, value=val)
            c.font = row_font
            c.number_format = fmt
            c.border = _BORDER_CELL
            c.alignment = Alignment(horizontal=align, vertical="center")
            if is_archived:
                c.fill = archived_fill

        for di, d_iso in enumerate(dates):
            ci = date_start_col + di
            amt = r["amounts_by_date"].get(d_iso)
            # Keep truly blank when no collection entry exists on this date
            if amt is None:
                c = ws.cell(row=r_idx, column=ci, value=None)
            else:
                c = ws.cell(row=r_idx, column=ci, value=paise_to_excel_number(int(amt)))
                c.number_format = money_fmt
            c.font = row_font
            c.border = _BORDER_CELL
            c.alignment = Alignment(horizontal="right", vertical="center")
            if is_archived:
                c.fill = archived_fill

        # Row total formula
        if dates:
            first_d_ltr = get_column_letter(date_start_col)
            last_d_ltr = get_column_letter(date_start_col + len(dates) - 1)
            tot_c = ws.cell(row=r_idx, column=total_col, value=f"=SUM({first_d_ltr}{r_idx}:{last_d_ltr}{r_idx})")
        else:
            tot_c = ws.cell(row=r_idx, column=total_col, value=0)
        tot_c.font = Font(name="Calibri", size=9.5, bold=True, color="64748B" if is_archived else "0F172A")
        tot_c.number_format = money_fmt
        tot_c.border = _BORDER_CELL
        tot_c.alignment = Alignment(horizontal="right", vertical="center")
        if is_archived:
            tot_c.fill = archived_fill
        r_idx += 1

    # Bottom TOTAL row
    total_row_idx = r_idx
    ws.row_dimensions[total_row_idx].height = 24
    ws.merge_cells(start_row=total_row_idx, start_column=1, end_row=total_row_idx, end_column=n_fixed)
    lbl_c = ws.cell(row=total_row_idx, column=1, value="DATE TOTALS")
    lbl_c.font = Font(name="Calibri", size=10, bold=True)
    lbl_c.alignment = Alignment(horizontal="center", vertical="center")
    for ci in range(1, n_fixed + 1):
        c = ws.cell(row=total_row_idx, column=ci)
        c.fill = _FILL_TOTAL
        c.border = _BORDER_TOTAL

    for di in range(len(dates)):
        ci = date_start_col + di
        col_ltr = get_column_letter(ci)
        if rows:
            c = ws.cell(row=total_row_idx, column=ci, value=f"=SUM({col_ltr}{data_start_row}:{col_ltr}{total_row_idx - 1})")
        else:
            c = ws.cell(row=total_row_idx, column=ci, value=0)
        c.font = Font(name="Calibri", size=9.5, bold=True)
        c.number_format = money_fmt
        c.fill = _FILL_TOTAL
        c.border = _BORDER_TOTAL
        c.alignment = Alignment(horizontal="right", vertical="center")

    gt_ltr = get_column_letter(total_col)
    gt_c = ws.cell(
        row=total_row_idx,
        column=total_col,
        value=f"=SUM({gt_ltr}{data_start_row}:{gt_ltr}{total_row_idx - 1})" if rows else 0,
    )
    gt_c.font = Font(name="Calibri", size=10, bold=True)
    gt_c.number_format = money_fmt
    gt_c.fill = _FILL_TOTAL
    gt_c.border = _BORDER_TOTAL
    gt_c.alignment = Alignment(horizontal="right", vertical="center")

    # Freeze customer columns + header row for smooth LibreOffice scrolling
    ws.freeze_panes = f"{get_column_letter(date_start_col)}{data_start_row}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1 if len(dates) <= 16 else 0
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"1:{header_row}"
    ws.print_title_cols = f"A:{get_column_letter(n_fixed)}"
    ws.print_area = f"A1:{last_ltr}{total_row_idx}"
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.35
    ws.page_margins.bottom = 0.35
    ws.oddFooter.right.text = "Page &P of &N"

    wb.save(str(out))
    return out


def export_customer_matrix_csv(
    matrix: dict[str, Any],
    *,
    output_path: str | Path | None = None,
) -> Path:
    """Export All-Customer Date Matrix as UTF-8 BOM CSV with blank cells for missing dates."""
    dates: list[str] = matrix["dates"]
    rows: list[dict[str, Any]] = matrix["rows"]
    out = Path(output_path) if output_path else _default_export_path(
        f"Customer_Date_Matrix_{matrix['date_from']}_to_{matrix['date_to']}", "csv"
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    multi_year = len({d[:4] for d in dates}) > 1
    date_headers = [format_date(d) if multi_year else format_short_date(d) for d in dates]
    header = ["S.No", "Acc.No", "Customer Name", "Business", "Place", "Status"] + date_headers + ["Total"]

    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for r in rows:
            date_cells = [
                "" if r["amounts_by_date"].get(d) is None else format_inr(int(r["amounts_by_date"][d]))
                for d in dates
            ]
            writer.writerow(
                [r["sno"], r["account_no"], r["customer_name"], r["business"], r["place"], r["status"]]
                + date_cells
                + [format_inr(int(r["row_total_paise"]))]
            )
        tot_cells = [
            "" if matrix["date_totals"].get(d) is None else format_inr(int(matrix["date_totals"][d]))
            for d in dates
        ]
        writer.writerow(
            ["", "", "DATE TOTALS", "", "", ""]
            + tot_cells
            + [format_inr(int(matrix["grand_total_paise"]))]
        )
    return out


def export_customer_matrix_pdf(
    matrix: dict[str, Any],
    *,
    output_path: str | Path | None = None,
    shop_name: str | None = None,
) -> Path:
    """Export All-Customer Date Matrix as readable landscape PDF, splitting wide date ranges into bands."""
    dates: list[str] = matrix["dates"]
    rows: list[dict[str, Any]] = matrix["rows"]
    s_name = shop_name if shop_name is not None else get_setting("shop_name", "Daily Finance Collection")
    out = Path(output_path) if output_path else _default_export_path(
        f"Customer_Date_Matrix_{matrix['date_from']}_to_{matrix['date_to']}", "pdf"
    )
    out.parent.mkdir(parents=True, exist_ok=True)

    page_size = landscape(A4)
    doc = SimpleDocTemplate(
        str(out),
        pagesize=page_size,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title="Customer Date Matrix",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "MatrixTitle", parent=styles["Heading1"], fontName="Helvetica-Bold",
        fontSize=13, alignment=1, spaceAfter=2, textColor=colors.HexColor("#0F172A"),
    )
    sub_style = ParagraphStyle(
        "MatrixSub", parent=styles["Normal"], fontName="Helvetica",
        fontSize=8.5, alignment=1, spaceAfter=6, textColor=colors.HexColor("#475569"),
    )
    cell_style = ParagraphStyle(
        "MatrixCell", parent=styles["Normal"], fontName="Helvetica", fontSize=7, leading=8.5,
    )

    usable_w = page_size[0] - 20 * mm
    band_size = 10  # 10 dates per readable landscape page band
    date_bands = [dates[i:i + band_size] for i in range(0, len(dates), band_size)] or [[]]
    multi_year = len({d[:4] for d in dates}) > 1

    story: list[Any] = []
    for b_idx, band in enumerate(date_bands):
        if b_idx > 0:
            story.append(PageBreak())
        is_last_band = (b_idx == len(date_bands) - 1)
        band_note = (
            f"  |  Dates {format_date(band[0])} to {format_date(band[-1])} (Part {b_idx + 1}/{len(date_bands)})"
            if band and len(date_bands) > 1
            else ""
        )
        story.append(Paragraph(s_name.replace("₹", "Rs. "), title_style))
        story.append(Paragraph(
            f"Customer Date Matrix (All Customers) — {format_date(matrix['date_from'])} to "
            f"{format_date(matrix['date_to'])} | Total: {matrix['total_customers']} "
            f"(Active: {matrix['active_customers']}, Archived: {matrix['archived_customers']}){band_note}",
            sub_style,
        ))
        story.append(Spacer(1, 2 * mm))

        hdr = ["S.No", "Acc.No", "Customer", "Status"] + [
            format_date(d) if multi_year else format_short_date(d) for d in band
        ]
        if is_last_band:
            hdr.append("Total")

        data: list[list[Any]] = [hdr]
        archived_rows: list[int] = []
        for r_i, r in enumerate(rows, start=1):
            if r["status"] != "Active":
                archived_rows.append(r_i)
            line: list[Any] = [
                str(r["sno"]),
                str(r["account_no"]),
                Paragraph(str(r["customer_name"]).replace("&", "&amp;").replace("<", "&lt;"), cell_style),
                "Act" if r["status"] == "Active" else "Arch",
            ]
            for d in band:
                val = r["amounts_by_date"].get(d)
                line.append("" if val is None else format_rs(int(val)).replace("Rs. ", ""))
            if is_last_band:
                line.append(format_rs(int(r["row_total_paise"])))
            data.append(line)

        tot_line: list[Any] = ["", "", "TOTAL", ""]
        for d in band:
            val = matrix["date_totals"].get(d)
            tot_line.append("" if val is None else format_rs(int(val)).replace("Rs. ", ""))
        if is_last_band:
            tot_line.append(format_rs(int(matrix["grand_total_paise"])))
        data.append(tot_line)

        fixed_w = [10 * mm, 19 * mm, 42 * mm, 12 * mm]
        tot_w = 24 * mm if is_last_band else 0
        rem_w = max(20 * mm, usable_w - sum(fixed_w) - tot_w)
        date_w = (rem_w / len(band)) if band else 0
        col_widths = fixed_w + [date_w] * len(band) + ([tot_w] if is_last_band else [])

        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTSIZE", (0, 1), (-1, -1), 7),
            ("ALIGN", (0, 0), (0, -1), "CENTER"),
            ("ALIGN", (3, 0), (3, -1), "CENTER"),
            ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
            ("ALIGN", (4, 0), (-1, 0), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94A3B8")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("LINEABOVE", (0, -1), (-1, -1), 0.9, colors.HexColor("#334155")),
        ]
        for ar in archived_rows:
            cmds.append(("BACKGROUND", (0, ar), (-1, ar), colors.HexColor("#F8FAFC")))
            cmds.append(("TEXTCOLOR", (0, ar), (-1, ar), colors.HexColor("#64748B")))
        tbl.setStyle(TableStyle(cmds))
        story.append(tbl)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return out

