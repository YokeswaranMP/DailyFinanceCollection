"""Unit tests for safe SQLite backups, retention archiving, rejection of corrupt files, and restore round-trips."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from app.backup import (
    archive_old_backups,
    create_backup,
    ensure_daily_backup,
    get_backup_status,
    inspect_backup_file,
    list_backups,
    restore_backup,
)
from app.config import get_paths
from app.db import init_db
from app.services import add_customer, add_loan, list_customers, save_collection_batch


class TestBackupAndRestore(unittest.TestCase):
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

    def test_daily_and_manual_backups_never_overwrite(self):
        b1 = ensure_daily_backup()
        self.assertIsNotNone(b1)
        self.assertTrue(b1["ok"])
        b2 = create_backup(reason="manual")
        self.assertNotEqual(b1["last_backup_file"], b2["last_backup_file"])
        self.assertEqual(len(list_backups(include_archived=False)), 2)
        self.assertTrue(get_backup_status()["ok"])

    def test_restore_round_trip_and_safety_copy(self):
        c1 = add_customer(account_no="AC1", name="Original Customer")
        l1 = add_loan(customer_id=c1["id"], loan_number="LN-1", given_paise=50000, payable_paise=60000, start_date="2026-12-01")
        save_collection_batch(
            [{"row_no": 1, "loan_id": l1["loan_id"], "amount_paise": 10000, "entry_token": "bkp_t1"}],
            "2026-12-05",
            today_override="2026-12-28",
        )
        bkp = create_backup(reason="before-extra")
        bkp_path = Path(bkp["last_backup_path"])

        # Add more data after backup
        add_customer(account_no="AC2", name="Extra Customer")
        self.assertEqual(len(list_customers()), 2)

        # Inspect & restore back to snapshot
        info = inspect_backup_file(bkp_path)
        self.assertEqual(info["counts"], {"customers": 1, "loans": 1, "collections": 1})

        res = restore_backup(bkp_path)
        self.assertTrue(res["safety_copy"].startswith("Finance_SafetyCopy_"))
        self.assertEqual(len(list_customers()), 1)
        self.assertEqual(list_customers()[0]["account_no"], "AC1")

        # Safety copy still contains the 2-customer state!
        safety_path = get_paths()["backup_dir"] / res["safety_copy"]
        self.assertEqual(inspect_backup_file(safety_path)["counts"]["customers"], 2)

    def test_corrupt_and_unrelated_sqlite_rejected(self):
        bad_file = Path(self._tmp.name) / "corrupt.db"
        bad_file.write_bytes(b"NOT A SQLITE DATABASE AT ALL")
        with self.assertRaises(ValueError):
            restore_backup(bad_file)

        unrelated = Path(self._tmp.name) / "unrelated.db"
        conn = sqlite3.connect(str(unrelated))
        conn.execute("CREATE TABLE other (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        with self.assertRaises(ValueError):
            restore_backup(unrelated)

    def test_archive_retention_never_moves_newest(self):
        b1 = create_backup(reason="old1")
        time.sleep(0.05)
        b2 = create_backup(reason="old2")

        # Make both older than 40 days
        old_ts = time.time() - 40 * 86400
        os.utime(b1["last_backup_path"], (old_ts, old_ts))
        os.utime(b2["last_backup_path"], (old_ts + 10, old_ts + 10))

        moved = archive_old_backups(retention_days=30)
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0], b1["last_backup_file"])
        # Newest backup stays in Backup/
        self.assertTrue(Path(b2["last_backup_path"]).exists())
        self.assertTrue((get_paths()["archive_dir"] / b1["last_backup_file"]).exists())


if __name__ == "__main__":
    unittest.main()
