"""Core business logic layer for customers, route order, loans, collections, and settings."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.config import hash_pin, verify_pin
from app.db import (
    DEFAULT_EXPORT_TEMPLATE_COLUMNS,
    DEFAULT_SHEET_COLUMNS,
    read_conn,
    write_tx,
)
from app.money import (
    compute_due_status,
    default_due_date,
    format_date,
    format_inr,
    now_timestamp,
    parse_any_date,
    today_iso,
    validate_collection_date,
)
from app.validators import (
    BatchValidationError,
    DuplicateEntryError,
    OverpaymentError,
    ValidationError,
    normalize_account_no,
    normalize_phone,
    normalize_text,
    validate_frequency,
    validate_required,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _bump_data_version(conn: sqlite3.Connection) -> None:
    """Increment monotonic data_version so backup-on-close detects changes."""
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'data_version'"
    ).fetchone()
    try:
        current = int(row["value"]) if row else 0
    except (TypeError, ValueError):
        current = 0
    next_ver = str(current + 1)
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES ('data_version', ?)",
        (next_ver,),
    )
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES ('last_data_change_at', ?)",
        (now_timestamp(),),
    )


def _merge_column_config(stored: list[dict[str, Any]], defaults: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge persisted column config with defaults so new columns appear and locked columns stay safe."""
    default_map = {c["id"]: dict(c) for c in defaults}
    result: list[dict[str, Any]] = []
    seen: set[str] = set()

    for item in stored:
        cid = item.get("id")
        if cid not in default_map or cid in seen:
            continue
        merged = dict(default_map[cid])
        if isinstance(item.get("width"), (int, float)) and item["width"] >= 20 or (
            cid in default_map and isinstance(item.get("width"), (int, float)) and item["width"] >= 4
        ):
            merged["width"] = int(item["width"])
        if merged.get("locked"):
            merged["visible"] = True
        elif isinstance(item.get("visible"), bool):
            merged["visible"] = item["visible"]
        result.append(merged)
        seen.add(cid)

    for col in defaults:
        if col["id"] not in seen:
            result.append(dict(col))
    return result


def compact_route_order(conn: sqlite3.Connection) -> None:
    """Renumber all customers contiguously 1..N preserving current order."""
    rows = conn.execute(
        "SELECT id, route_order FROM customers ORDER BY route_order ASC, id ASC"
    ).fetchall()
    for idx, row in enumerate(rows, start=1):
        if row["route_order"] != idx:
            conn.execute(
                "UPDATE customers SET route_order = ? WHERE id = ?",
                (idx, row["id"]),
            )


def _matches_search(row: dict[str, Any], search: str, fields: tuple[str, ...]) -> bool:
    if not search:
        return True
    needle = search.strip().lower()
    if not needle:
        return True
    for f in fields:
        val = str(row.get(f) or "").lower()
        if needle in val:
            return True
    return False


# ---------------------------------------------------------------------------
# Settings & Manager PIN
# ---------------------------------------------------------------------------

def get_setting(key: str, default: str = "") -> str:
    with read_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with write_tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(value)),
        )


def get_all_settings() -> dict[str, str]:
    with read_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


def get_data_versions() -> tuple[int, int]:
    """Return (current_data_version, last_backup_data_version)."""
    settings = get_all_settings()
    try:
        curr = int(settings.get("data_version", "0"))
    except ValueError:
        curr = 0
    try:
        bkp = int(settings.get("last_backup_data_version", "0"))
    except ValueError:
        bkp = 0
    return curr, bkp


def has_unsaved_backup_changes() -> bool:
    curr, bkp = get_data_versions()
    return curr > bkp


def mark_backup_completed_version() -> None:
    curr, _ = get_data_versions()
    set_setting("last_backup_data_version", str(curr))


def verify_manager_pin(pin: str) -> bool:
    stored = get_setting("manager_pin_hash", "")
    return verify_pin(pin, stored)


def change_manager_pin(old_pin: str, new_pin: str, confirm_pin: str | None = None) -> None:
    if not verify_manager_pin(old_pin):
        raise ValidationError("Current Manager PIN is incorrect.")
    new_clean = (new_pin or "").strip()
    if len(new_clean) < 4:
        raise ValidationError("New Manager PIN must be at least 4 characters.")
    if not new_clean.isdigit():
        raise ValidationError("Manager PIN should contain digits only (e.g., 4 to 8 digits).")
    if confirm_pin is not None and new_clean != (confirm_pin or "").strip():
        raise ValidationError("New PIN and confirmation PIN do not match.")
    set_setting("manager_pin_hash", hash_pin(new_clean))


def get_sheet_columns() -> list[dict[str, Any]]:
    raw = get_setting("sheet_columns", "")
    try:
        stored = json.loads(raw) if raw else []
        if not isinstance(stored, list):
            stored = []
    except json.JSONDecodeError:
        stored = []
    return _merge_column_config(stored, DEFAULT_SHEET_COLUMNS)


def save_sheet_columns(columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = _merge_column_config(columns, DEFAULT_SHEET_COLUMNS)
    set_setting("sheet_columns", json.dumps(merged))
    return merged


def reset_sheet_columns() -> list[dict[str, Any]]:
    defaults = [dict(c) for c in DEFAULT_SHEET_COLUMNS]
    set_setting("sheet_columns", json.dumps(defaults))
    return defaults


def get_export_template_columns() -> list[dict[str, Any]]:
    raw = get_setting("export_template_columns", "")
    try:
        stored = json.loads(raw) if raw else []
        if not isinstance(stored, list):
            stored = []
    except json.JSONDecodeError:
        stored = []
    return _merge_column_config(stored, DEFAULT_EXPORT_TEMPLATE_COLUMNS)


def save_export_template_columns(columns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = _merge_column_config(columns, DEFAULT_EXPORT_TEMPLATE_COLUMNS)
    set_setting("export_template_columns", json.dumps(merged))
    return merged


def reset_export_template_columns() -> list[dict[str, Any]]:
    defaults = [dict(c) for c in DEFAULT_EXPORT_TEMPLATE_COLUMNS]
    set_setting("export_template_columns", json.dumps(defaults))
    return defaults


def get_export_default_days() -> int:
    try:
        days = int(get_setting("export_default_days", "3"))
    except ValueError:
        days = 3
    return days if days in (3, 4, 5) else 3


def set_export_default_days(days: int) -> None:
    if int(days) not in (3, 4, 5):
        raise ValidationError("Default export days must be 3, 4, or 5.")
    set_setting("export_default_days", str(int(days)))


# ---------------------------------------------------------------------------
# Customers & Route Order
# ---------------------------------------------------------------------------

def format_customer_label(customer: dict[str, Any]) -> str:
    """Format customer selector label with route order, business, place, and account no."""
    parts = [f"{customer.get('route_order', '')}. {customer.get('name', '')}"]
    business = normalize_text(customer.get("business"))
    place = normalize_text(customer.get("place"))
    if business:
        parts.append(business)
    if place:
        parts.append(place)
    label = " — ".join(parts)
    acc = normalize_account_no(customer.get("account_no"))
    if acc:
        label += f" [A/c {acc}]"
    return label


def list_customers(
    *,
    include_archived: bool = True,
    search: str = "",
) -> list[dict[str, Any]]:
    """Return customers in route order with loan and balance aggregates."""
    with read_conn() as conn:
        where_clause = "" if include_archived else "WHERE c.status = 'Active'"
        rows = conn.execute(
            f"""
            SELECT
                c.*,
                COUNT(DISTINCT CASE WHEN l.status = 'Active' THEN l.id END) AS active_loans,
                COUNT(DISTINCT l.id) AS total_loans,
                COALESCE(SUM(ls.given_paise), 0) AS total_given_paise,
                COALESCE(SUM(ls.payable_paise), 0) AS total_payable_paise,
                COALESCE(SUM(ls.total_collected_paise), 0) AS total_collected_paise,
                COALESCE(SUM(ls.balance_paise), 0) AS outstanding_balance_paise
            FROM customers c
            LEFT JOIN loans l ON l.customer_id = c.id
            LEFT JOIN loan_summary ls ON ls.loan_id = l.id
            {where_clause}
            GROUP BY c.id
            ORDER BY c.route_order ASC, c.id ASC
            """
        ).fetchall()
    result = [dict(r) for r in rows]
    if search:
        result = [
            r for r in result
            if _matches_search(r, search, ("name", "business", "place", "phone", "account_no"))
        ]
    return result


def get_customer(customer_id: int) -> dict[str, Any] | None:
    with read_conn() as conn:
        row = conn.execute(
            """
            SELECT
                c.*,
                COUNT(DISTINCT CASE WHEN l.status = 'Active' THEN l.id END) AS active_loans,
                COUNT(DISTINCT l.id) AS total_loans,
                COALESCE(SUM(ls.given_paise), 0) AS total_given_paise,
                COALESCE(SUM(ls.payable_paise), 0) AS total_payable_paise,
                COALESCE(SUM(ls.total_collected_paise), 0) AS total_collected_paise,
                COALESCE(SUM(ls.balance_paise), 0) AS outstanding_balance_paise
            FROM customers c
            LEFT JOIN loans l ON l.customer_id = c.id
            LEFT JOIN loan_summary ls ON ls.loan_id = l.id
            WHERE c.id = ?
            GROUP BY c.id
            """,
            (int(customer_id),),
        ).fetchone()
        return dict(row) if row else None


def add_customer(
    *,
    account_no: str,
    name: str,
    business: str = "",
    place: str = "",
    phone: str = "",
    notes: str = "",
    insert_after: int | None = None,
) -> dict[str, Any]:
    """Create a new customer and insert them into the contiguous route order.

    insert_after:
        None -> add at the end.
        0 -> add at the beginning (position 1).
        <customer_id> -> insert immediately after that customer.
    """
    acc = validate_required(account_no, "Account Number")
    name_clean = validate_required(name, "Customer Name")
    business_clean = normalize_text(business)
    place_clean = normalize_text(place)
    phone_clean = normalize_phone(phone)
    notes_clean = normalize_text(notes)
    ts = now_timestamp()

    with write_tx() as conn:
        compact_route_order(conn)

        # Validate account number uniqueness (case-insensitive).
        dup_acc = conn.execute(
            "SELECT id, name FROM customers WHERE LOWER(TRIM(account_no)) = LOWER(?)",
            (acc,),
        ).fetchone()
        if dup_acc:
            raise DuplicateEntryError(
                f"Account Number '{acc}' is already assigned to '{dup_acc['name']}'."
            )

        # Validate identity uniqueness (name, business, place).
        dup_id = conn.execute(
            """
            SELECT id, account_no FROM customers
            WHERE LOWER(TRIM(name)) = LOWER(?)
              AND LOWER(TRIM(business)) = LOWER(?)
              AND LOWER(TRIM(place)) = LOWER(?)
            """,
            (name_clean, business_clean, place_clean),
        ).fetchone()
        if dup_id:
            raise DuplicateEntryError(
                f"A customer named '{name_clean}' with the same business and place already exists"
                + (f" (A/c {dup_id['account_no']})." if dup_id["account_no"] else ".")
            )

        total = int(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])

        if insert_after is None:
            target_order = total + 1
        elif insert_after == 0:
            target_order = 1
        else:
            ref = conn.execute(
                "SELECT route_order FROM customers WHERE id = ?",
                (int(insert_after),),
            ).fetchone()
            if not ref:
                raise ValidationError("Selected reference customer for route placement was not found.")
            target_order = int(ref["route_order"]) + 1

        if target_order <= total:
            conn.execute(
                "UPDATE customers SET route_order = route_order + 1 WHERE route_order >= ?",
                (target_order,),
            )

        cur = conn.execute(
            """
            INSERT INTO customers (
                account_no, route_order, name, business, place, phone, notes,
                status, created_at, modified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Active', ?, ?)
            """,
            (acc, target_order, name_clean, business_clean, place_clean, phone_clean, notes_clean, ts, ts),
        )
        new_id = int(cur.lastrowid)
        compact_route_order(conn)
        _bump_data_version(conn)

    return get_customer(new_id)  # type: ignore[return-value]


def update_customer(
    customer_id: int,
    *,
    account_no: str,
    name: str,
    business: str = "",
    place: str = "",
    phone: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Update customer details while respecting uniqueness and legacy blank account rules."""
    name_clean = validate_required(name, "Customer Name")
    acc = normalize_account_no(account_no)
    business_clean = normalize_text(business)
    place_clean = normalize_text(place)
    phone_clean = normalize_phone(phone)
    notes_clean = normalize_text(notes)
    ts = now_timestamp()

    with write_tx() as conn:
        existing = conn.execute(
            "SELECT * FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if not existing:
            raise ValidationError("Customer not found.")

        if existing["account_no"].strip() and not acc:
            raise ValidationError("Account Number cannot be cleared once assigned.")

        if acc:
            dup_acc = conn.execute(
                """
                SELECT id, name FROM customers
                WHERE LOWER(TRIM(account_no)) = LOWER(?) AND id != ?
                """,
                (acc, int(customer_id)),
            ).fetchone()
            if dup_acc:
                raise DuplicateEntryError(
                    f"Account Number '{acc}' is already assigned to '{dup_acc['name']}'."
                )

        dup_id = conn.execute(
            """
            SELECT id, account_no FROM customers
            WHERE LOWER(TRIM(name)) = LOWER(?)
              AND LOWER(TRIM(business)) = LOWER(?)
              AND LOWER(TRIM(place)) = LOWER(?)
              AND id != ?
            """,
            (name_clean, business_clean, place_clean, int(customer_id)),
        ).fetchone()
        if dup_id:
            raise DuplicateEntryError(
                f"Another customer named '{name_clean}' with the same business and place already exists."
            )

        conn.execute(
            """
            UPDATE customers
            SET account_no = ?, name = ?, business = ?, place = ?, phone = ?, notes = ?, modified_at = ?
            WHERE id = ?
            """,
            (acc, name_clean, business_clean, place_clean, phone_clean, notes_clean, ts, int(customer_id)),
        )
        _bump_data_version(conn)

    return get_customer(customer_id)  # type: ignore[return-value]


def set_position(customer_id: int, position: int) -> int:
    """Move a customer to a 1-based route position and keep route order contiguous."""
    with write_tx() as conn:
        rows = conn.execute(
            "SELECT id FROM customers ORDER BY route_order ASC, id ASC"
        ).fetchall()
        ordered_ids = [int(r["id"]) for r in rows]
        cid = int(customer_id)
        if cid not in ordered_ids:
            raise ValidationError("Customer not found.")

        ordered_ids.remove(cid)
        clamped = max(1, min(int(position), len(ordered_ids) + 1))
        ordered_ids.insert(clamped - 1, cid)

        for idx, oid in enumerate(ordered_ids, start=1):
            conn.execute(
                "UPDATE customers SET route_order = ?, modified_at = ? WHERE id = ?",
                (idx, now_timestamp(), oid),
            )
        _bump_data_version(conn)
        return clamped


def move_customer_up(customer_id: int) -> int:
    cust = get_customer(customer_id)
    if not cust:
        raise ValidationError("Customer not found.")
    return set_position(customer_id, int(cust["route_order"]) - 1)


def move_customer_down(customer_id: int) -> int:
    cust = get_customer(customer_id)
    if not cust:
        raise ValidationError("Customer not found.")
    return set_position(customer_id, int(cust["route_order"]) + 1)


def archive_customer(customer_id: int) -> None:
    with write_tx() as conn:
        existing = conn.execute(
            "SELECT id FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if not existing:
            raise ValidationError("Customer not found.")
        conn.execute(
            "UPDATE customers SET status = 'Archived', modified_at = ? WHERE id = ?",
            (now_timestamp(), int(customer_id)),
        )
        _bump_data_version(conn)


def unarchive_customer(customer_id: int) -> None:
    with write_tx() as conn:
        existing = conn.execute(
            "SELECT id FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if not existing:
            raise ValidationError("Customer not found.")
        conn.execute(
            "UPDATE customers SET status = 'Active', modified_at = ? WHERE id = ?",
            (now_timestamp(), int(customer_id)),
        )
        _bump_data_version(conn)


def can_delete_customer(customer_id: int) -> tuple[bool, str]:
    with read_conn() as conn:
        loan_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM loans WHERE customer_id = ?", (int(customer_id),)
            ).fetchone()[0]
        )
        if loan_count > 0:
            return False, f"Customer has {loan_count} loan record(s). Please archive instead."
    return True, ""


def delete_customer(customer_id: int) -> None:
    """Permanently delete a customer ONLY if no loans or collections exist."""
    can_del, reason = can_delete_customer(customer_id)
    if not can_del:
        raise ValidationError(reason)
    with write_tx() as conn:
        # Re-check inside write transaction.
        loan_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM loans WHERE customer_id = ?", (int(customer_id),)
            ).fetchone()[0]
        )
        if loan_count > 0:
            raise ValidationError("Customer has loan history and cannot be deleted. Archive instead.")
        cur = conn.execute("DELETE FROM customers WHERE id = ?", (int(customer_id),))
        if cur.rowcount == 0:
            raise ValidationError("Customer not found.")
        compact_route_order(conn)
        _bump_data_version(conn)


# ---------------------------------------------------------------------------
# Loans
# ---------------------------------------------------------------------------

def generate_next_loan_number() -> str:
    """Suggest the next sequential loan number like LN-0001."""
    with read_conn() as conn:
        rows = conn.execute("SELECT loan_number FROM loans").fetchall()
    max_num = 0
    for r in rows:
        ln = str(r["loan_number"] or "").strip().upper()
        if ln.startswith("LN-") and ln[3:].isdigit():
            max_num = max(max_num, int(ln[3:]))
        elif ln.isdigit():
            max_num = max(max_num, int(ln))
    return f"LN-{max_num + 1:04d}"


def _recalculate_loan_status(
    conn: sqlite3.Connection,
    loan_id: int,
    *,
    event_date_iso: str | None = None,
) -> tuple[str, int]:
    """Recompute loan status from exact balance (payable - SUM(collections))."""
    row = conn.execute(
        """
        SELECT l.payable_paise, l.status, COALESCE(SUM(c.amount_paise), 0) AS collected
        FROM loans l
        LEFT JOIN collections c ON c.loan_id = l.id
        WHERE l.id = ?
        GROUP BY l.id
        """,
        (int(loan_id),),
    ).fetchone()
    if not row:
        raise ValidationError(f"Loan ID {loan_id} not found.")

    balance = int(row["payable_paise"]) - int(row["collected"])
    new_status = "Completed" if balance <= 0 else "Active"
    ts = now_timestamp()
    close_dt = event_date_iso or today_iso()

    if new_status == "Completed":
        if row["status"] != "Completed":
            conn.execute(
                """
                UPDATE loans
                SET status = 'Completed', completion_date = ?, closed_date = ?, modified_at = ?
                WHERE id = ?
                """,
                (close_dt, close_dt, ts, int(loan_id)),
            )
    else:
        if row["status"] != "Active":
            conn.execute(
                """
                UPDATE loans
                SET status = 'Active', completion_date = NULL, closed_date = NULL, modified_at = ?
                WHERE id = ?
                """,
                (ts, int(loan_id)),
            )
    return new_status, balance


def get_loan_summary(loan_id: int, ref_date: str | None = None) -> dict[str, Any] | None:
    ref = parse_any_date(ref_date) if ref_date else today_iso()
    with read_conn() as conn:
        row = conn.execute(
            "SELECT * FROM loan_summary WHERE loan_id = ?", (int(loan_id),)
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    due_status, days_rem = compute_due_status(d["due_date"], int(d["balance_paise"]), ref)
    d["due_status"] = due_status
    d["days_remaining"] = days_rem
    return d


def list_loans(
    *,
    status_filter: str = "All",
    search: str = "",
    customer_id: int | None = None,
    ref_date: str | None = None,
) -> list[dict[str, Any]]:
    """List loans in customer route order with derived due statuses."""
    ref = parse_any_date(ref_date) if ref_date else today_iso()
    params: list[Any] = []
    where = []
    if customer_id is not None:
        where.append("customer_id = ?")
        params.append(int(customer_id))
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM loan_summary
            {where_sql}
            ORDER BY route_order ASC, customer_id ASC, start_date ASC, loan_id ASC
            """,
            params,
        ).fetchall()

    filt = (status_filter or "All").strip()
    result: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        due_status, days_rem = compute_due_status(d["due_date"], int(d["balance_paise"]), ref)
        d["due_status"] = due_status
        d["days_remaining"] = days_rem

        if filt == "Active" and d["loan_status"] != "Active":
            continue
        elif filt == "Completed" and d["loan_status"] != "Completed":
            continue
        elif filt == "Daily" and d["collection_frequency"] != "Daily":
            continue
        elif filt == "Weekly" and d["collection_frequency"] != "Weekly":
            continue
        elif filt == "Overdue" and due_status != "Overdue":
            continue
        elif filt == "Due Soon" and due_status not in ("Due Soon", "Due Today"):
            continue

        if search and not _matches_search(
            d, search, ("customer_name", "account_no", "loan_number", "business", "place")
        ):
            continue
        result.append(d)
    return result


def add_loan(
    *,
    customer_id: int,
    loan_number: str,
    given_paise: int,
    payable_paise: int,
    collection_frequency: str = "Daily",
    start_date: str | None = None,
    due_date: str | None = None,
    notes: str = "",
    allow_payable_less_than_given: bool = False,
) -> dict[str, Any]:
    """Create a new loan for a customer."""
    ln = validate_required(loan_number, "Loan Number")
    freq = validate_frequency(collection_frequency)
    if not isinstance(given_paise, int) or given_paise <= 0:
        raise ValidationError("Total Given must be greater than zero.")
    if not isinstance(payable_paise, int) or payable_paise <= 0:
        raise ValidationError("Total Payable must be greater than zero.")
    if payable_paise < given_paise and not allow_payable_less_than_given:
        raise ValidationError(
            f"Total Payable ({format_inr(payable_paise)}) is less than Total Given "
            f"({format_inr(given_paise)}). Confirmation is required."
        )

    start_iso = parse_any_date(start_date) if start_date else today_iso()
    due_iso = parse_any_date(due_date) if due_date else default_due_date(start_iso, freq)
    if due_iso < start_iso:
        raise ValidationError(
            f"Due Date ({format_date(due_iso)}) cannot be earlier than Start Date ({format_date(start_iso)})."
        )
    notes_clean = normalize_text(notes)
    ts = now_timestamp()

    with write_tx() as conn:
        cust = conn.execute(
            "SELECT id, status FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if not cust:
            raise ValidationError("Selected customer was not found.")
        if cust["status"] != "Active":
            raise ValidationError("Cannot add a new loan to an archived customer.")

        dup = conn.execute(
            "SELECT id FROM loans WHERE LOWER(TRIM(loan_number)) = LOWER(?)", (ln,)
        ).fetchone()
        if dup:
            raise DuplicateEntryError(f"Loan Number '{ln}' already exists.")

        cur = conn.execute(
            """
            INSERT INTO loans (
                customer_id, loan_number, given_paise, payable_paise,
                start_date, due_date, collection_frequency,
                status, notes, created_at, modified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Active', ?, ?, ?)
            """,
            (int(customer_id), ln, given_paise, payable_paise, start_iso, due_iso, freq, notes_clean, ts, ts),
        )
        loan_id = int(cur.lastrowid)
        _bump_data_version(conn)

    return get_loan_summary(loan_id)  # type: ignore[return-value]


def update_loan(
    loan_id: int,
    *,
    loan_number: str,
    given_paise: int,
    payable_paise: int,
    collection_frequency: str,
    start_date: str,
    due_date: str,
    notes: str = "",
    allow_payable_less_than_given: bool = False,
) -> dict[str, Any]:
    """Update loan details without auto-changing due_date."""
    ln = validate_required(loan_number, "Loan Number")
    freq = validate_frequency(collection_frequency)
    if not isinstance(given_paise, int) or given_paise <= 0:
        raise ValidationError("Total Given must be greater than zero.")
    if not isinstance(payable_paise, int) or payable_paise <= 0:
        raise ValidationError("Total Payable must be greater than zero.")
    if payable_paise < given_paise and not allow_payable_less_than_given:
        raise ValidationError(
            f"Total Payable ({format_inr(payable_paise)}) is less than Total Given "
            f"({format_inr(given_paise)}). Confirmation is required."
        )

    start_iso = parse_any_date(start_date)
    due_iso = parse_any_date(due_date)
    if due_iso < start_iso:
        raise ValidationError(
            f"Due Date ({format_date(due_iso)}) cannot be earlier than Start Date ({format_date(start_iso)})."
        )
    notes_clean = normalize_text(notes)
    ts = now_timestamp()

    with write_tx() as conn:
        existing = conn.execute(
            "SELECT * FROM loans WHERE id = ?", (int(loan_id),)
        ).fetchone()
        if not existing:
            raise ValidationError("Loan not found.")

        dup = conn.execute(
            "SELECT id FROM loans WHERE LOWER(TRIM(loan_number)) = LOWER(?) AND id != ?",
            (ln, int(loan_id)),
        ).fetchone()
        if dup:
            raise DuplicateEntryError(f"Loan Number '{ln}' already exists.")

        # Ensure existing collections aren't older than the new start date.
        earliest_col = conn.execute(
            "SELECT MIN(collection_date) AS min_dt FROM collections WHERE loan_id = ?",
            (int(loan_id),),
        ).fetchone()
        if earliest_col and earliest_col["min_dt"] and start_iso > earliest_col["min_dt"]:
            raise ValidationError(
                f"Start Date ({format_date(start_iso)}) cannot be after the earliest collection "
                f"date ({format_date(earliest_col['min_dt'])})."
            )

        conn.execute(
            """
            UPDATE loans
            SET loan_number = ?, given_paise = ?, payable_paise = ?,
                collection_frequency = ?, start_date = ?, due_date = ?,
                notes = ?, modified_at = ?
            WHERE id = ?
            """,
            (ln, given_paise, payable_paise, freq, start_iso, due_iso, notes_clean, ts, int(loan_id)),
        )
        _recalculate_loan_status(conn, int(loan_id))
        _bump_data_version(conn)

    return get_loan_summary(loan_id)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Dashboard & Day-End Entry Sheet
# ---------------------------------------------------------------------------

def get_dashboard_summary(today: str | None = None) -> dict[str, Any]:
    """Return summary metrics and today's transactions for the Dashboard."""
    t_iso = parse_any_date(today) if today else today_iso()
    with read_conn() as conn:
        today_agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(amount_paise), 0) AS today_total_paise,
                COUNT(id) AS today_entries_count
            FROM collections
            WHERE collection_date = ?
            """,
            (t_iso,),
        ).fetchone()

        loan_agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(given_paise), 0) AS total_given_paise,
                COALESCE(SUM(payable_paise), 0) AS total_payable_paise,
                COALESCE(SUM(total_collected_paise), 0) AS total_collected_paise,
                COALESCE(SUM(balance_paise), 0) AS outstanding_balance_paise,
                SUM(CASE WHEN loan_status = 'Active' THEN 1 ELSE 0 END) AS active_loans,
                SUM(CASE WHEN loan_status = 'Completed' THEN 1 ELSE 0 END) AS completed_loans
            FROM loan_summary
            """
        ).fetchone()

        cust_count = int(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])

        today_txs = conn.execute(
            """
            SELECT
                col.id,
                col.collection_date,
                col.amount_paise,
                col.remarks,
                col.kind,
                col.reversed,
                l.loan_number,
                c.account_no,
                c.name AS customer_name,
                c.place
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            WHERE col.collection_date = ?
            ORDER BY col.id DESC
            """,
            (t_iso,),
        ).fetchall()

    return {
        "today_iso": t_iso,
        "today_collection_paise": int(today_agg["today_total_paise"] or 0),
        "today_entries_count": int(today_agg["today_entries_count"] or 0),
        "total_given_paise": int(loan_agg["total_given_paise"] or 0),
        "total_payable_paise": int(loan_agg["total_payable_paise"] or 0),
        "total_collected_paise": int(loan_agg["total_collected_paise"] or 0),
        "outstanding_balance_paise": int(loan_agg["outstanding_balance_paise"] or 0),
        "active_loans": int(loan_agg["active_loans"] or 0),
        "completed_loans": int(loan_agg["completed_loans"] or 0),
        "total_customers": cust_count,
        "today_transactions": [dict(r) for r in today_txs],
    }


def get_day_end_sheet_rows(
    collection_date: str | None = None,
    *,
    search: str = "",
    include_completed: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """Return Day-End Entry Sheet rows in customer route order and total saved for the date.

    Each active loan appears as its own row.
    """
    c_iso = parse_any_date(collection_date) if collection_date else today_iso()
    status_cond = "" if include_completed else "AND ls.loan_status = 'Active'"

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                ls.loan_id,
                ls.customer_id,
                ls.loan_number,
                ls.account_no,
                ls.route_order,
                ls.customer_name,
                ls.place,
                ls.business,
                ls.phone,
                ls.given_paise,
                ls.payable_paise AS loan_total_paise,
                ls.total_collected_paise,
                ls.balance_paise AS loan_balance_paise,
                ls.start_date,
                ls.due_date,
                ls.collection_frequency AS frequency,
                ls.loan_status,
                COALESCE(dc.day_total_paise, 0) AS today_collection_paise,
                COALESCE(dc.day_count, 0) AS today_entry_count
            FROM loan_summary ls
            LEFT JOIN (
                SELECT
                    loan_id,
                    SUM(amount_paise) AS day_total_paise,
                    COUNT(id) AS day_count
                FROM collections
                WHERE collection_date = ?
                GROUP BY loan_id
            ) dc ON dc.loan_id = ls.loan_id
            WHERE ls.customer_status = 'Active'
              {status_cond}
            ORDER BY ls.route_order ASC, ls.customer_id ASC, ls.start_date ASC, ls.loan_id ASC
            """,
            (c_iso,),
        ).fetchall()

        total_saved_row = conn.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) AS total FROM collections WHERE collection_date = ?",
            (c_iso,),
        ).fetchone()
        total_saved_paise = int(total_saved_row["total"] or 0)

    result: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, start=1):
        d = dict(r)
        d["sno"] = idx
        due_status, days_rem = compute_due_status(
            d["due_date"], int(d["loan_balance_paise"]), c_iso
        )
        d["due_status"] = due_status
        d["days_remaining"] = days_rem
        if search and not _matches_search(
            d, search, ("account_no", "customer_name", "business", "place", "loan_number")
        ):
            continue
        result.append(d)
    return result, total_saved_paise


# ---------------------------------------------------------------------------
# Collections (Batch Save & Reversal)
# ---------------------------------------------------------------------------

def save_collection_batch(
    entries: list[dict[str, Any]],
    collection_date: str,
    *,
    allow_overpayment: bool = False,
    pin_override: str | None = None,
    today_override: str | None = None,
) -> dict[str, Any]:
    """Save a batch of collections atomically (all-or-nothing) in one transaction.

    Each entry dict expects:
        - row_no (int, 1-based display row for clear error messages)
        - loan_id (int)
        - amount_paise (int, positive)
        - remarks (str, optional)
        - entry_token (str, optional — auto-generated UUID if omitted)
    """
    if not entries:
        raise ValidationError("No collection amounts entered to save.")

    ref_today = parse_any_date(today_override) if today_override else today_iso()
    try:
        c_iso = validate_collection_date(collection_date, today=ref_today)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    # Verify manager PIN before allowing overpayment override.
    overpayment_authorized = False
    if allow_overpayment:
        if not pin_override or not verify_manager_pin(pin_override):
            raise ValidationError("Invalid Manager PIN for overpayment override.")
        overpayment_authorized = True

    row_errors: list[tuple[int, str]] = []
    overpayment_issues: list[tuple[int, str, int, int]] = []  # (row_no, name, amount, balance)
    seen_tokens: set[str] = set()
    prepared: list[dict[str, Any]] = []

    with write_tx() as conn:
        # Track cumulative amounts entered per loan in this batch (in case caller passes same loan twice).
        batch_loan_totals: dict[int, int] = {}

        for idx, entry in enumerate(entries, start=1):
            row_no = int(entry.get("row_no", idx))
            loan_id = entry.get("loan_id")
            amount_paise = entry.get("amount_paise")
            remarks = normalize_text(entry.get("remarks", ""))
            token = str(entry.get("entry_token") or uuid.uuid4().hex).strip()

            if loan_id is None:
                row_errors.append((row_no, "Missing loan reference."))
                continue
            loan_id = int(loan_id)

            if not isinstance(amount_paise, int) or amount_paise <= 0:
                row_errors.append((row_no, "Amount must be a positive number."))
                continue

            if not token:
                row_errors.append((row_no, "Invalid entry token."))
                continue

            if token in seen_tokens:
                row_errors.append((row_no, "Duplicate entry detected in this submission."))
                continue
            seen_tokens.add(token)

            existing_tok = conn.execute(
                "SELECT id FROM collections WHERE entry_token = ?", (token,)
            ).fetchone()
            if existing_tok:
                row_errors.append((row_no, "This entry was already saved (duplicate token)."))
                continue

            loan_row = conn.execute(
                "SELECT * FROM loan_summary WHERE loan_id = ?", (loan_id,)
            ).fetchone()
            if not loan_row:
                row_errors.append((row_no, f"Loan ID {loan_id} was not found."))
                continue

            try:
                validate_collection_date(
                    c_iso, loan_start_iso=loan_row["start_date"], today=ref_today
                )
            except ValueError as exc:
                row_errors.append((row_no, str(exc)))
                continue

            prior_batch = batch_loan_totals.get(loan_id, 0)
            available_balance = int(loan_row["balance_paise"]) - prior_batch
            if amount_paise > available_balance:
                overpayment_issues.append((
                    row_no,
                    str(loan_row["customer_name"]),
                    amount_paise,
                    max(0, available_balance),
                ))
                if not overpayment_authorized:
                    row_errors.append((
                        row_no,
                        f"Amount {format_inr(amount_paise)} exceeds balance "
                        f"{format_inr(max(0, available_balance))} for {loan_row['customer_name']}.",
                    ))
                    continue

            batch_loan_totals[loan_id] = prior_batch + amount_paise
            prepared.append({
                "loan_id": loan_id,
                "collection_date": c_iso,
                "amount_paise": amount_paise,
                "remarks": remarks,
                "entry_token": token,
                "customer_name": loan_row["customer_name"],
                "loan_number": loan_row["loan_number"],
            })

        if row_errors:
            # Raise dedicated OverpaymentError if ALL errors are solely overpayments so UI can offer PIN override.
            if overpayment_issues and len(overpayment_issues) == len(row_errors) and not overpayment_authorized:
                details = "; ".join(
                    f"Row {rn} ({nm}): entered {format_inr(amt)} vs balance {format_inr(bal)}"
                    for rn, nm, amt, bal in overpayment_issues
                )
                raise OverpaymentError(f"Overpayment detected: {details}")
            raise BatchValidationError(row_errors)

        ts = now_timestamp()
        total_paise = 0
        affected_loans: set[int] = set()
        inserted_ids: list[int] = []

        for item in prepared:
            cur = conn.execute(
                """
                INSERT INTO collections (
                    loan_id, collection_date, amount_paise, remarks,
                    kind, reverses_id, reversed, entry_token, created_at
                ) VALUES (?, ?, ?, ?, 'Payment', NULL, 0, ?, ?)
                """,
                (
                    item["loan_id"],
                    item["collection_date"],
                    item["amount_paise"],
                    item["remarks"],
                    item["entry_token"],
                    ts,
                ),
            )
            inserted_ids.append(int(cur.lastrowid))
            total_paise += int(item["amount_paise"])
            affected_loans.add(item["loan_id"])

        completed_loans: list[int] = []
        for lid in affected_loans:
            new_status, _ = _recalculate_loan_status(conn, lid, event_date_iso=c_iso)
            if new_status == "Completed":
                completed_loans.append(lid)

        _bump_data_version(conn)

    return {
        "saved_count": len(prepared),
        "total_paise": total_paise,
        "collection_date": c_iso,
        "inserted_ids": inserted_ids,
        "completed_loans": completed_loans,
    }


def reverse_collection(
    collection_id: int,
    reason: str,
    *,
    entry_token: str | None = None,
) -> dict[str, Any]:
    """Reverse an existing Payment collection with a negative Reversal entry."""
    reason_clean = validate_required(reason, "Reversal reason")
    token = (entry_token or uuid.uuid4().hex).strip()

    with write_tx() as conn:
        orig = conn.execute(
            "SELECT * FROM collections WHERE id = ?", (int(collection_id),)
        ).fetchone()
        if not orig:
            raise ValidationError("Collection record not found.")
        if orig["kind"] != "Payment":
            raise ValidationError("Only Payment entries can be reversed (not a reversal entry).")
        if int(orig["reversed"]) == 1:
            raise ValidationError("This collection entry has already been reversed.")

        dup_tok = conn.execute(
            "SELECT id FROM collections WHERE entry_token = ?", (token,)
        ).fetchone()
        if dup_tok:
            raise DuplicateEntryError("Duplicate reversal token.")

        ts = now_timestamp()
        reversal_remarks = f"REVERSAL: {reason_clean}"
        neg_amount = -int(orig["amount_paise"])

        cur = conn.execute(
            """
            INSERT INTO collections (
                loan_id, collection_date, amount_paise, remarks,
                kind, reverses_id, reversed, entry_token, created_at
            ) VALUES (?, ?, ?, ?, 'Reversal', ?, 0, ?, ?)
            """,
            (
                int(orig["loan_id"]),
                orig["collection_date"],
                neg_amount,
                reversal_remarks,
                int(orig["id"]),
                token,
                ts,
            ),
        )
        reversal_id = int(cur.lastrowid)

        conn.execute(
            "UPDATE collections SET reversed = 1 WHERE id = ?",
            (int(orig["id"]),),
        )

        new_status, new_balance = _recalculate_loan_status(conn, int(orig["loan_id"]))
        _bump_data_version(conn)

    return {
        "reversal_id": reversal_id,
        "original_id": int(collection_id),
        "loan_id": int(orig["loan_id"]),
        "amount_paise": neg_amount,
        "collection_date": orig["collection_date"],
        "loan_status": new_status,
        "balance_paise": new_balance,
    }


def list_collections(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str = "",
    loan_id: int | None = None,
    customer_id: int | None = None,
) -> list[dict[str, Any]]:
    """List collection entries (Payments and Reversals) with filters."""
    where = []
    params: list[Any] = []
    if date_from:
        where.append("col.collection_date >= ?")
        params.append(parse_any_date(date_from))
    if date_to:
        where.append("col.collection_date <= ?")
        params.append(parse_any_date(date_to))
    if loan_id is not None:
        where.append("col.loan_id = ?")
        params.append(int(loan_id))
    if customer_id is not None:
        where.append("c.id = ?")
        params.append(int(customer_id))

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                col.id,
                col.loan_id,
                col.collection_date,
                col.amount_paise,
                col.remarks,
                col.kind,
                col.reverses_id,
                col.reversed,
                col.entry_token,
                col.created_at,
                l.loan_number,
                l.status AS loan_status,
                c.id AS customer_id,
                c.account_no,
                c.name AS customer_name,
                c.business,
                c.place,
                c.route_order
            FROM collections col
            JOIN loans l ON l.id = col.loan_id
            JOIN customers c ON c.id = l.customer_id
            {where_sql}
            ORDER BY col.collection_date DESC, col.id DESC
            """,
            params,
        ).fetchall()

    result = [dict(r) for r in rows]
    if search:
        result = [
            r for r in result
            if _matches_search(r, search, ("account_no", "customer_name", "business", "place", "loan_number", "remarks"))
        ]
    return result
