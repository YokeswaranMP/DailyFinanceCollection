"""SQLite database management, schema, triggers, views, and safe migrations."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import (
    DEFAULT_MANAGER_PIN,
    configure_logging,
    ensure_dirs,
    get_paths,
    hash_pin,
)
from app.money import now_timestamp

SCHEMA_VERSION = 1

REQUIRED_TABLES = ("customers", "loans", "collections", "settings")

DEFAULT_SHEET_COLUMNS = [
    {"id": "sno", "label": "S.No", "width": 55, "visible": True, "locked": True},
    {"id": "account_no", "label": "Account Number", "width": 115, "visible": True, "locked": False},
    {"id": "customer_name", "label": "Customer Name", "width": 200, "visible": True, "locked": True},
    {"id": "place", "label": "Place", "width": 130, "visible": True, "locked": False},
    {"id": "business", "label": "Business", "width": 135, "visible": True, "locked": False},
    {"id": "loan_total", "label": "Loan Total Amount", "width": 125, "visible": True, "locked": False},
    {"id": "due_date", "label": "Due Date", "width": 100, "visible": True, "locked": False},
    {"id": "due_status", "label": "Due Status", "width": 105, "visible": True, "locked": False},
    {"id": "loan_balance", "label": "Loan Balance Amount", "width": 130, "visible": True, "locked": False},
    {"id": "today_collection", "label": "Today Collection", "width": 120, "visible": True, "locked": False},
    {"id": "amount_received", "label": "Amount Received", "width": 130, "visible": True, "locked": True},
    {"id": "remarks", "label": "Remarks", "width": 150, "visible": True, "locked": False},
    {"id": "loan_number", "label": "Loan Number", "width": 105, "visible": False, "locked": False},
    {"id": "frequency", "label": "Frequency", "width": 85, "visible": False, "locked": False},
    {"id": "phone", "label": "Phone", "width": 115, "visible": False, "locked": False},
]

DEFAULT_EXPORT_TEMPLATE_COLUMNS = [
    {"id": "sno", "label": "S.No", "width": 7, "visible": True, "locked": True},
    {"id": "account_no", "label": "Acc.No", "width": 13, "visible": True, "locked": False},
    {"id": "customer_name", "label": "Customer", "width": 26, "visible": True, "locked": True},
    {"id": "place", "label": "Place", "width": 17, "visible": True, "locked": False},
    {"id": "business", "label": "Business", "width": 18, "visible": True, "locked": False},
    {"id": "loan_total", "label": "Loan Total Amount", "width": 16, "visible": True, "locked": False},
    {"id": "phone", "label": "Phone", "width": 14, "visible": False, "locked": False},
    {"id": "loan_number", "label": "Loan Number", "width": 13, "visible": False, "locked": False},
    {"id": "loan_balance", "label": "Loan Balance", "width": 15, "visible": False, "locked": False},
    {"id": "due_date", "label": "Due Date", "width": 13, "visible": False, "locked": False},
    {"id": "frequency", "label": "Collection Frequency", "width": 14, "visible": False, "locked": False},
    {"id": "remarks", "label": "Remarks", "width": 20, "visible": False, "locked": False},
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_no TEXT NOT NULL DEFAULT '',
    route_order INTEGER NOT NULL,
    name TEXT NOT NULL,
    business TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Archived')),
    created_at TEXT NOT NULL,
    modified_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_account_no_unique
    ON customers (LOWER(TRIM(account_no)))
    WHERE TRIM(account_no) != '';

CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_identity_unique
    ON customers (LOWER(TRIM(name)), LOWER(TRIM(business)), LOWER(TRIM(place)));

CREATE INDEX IF NOT EXISTS idx_customers_route_order ON customers (route_order);
CREATE INDEX IF NOT EXISTS idx_customers_status ON customers (status);

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    loan_number TEXT NOT NULL,
    given_paise INTEGER NOT NULL CHECK (given_paise > 0),
    payable_paise INTEGER NOT NULL CHECK (payable_paise > 0),
    start_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    collection_frequency TEXT NOT NULL CHECK (collection_frequency IN ('Daily', 'Weekly')),
    completion_date TEXT,
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Completed')),
    closed_date TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    modified_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_loans_number_unique
    ON loans (LOWER(TRIM(loan_number)));

CREATE INDEX IF NOT EXISTS idx_loans_customer_id ON loans (customer_id);
CREATE INDEX IF NOT EXISTS idx_loans_status ON loans (status);
CREATE INDEX IF NOT EXISTS idx_loans_due_date ON loans (due_date);

CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id INTEGER NOT NULL,
    collection_date TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise != 0),
    remarks TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL CHECK (kind IN ('Payment', 'Reversal')),
    reverses_id INTEGER,
    reversed INTEGER NOT NULL DEFAULT 0 CHECK (reversed IN (0, 1)),
    entry_token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    FOREIGN KEY (loan_id) REFERENCES loans (id) ON DELETE RESTRICT,
    FOREIGN KEY (reverses_id) REFERENCES collections (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_collections_loan_id ON collections (loan_id);
CREATE INDEX IF NOT EXISTS idx_collections_date ON collections (collection_date);
CREATE INDEX IF NOT EXISTS idx_collections_reverses_id ON collections (reverses_id);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Financial integrity triggers
CREATE TRIGGER IF NOT EXISTS trg_collections_validate_insert
BEFORE INSERT ON collections
BEGIN
    SELECT CASE
        WHEN NEW.kind = 'Payment' AND NEW.amount_paise <= 0 THEN
            RAISE(ABORT, 'Payment amount must be positive.')
        WHEN NEW.kind = 'Payment' AND NEW.reverses_id IS NOT NULL THEN
            RAISE(ABORT, 'Payment entry cannot reference a reversed entry.')
        WHEN NEW.kind = 'Payment' AND NEW.reversed != 0 THEN
            RAISE(ABORT, 'New payment cannot start marked as reversed.')
        WHEN NEW.kind = 'Reversal' AND NEW.amount_paise >= 0 THEN
            RAISE(ABORT, 'Reversal amount must be negative.')
        WHEN NEW.kind = 'Reversal' AND NEW.reverses_id IS NULL THEN
            RAISE(ABORT, 'Reversal entry must reference the original collection.')
        WHEN NEW.kind = 'Reversal' AND NEW.reversed != 0 THEN
            RAISE(ABORT, 'Reversal entry cannot be marked as reversed.')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_collections_no_delete
BEFORE DELETE ON collections
BEGIN
    SELECT RAISE(ABORT, 'Collection records cannot be deleted. Use Reversal instead.');
END;

CREATE TRIGGER IF NOT EXISTS trg_collections_immutable_update
BEFORE UPDATE ON collections
BEGIN
    SELECT CASE
        WHEN NEW.id != OLD.id
          OR NEW.loan_id != OLD.loan_id
          OR NEW.collection_date != OLD.collection_date
          OR NEW.amount_paise != OLD.amount_paise
          OR NEW.remarks != OLD.remarks
          OR NEW.kind != OLD.kind
          OR COALESCE(NEW.reverses_id, -1) != COALESCE(OLD.reverses_id, -1)
          OR NEW.entry_token != OLD.entry_token
          OR NEW.created_at != OLD.created_at THEN
            RAISE(ABORT, 'Saved collection records are immutable; only the reversed flag may change.')
        WHEN OLD.reversed = 1 AND NEW.reversed = 0 THEN
            RAISE(ABORT, 'A reversed collection cannot be unmarked.')
        WHEN OLD.kind = 'Reversal' AND NEW.reversed = 1 THEN
            RAISE(ABORT, 'A reversal entry cannot itself be reversed.')
    END;
END;

DROP VIEW IF EXISTS loan_summary;
CREATE VIEW loan_summary AS
SELECT
    l.id AS loan_id,
    l.customer_id,
    l.loan_number,
    l.given_paise,
    l.payable_paise,
    l.start_date,
    l.due_date,
    l.collection_frequency,
    l.completion_date,
    l.status AS loan_status,
    l.closed_date,
    l.notes AS loan_notes,
    l.created_at AS loan_created_at,
    l.modified_at AS loan_modified_at,
    c.account_no,
    c.route_order,
    c.name AS customer_name,
    c.business,
    c.place,
    c.phone,
    c.status AS customer_status,
    COALESCE(SUM(col.amount_paise), 0) AS total_collected_paise,
    l.payable_paise - COALESCE(SUM(col.amount_paise), 0) AS balance_paise,
    COUNT(col.id) AS collection_count
FROM loans l
JOIN customers c ON c.id = l.customer_id
LEFT JOIN collections col ON col.loan_id = l.id
GROUP BY l.id;
"""


def get_db_path() -> Path:
    return get_paths()["db_path"]


def connect(db_path: Path | None = None, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a short-lived SQLite connection with foreign keys enabled."""
    target = Path(db_path) if db_path else get_db_path()
    if readonly:
        uri = f"file:{target.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(target), timeout=15.0, isolation_level=None)
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("PRAGMA synchronous = FULL;")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def read_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a short-lived read connection that closes cleanly."""
    conn = connect(db_path, readonly=False)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_tx(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a short-lived connection inside a BEGIN IMMEDIATE transaction."""
    conn = connect(db_path, readonly=False)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _get_applied_migrations(conn: sqlite3.Connection) -> set[int]:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not row:
        return set()
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {int(r["version"]) for r in rows}


def get_pending_migrations(db_path: Path | None = None) -> list[int]:
    """Return migration versions that have not yet been applied to an existing DB."""
    target = Path(db_path) if db_path else get_db_path()
    if not target.exists():
        return []
    with read_conn(target) as conn:
        applied = _get_applied_migrations(conn)
    all_versions = [v for v, _, _ in MIGRATIONS]
    return [v for v in all_versions if v not in applied]


def _migration_v1(conn: sqlite3.Connection) -> None:
    """Initial schema baseline (tables, indexes, triggers, view)."""
    conn.executescript(SCHEMA_SQL)


# Ordered list of (version, description, callable(conn)).
# Add future schema migrations here; they run atomically after pre-migration backup.
MIGRATIONS: list[tuple[int, str, callable]] = [
    (1, "Initial schema with customers, loans, collections, settings, triggers, and loan_summary view", _migration_v1),
]


def _seed_default_settings(conn: sqlite3.Connection) -> None:
    defaults = {
        "shop_name": "Daily Finance Collection",
        "text_size": "Normal",
        "sheet_columns": json.dumps(DEFAULT_SHEET_COLUMNS),
        "export_template_columns": json.dumps(DEFAULT_EXPORT_TEMPLATE_COLUMNS),
        "export_default_days": "3",
        "data_version": "0",
        "last_data_change_at": "",
        "last_backup_data_version": "0",
    }
    for key, value in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )
    # Create default manager PIN hash only if no PIN hash exists yet.
    existing_pin = conn.execute(
        "SELECT value FROM settings WHERE key = 'manager_pin_hash'"
    ).fetchone()
    if not existing_pin or not existing_pin["value"]:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('manager_pin_hash', ?)",
            (hash_pin(DEFAULT_MANAGER_PIN),),
        )


def apply_migrations(db_path: Path | None = None) -> list[int]:
    """Ensure schema exists, apply any pending migrations, and seed defaults.

    Returns the list of newly applied migration versions.
    """
    ensure_dirs()
    logger = configure_logging()
    target = Path(db_path) if db_path else get_db_path()
    newly_applied: list[int] = []

    conn = connect(target, readonly=False)
    try:
        # Ensure schema_migrations table exists first without altering existing data.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        applied = _get_applied_migrations(conn)
        for version, description, fn in MIGRATIONS:
            if version in applied:
                continue
            logger.info("Applying database migration v%s: %s", version, description)
            fn(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
                (version, description, now_timestamp()),
            )
            newly_applied.append(version)

        # Always ensure triggers/view/defaults exist and are healthy.
        conn.executescript(SCHEMA_SQL)
        conn.execute("BEGIN IMMEDIATE;")
        _seed_default_settings(conn)
        conn.execute("COMMIT;")
    except Exception:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
        except Exception:
            pass
        raise
    finally:
        conn.close()

    return newly_applied


def init_db(db_path: Path | None = None, *, backup_before_migrate: callable | None = None) -> list[int]:
    """Initialize database safely, optionally backing up before migrations."""
    ensure_dirs()
    target = Path(db_path) if db_path else get_db_path()
    if target.exists() and backup_before_migrate is not None:
        pending = get_pending_migrations(target)
        if pending:
            backup_before_migrate(reason="pre-migration")
    return apply_migrations(target)


def verify_database_file(path: Path) -> dict[str, int]:
    """Verify a SQLite file is readable, passes integrity_check, has required tables, and return counts."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        raise ValueError("Database file is missing or empty.")

    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10.0)
    try:
        integrity = conn.execute("PRAGMA integrity_check;").fetchall()
        if not integrity or integrity[0][0].lower() != "ok":
            raise ValueError(f"Database integrity check failed: {integrity}")

        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = [t for t in REQUIRED_TABLES if t not in tables]
        if missing:
            raise ValueError(f"Database is missing required tables: {', '.join(missing)}")

        counts = {}
        for t in ("customers", "loans", "collections"):
            counts[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
        return counts
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Invalid or corrupt SQLite database: {exc}") from exc
    finally:
        conn.close()
