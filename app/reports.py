"""Reporting queries for all 8 required financial and customer reports."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db import read_conn
from app.money import (
    compute_due_status,
    date_range_for_preset,
    iso_to_date,
    parse_any_date,
    today_iso,
)
from app.services import list_collections


def _normalize_date_bounds(
    date_from: str | None, date_to: str | None
) -> tuple[str | None, str | None]:
    f_iso = parse_any_date(date_from) if date_from else None
    t_iso = parse_any_date(date_to) if date_to else None
    if f_iso and t_iso and f_iso > t_iso:
        raise ValueError("Start date cannot be after end date.")
    return f_iso, t_iso


def collection_by_date(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 1: Collection totals grouped by collection date."""
    f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
    where = []
    params: list[Any] = []
    if f_iso:
        where.append("collection_date >= ?")
        params.append(f_iso)
    if t_iso:
        where.append("collection_date <= ?")
        params.append(t_iso)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                collection_date,
                SUM(CASE WHEN kind = 'Payment' THEN 1 ELSE 0 END) AS payment_count,
                SUM(CASE WHEN kind = 'Reversal' THEN 1 ELSE 0 END) AS reversal_count,
                COALESCE(SUM(CASE WHEN kind = 'Payment' THEN amount_paise ELSE 0 END), 0) AS gross_paise,
                COALESCE(SUM(CASE WHEN kind = 'Reversal' THEN amount_paise ELSE 0 END), 0) AS reversal_paise,
                COALESCE(SUM(amount_paise), 0) AS net_paise
            FROM collections
            {where_sql}
            GROUP BY collection_date
            ORDER BY collection_date DESC
            """,
            params,
        ).fetchall()

    data = [dict(r) for r in rows]
    totals = {
        "payment_count": sum(int(r["payment_count"]) for r in data),
        "reversal_count": sum(int(r["reversal_count"]) for r in data),
        "gross_paise": sum(int(r["gross_paise"]) for r in data),
        "reversal_paise": sum(int(r["reversal_paise"]) for r in data),
        "net_paise": sum(int(r["net_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "date_from": f_iso, "date_to": t_iso}


def customer_wise_collection(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 2: Net collections grouped by customer."""
    f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
    where = []
    params: list[Any] = []
    if f_iso:
        where.append("col.collection_date >= ?")
        params.append(f_iso)
    if t_iso:
        where.append("col.collection_date <= ?")
        params.append(t_iso)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                c.id AS customer_id,
                c.route_order,
                c.account_no,
                c.name AS customer_name,
                c.business,
                c.place,
                c.status AS customer_status,
                COUNT(col.id) AS entry_count,
                COALESCE(SUM(CASE WHEN col.kind = 'Payment' THEN col.amount_paise ELSE 0 END), 0) AS gross_paise,
                COALESCE(SUM(CASE WHEN col.kind = 'Reversal' THEN col.amount_paise ELSE 0 END), 0) AS reversal_paise,
                COALESCE(SUM(col.amount_paise), 0) AS net_paise
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            {where_sql}
            GROUP BY c.id
            ORDER BY c.route_order ASC, c.id ASC
            """,
            params,
        ).fetchall()

    data = [dict(r) for r in rows]
    totals = {
        "customer_count": len(data),
        "entry_count": sum(int(r["entry_count"]) for r in data),
        "gross_paise": sum(int(r["gross_paise"]) for r in data),
        "reversal_paise": sum(int(r["reversal_paise"]) for r in data),
        "net_paise": sum(int(r["net_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "date_from": f_iso, "date_to": t_iso}


def business_wise_collection(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 3: Net collections grouped by business category."""
    f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
    where = []
    params: list[Any] = []
    if f_iso:
        where.append("col.collection_date >= ?")
        params.append(f_iso)
    if t_iso:
        where.append("col.collection_date <= ?")
        params.append(t_iso)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                CASE WHEN TRIM(c.business) = '' THEN '(Unspecified)' ELSE c.business END AS business,
                COUNT(DISTINCT c.id) AS customer_count,
                COUNT(col.id) AS entry_count,
                COALESCE(SUM(col.amount_paise), 0) AS net_paise
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            {where_sql}
            GROUP BY LOWER(CASE WHEN TRIM(c.business) = '' THEN '(Unspecified)' ELSE TRIM(c.business) END)
            ORDER BY net_paise DESC, business ASC
            """,
            params,
        ).fetchall()

    data = [dict(r) for r in rows]
    totals = {
        "customer_count": sum(int(r["customer_count"]) for r in data),
        "entry_count": sum(int(r["entry_count"]) for r in data),
        "net_paise": sum(int(r["net_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "date_from": f_iso, "date_to": t_iso}


def place_wise_collection(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 4: Net collections grouped by place/area."""
    f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
    where = []
    params: list[Any] = []
    if f_iso:
        where.append("col.collection_date >= ?")
        params.append(f_iso)
    if t_iso:
        where.append("col.collection_date <= ?")
        params.append(t_iso)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                CASE WHEN TRIM(c.place) = '' THEN '(Unspecified)' ELSE c.place END AS place,
                COUNT(DISTINCT c.id) AS customer_count,
                COUNT(col.id) AS entry_count,
                COALESCE(SUM(col.amount_paise), 0) AS net_paise
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            {where_sql}
            GROUP BY LOWER(CASE WHEN TRIM(c.place) = '' THEN '(Unspecified)' ELSE TRIM(c.place) END)
            ORDER BY net_paise DESC, place ASC
            """,
            params,
        ).fetchall()

    data = [dict(r) for r in rows]
    totals = {
        "customer_count": sum(int(r["customer_count"]) for r in data),
        "entry_count": sum(int(r["entry_count"]) for r in data),
        "net_paise": sum(int(r["net_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "date_from": f_iso, "date_to": t_iso}


def outstanding_balance_report(ref_date: str | None = None) -> dict[str, Any]:
    """Report 5: All active loans with positive or open outstanding balances."""
    ref = parse_any_date(ref_date) if ref_date else today_iso()
    with read_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM loan_summary
            WHERE loan_status = 'Active'
            ORDER BY route_order ASC, customer_id ASC, start_date ASC, loan_id ASC
            """
        ).fetchall()

    data = []
    for r in rows:
        d = dict(r)
        due_status, days_rem = compute_due_status(d["due_date"], int(d["balance_paise"]), ref)
        d["due_status"] = due_status
        d["days_remaining"] = days_rem
        data.append(d)

    totals = {
        "loan_count": len(data),
        "given_paise": sum(int(r["given_paise"]) for r in data),
        "payable_paise": sum(int(r["payable_paise"]) for r in data),
        "total_collected_paise": sum(int(r["total_collected_paise"]) for r in data),
        "balance_paise": sum(int(r["balance_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "ref_date": ref}


def completed_loans_report(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 6: Completed loans optionally filtered by completion_date."""
    f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
    where = ["loan_status = 'Completed'"]
    params: list[Any] = []
    if f_iso:
        where.append("COALESCE(completion_date, closed_date, '') >= ?")
        params.append(f_iso)
    if t_iso:
        where.append("COALESCE(completion_date, closed_date, '') <= ?")
        params.append(t_iso)

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM loan_summary
            WHERE {' AND '.join(where)}
            ORDER BY COALESCE(completion_date, closed_date) DESC, route_order ASC
            """,
            params,
        ).fetchall()

    data = [dict(r) for r in rows]
    totals = {
        "loan_count": len(data),
        "given_paise": sum(int(r["given_paise"]) for r in data),
        "payable_paise": sum(int(r["payable_paise"]) for r in data),
        "total_collected_paise": sum(int(r["total_collected_paise"]) for r in data),
        "balance_paise": sum(int(r["balance_paise"]) for r in data),
    }
    return {"rows": data, "totals": totals, "date_from": f_iso, "date_to": t_iso}


def find_customers_for_detail(query: str) -> list[dict[str, Any]]:
    """Search customers by account number, loan number, or customer name."""
    needle = (query or "").strip().lower()
    with read_conn() as conn:
        if not needle:
            rows = conn.execute(
                "SELECT * FROM customers ORDER BY route_order ASC, id ASC"
            ).fetchall()
        else:
            like = f"%{needle}%"
            rows = conn.execute(
                """
                SELECT DISTINCT c.*
                FROM customers c
                LEFT JOIN loans l ON l.customer_id = c.id
                WHERE LOWER(c.account_no) LIKE ?
                   OR LOWER(c.name) LIKE ?
                   OR LOWER(c.business) LIKE ?
                   OR LOWER(c.place) LIKE ?
                   OR LOWER(COALESCE(l.loan_number, '')) LIKE ?
                ORDER BY c.route_order ASC, c.id ASC
                """,
                (like, like, like, like, like),
            ).fetchall()
    return [dict(r) for r in rows]


def customer_detailed_report(customer_id: int, ref_date: str | None = None) -> dict[str, Any]:
    """Report 7: Complete profile, loans, collection/reversal history, and summary for one customer."""
    ref = parse_any_date(ref_date) if ref_date else today_iso()
    with read_conn() as conn:
        cust = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if not cust:
            raise ValueError(f"Customer ID {customer_id} not found.")

        loan_rows = conn.execute(
            """
            SELECT * FROM loan_summary
            WHERE customer_id = ?
            ORDER BY start_date ASC, loan_id ASC
            """,
            (int(customer_id),),
        ).fetchall()

    loans = []
    for lr in loan_rows:
        d = dict(lr)
        due_status, days_rem = compute_due_status(d["due_date"], int(d["balance_paise"]), ref)
        d["due_status"] = due_status
        d["days_remaining"] = days_rem
        loans.append(d)

    history = list_collections(customer_id=int(customer_id))
    # Sort chronologically ascending for ledger-style detailed report.
    history_chrono = sorted(history, key=lambda r: (r["collection_date"], r["id"]))

    summary = {
        "total_given_paise": sum(int(l["given_paise"]) for l in loans),
        "total_payable_paise": sum(int(l["payable_paise"]) for l in loans),
        "total_collected_paise": sum(int(l["total_collected_paise"]) for l in loans),
        "outstanding_balance_paise": sum(int(l["balance_paise"]) for l in loans),
        "loan_count": len(loans),
        "active_loans": sum(1 for l in loans if l["loan_status"] == "Active"),
        "completed_loans": sum(1 for l in loans if l["loan_status"] == "Completed"),
        "entry_count": len(history_chrono),
        "payment_count": sum(1 for h in history_chrono if h["kind"] == "Payment"),
        "reversal_count": sum(1 for h in history_chrono if h["kind"] == "Reversal"),
    }

    return {
        "customer": dict(cust),
        "loans": loans,
        "history": history_chrono,
        "summary": summary,
        "ref_date": ref,
    }


def customer_count_report(
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    preset: str | None = None,
) -> dict[str, Any]:
    """Report 8: Customer counts (distinct customers, never inflated by multiple loans)."""
    if preset and not (date_from or date_to):
        f_iso, t_iso = date_range_for_preset(preset)
    else:
        f_iso, t_iso = _normalize_date_bounds(date_from, date_to)

    if not f_iso:
        f_iso = "0001-01-01"
    if not t_iso:
        t_iso = today_iso()

    with read_conn() as conn:
        total_customers = int(
            conn.execute("SELECT COUNT(DISTINCT id) FROM customers").fetchone()[0]
        )
        active_customers = int(
            conn.execute(
                "SELECT COUNT(DISTINCT id) FROM customers WHERE status = 'Active'"
            ).fetchone()[0]
        )
        archived_customers = int(
            conn.execute(
                "SELECT COUNT(DISTINCT id) FROM customers WHERE status = 'Archived'"
            ).fetchone()[0]
        )
        new_rows = conn.execute(
            """
            SELECT id, account_no, name, business, place, status, created_at
            FROM customers
            WHERE SUBSTR(created_at, 1, 10) >= ?
              AND SUBSTR(created_at, 1, 10) <= ?
            ORDER BY created_at DESC, id DESC
            """,
            (f_iso, t_iso),
        ).fetchall()

    new_customers = [dict(r) for r in new_rows]
    display_start = "" if f_iso == "0001-01-01" else f_iso
    return {
        "start_date": display_start,
        "end_date": t_iso,
        "total_customers": total_customers,
        "new_customers_added": len(new_customers),
        "active_customers": active_customers,
        "archived_customers": archived_customers,
        "new_customer_rows": new_customers,
    }


def customer_date_matrix_report(
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Report 9: Customer x Date payment register matrix for ALL customers (Active + Archived).

    Every calendar date in [date_from, date_to] is returned as a column header, even when
    no collection entry exists. Cells with no collection row are represented as None (blank).
    If entries exist whose net sum is 0 (e.g., paid and reversed), 0 is stored explicitly.
    """
    if not date_from and not date_to:
        f_iso, t_iso = date_range_for_preset("This Month")
    else:
        f_iso, t_iso = _normalize_date_bounds(date_from, date_to)
        if not f_iso:
            f_iso = t_iso
        if not t_iso:
            t_iso = today_iso()

    assert f_iso and t_iso
    start_dt = iso_to_date(f_iso)
    end_dt = iso_to_date(t_iso)
    span_days = (end_dt - start_dt).days + 1
    if span_days > 366:
        raise ValueError("Date range for Customer Date Matrix cannot exceed 366 days.")

    dates = [(start_dt + dt.timedelta(days=i)).isoformat() for i in range(span_days)]

    with read_conn() as conn:
        cust_rows = conn.execute(
            """
            SELECT id, route_order, account_no, name, business, place, status
            FROM customers
            ORDER BY route_order ASC, id ASC
            """
        ).fetchall()

        col_rows = conn.execute(
            """
            SELECT
                c.id AS customer_id,
                col.collection_date,
                SUM(col.amount_paise) AS net_paise,
                COUNT(col.id) AS entry_count
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            WHERE col.collection_date >= ?
              AND col.collection_date <= ?
            GROUP BY c.id, col.collection_date
            """,
            (f_iso, t_iso),
        ).fetchall()

    # Map (customer_id, iso_date) -> (net_paise, entry_count)
    cell_map: dict[tuple[int, str], tuple[int, int]] = {}
    for cr in col_rows:
        cell_map[(int(cr["customer_id"]), str(cr["collection_date"]))] = (
            int(cr["net_paise"]),
            int(cr["entry_count"]),
        )

    date_totals: dict[str, int | None] = {d: None for d in dates}
    date_entry_counts: dict[str, int] = {d: 0 for d in dates}
    rows: list[dict[str, Any]] = []
    grand_total = 0
    active_count = 0
    archived_count = 0

    for idx, c in enumerate(cust_rows, start=1):
        cid = int(c["id"])
        status = str(c["status"])
        if status == "Active":
            active_count += 1
        else:
            archived_count += 1

        by_date: dict[str, int | None] = {}
        row_total = 0
        row_entries = 0
        for d in dates:
            hit = cell_map.get((cid, d))
            if hit is None:
                by_date[d] = None  # Strictly blank — no entry on this date
            else:
                net_p, cnt = hit
                by_date[d] = net_p
                row_total += net_p
                row_entries += cnt
                date_entry_counts[d] += cnt
                date_totals[d] = (date_totals[d] or 0) + net_p

        grand_total += row_total
        rows.append({
            "sno": idx,
            "customer_id": cid,
            "route_order": int(c["route_order"]),
            "account_no": str(c["account_no"]),
            "customer_name": str(c["name"]),
            "business": str(c["business"]),
            "place": str(c["place"]),
            "status": status,
            "amounts_by_date": by_date,
            "row_total_paise": row_total,
            "row_entry_count": row_entries,
        })

    return {
        "date_from": f_iso,
        "date_to": t_iso,
        "dates": dates,
        "rows": rows,
        "date_totals": date_totals,
        "date_entry_counts": date_entry_counts,
        "grand_total_paise": grand_total,
        "total_customers": len(rows),
        "active_customers": active_count,
        "archived_customers": archived_count,
    }

