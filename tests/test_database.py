"""Unit tests for SQLite schema, constraints, triggers, views, and migrations."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from app.backup import create_backup
from app.config import verify_pin
from app.db import (
    connect,
    get_db_path,
    get_pending_migrations,
    init_db,
    read_conn,
    verify_database_file,
    write_tx,
)
from app.money import now_timestamp


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("FINANCE_HOME")
        os.environ["FINANCE_HOME"] = self._tmp.name
        init_db()

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("FINANCE_HOME", None)
        else:
            os.environ["FINANCE_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_schema_and_default_pin_hashed(self):
        counts = verify_database_file(get_db_path())
        self.assertEqual(counts, {"customers": 0, "loans": 0, "collections": 0})
        with read_conn() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'manager_pin_hash'").fetchone()
            self.assertIsNotNone(row)
            self.assertNotEqual(row["value"], "1234")
            self.assertTrue(row["value"].startswith("pbkdf2_sha256$"))
            self.assertTrue(verify_pin("1234", row["value"]))
            self.assertFalse(verify_pin("9999", row["value"]))

    def test_unique_account_number_and_customer_identity(self):
        ts = now_timestamp()
        with write_tx() as conn:
            conn.execute(
                "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                "VALUES ('AC1001', 1, 'Ramesh', 'Tea Shop', 'Town', ?, ?)",
                (ts, ts),
            )
            # Case-insensitive duplicate account number rejected
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                    "VALUES ('ac1001', 2, 'Suresh', 'Bakery', 'Town', ?, ?)",
                    (ts, ts),
                )
            # Duplicate normalized identity rejected
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                    "VALUES ('AC1002', 2, 'ramesh', 'tea shop', 'town', ?, ?)",
                    (ts, ts),
                )
            # Legacy blank account numbers are allowed in DB
            conn.execute(
                "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                "VALUES ('', 2, 'Legacy One', 'Shop', 'OldTown', ?, ?)",
                (ts, ts),
            )
            conn.execute(
                "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                "VALUES ('', 3, 'Legacy Two', 'Shop', 'OldTown', ?, ?)",
                (ts, ts),
            )

    def test_foreign_keys_and_collection_triggers(self):
        ts = now_timestamp()
        with write_tx() as conn:
            # Invalid customer FK fails
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO loans (customer_id, loan_number, given_paise, payable_paise, start_date, due_date, collection_frequency, created_at, modified_at) "
                    "VALUES (9999, 'LN-1', 10000, 12000, '2026-12-01', '2027-03-11', 'Daily', ?, ?)",
                    (ts, ts),
                )
            conn.execute(
                "INSERT INTO customers (account_no, route_order, name, business, place, created_at, modified_at) "
                "VALUES ('AC1', 1, 'Anand', 'Trade', 'East', ?, ?)",
                (ts, ts),
            )
            cid = conn.execute("SELECT id FROM customers WHERE account_no='AC1'").fetchone()["id"]
            conn.execute(
                "INSERT INTO loans (customer_id, loan_number, given_paise, payable_paise, start_date, due_date, collection_frequency, created_at, modified_at) "
                "VALUES (?, 'LN-1', 100000, 120000, '2026-12-01', '2027-03-11', 'Daily', ?, ?)",
                (cid, ts, ts),
            )
            lid = conn.execute("SELECT id FROM loans WHERE loan_number='LN-1'").fetchone()["id"]

            # Payment must be positive
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO collections (loan_id, collection_date, amount_paise, kind, entry_token, created_at) "
                    "VALUES (?, '2026-12-02', -5000, 'Payment', 'tok1', ?)",
                    (lid, ts),
                )
            # Reversal must be negative and reference original
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO collections (loan_id, collection_date, amount_paise, kind, entry_token, created_at) "
                    "VALUES (?, '2026-12-02', 5000, 'Reversal', 'tok2', ?)",
                    (lid, ts),
                )

            # Valid payment
            conn.execute(
                "INSERT INTO collections (loan_id, collection_date, amount_paise, remarks, kind, entry_token, created_at) "
                "VALUES (?, '2026-12-02', 20000, 'ok', 'Payment', 'tok_ok', ?)",
                (lid, ts),
            )
            col_id = conn.execute("SELECT id FROM collections WHERE entry_token='tok_ok'").fetchone()["id"]

            # Cannot physically delete collection
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM collections WHERE id = ?", (col_id,))

            # Cannot modify saved amount
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE collections SET amount_paise = 30000 WHERE id = ?", (col_id,))

            # Can flip reversed 0 -> 1
            conn.execute("UPDATE collections SET reversed = 1 WHERE id = ?", (col_id,))
            # Cannot flip reversed back 1 -> 0
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE collections SET reversed = 0 WHERE id = ?", (col_id,))

            # Verify loan_summary view
            summary = conn.execute("SELECT * FROM loan_summary WHERE loan_id = ?", (lid,)).fetchone()
            self.assertEqual(summary["total_collected_paise"], 20000)
            self.assertEqual(summary["balance_paise"], 100000)

    def test_pre_migration_backup_hook(self):
        # Remove migration record to simulate older schema DB
        with write_tx() as conn:
            conn.execute("DELETE FROM schema_migrations WHERE version = 1")
        self.assertEqual(get_pending_migrations(), [1])
        called = []
        init_db(backup_before_migrate=lambda reason="pre-migration": (called.append(reason), create_backup(reason=reason, mark_version=False)))
        self.assertEqual(called, ["pre-migration"])
        self.assertEqual(get_pending_migrations(), [])


if __name__ == "__main__":
    unittest.main()
