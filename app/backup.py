"""Safe SQLite online backups, verification, retention archiving, and restores."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from app.config import configure_logging, ensure_dirs, get_paths
from app.db import REQUIRED_TABLES, apply_migrations, connect, verify_database_file
from app.money import now_timestamp
from app.services import has_unsaved_backup_changes, mark_backup_completed_version

BACKUP_PREFIX = "Finance_Backup_"
SAFETY_PREFIX = "Finance_SafetyCopy_"
RETENTION_DAYS = 30


def _read_status() -> dict[str, Any]:
    path = get_paths()["backup_status_path"]
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_status(data: dict[str, Any]) -> None:
    paths = ensure_dirs()
    status_path = paths["backup_status_path"]
    tmp = status_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, status_path)


def get_backup_status() -> dict[str, Any]:
    """Return latest recorded backup status for UI footer and diagnostics."""
    status = _read_status()
    if not status:
        return {
            "ok": False,
            "last_backup_at": "",
            "last_backup_file": "",
            "last_error": "No backup has been created yet.",
            "counts": {},
        }
    return status


def _next_backup_filename(backup_dir: Path, date_str: str | None = None, prefix: str = BACKUP_PREFIX) -> Path:
    """Return a non-colliding backup path. Never overwrites existing backups."""
    d_str = date_str or dt.date.today().isoformat()
    candidate = backup_dir / f"{prefix}{d_str}.db"
    if not candidate.exists():
        return candidate
    ts = dt.datetime.now().strftime("%H-%M-%S")
    candidate = backup_dir / f"{prefix}{d_str}_{ts}.db"
    counter = 1
    while candidate.exists():
        candidate = backup_dir / f"{prefix}{d_str}_{ts}_{counter}.db"
        counter += 1
    return candidate


def _sqlite_backup_and_verify(src_path: Path, dst_final_path: Path) -> dict[str, int]:
    """Backup src_path into dst_final_path via a verified .partial file."""
    dst_final_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = dst_final_path.with_name(dst_final_path.name + ".partial")
    if partial_path.exists():
        partial_path.unlink()

    src_conn = None
    dst_conn = None
    try:
        src_conn = sqlite3.connect(f"file:{src_path.as_posix()}?mode=ro", uri=True, timeout=15.0)
        src_counts = {}
        for t in ("customers", "loans", "collections"):
            exists = src_conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            if exists:
                src_counts[t] = int(src_conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])

        dst_conn = sqlite3.connect(str(partial_path), timeout=15.0)
        src_conn.backup(dst_conn)
        dst_conn.commit()
        dst_conn.close()
        dst_conn = None
        src_conn.close()
        src_conn = None

        # Verify integrity, required tables, and matching row counts.
        dst_counts = verify_database_file(partial_path)
        for t in ("customers", "loans", "collections"):
            if t in src_counts and dst_counts.get(t) != src_counts[t]:
                raise ValueError(
                    f"Backup row count mismatch for {t}: expected {src_counts[t]}, got {dst_counts.get(t)}."
                )

        # Atomic rename only after verification succeeds.
        if dst_final_path.exists():
            raise FileExistsError(f"Refusing to overwrite existing backup: {dst_final_path}")
        os.replace(partial_path, dst_final_path)
        return dst_counts
    except Exception:
        if dst_conn is not None:
            try:
                dst_conn.close()
            except Exception:
                pass
        if src_conn is not None:
            try:
                src_conn.close()
            except Exception:
                pass
        if partial_path.exists():
            try:
                partial_path.unlink()
            except Exception:
                pass
        raise


def create_backup(
    *,
    reason: str = "manual",
    prefix: str = BACKUP_PREFIX,
    mark_version: bool = True,
) -> dict[str, Any]:
    """Create a verified online SQLite backup and update backup_status.json."""
    paths = ensure_dirs()
    logger = configure_logging()
    db_path = paths["db_path"]

    if not db_path.exists():
        msg = "Database file does not exist yet; backup skipped."
        logger.warning(msg)
        raise FileNotFoundError(msg)

    target_path = _next_backup_filename(paths["backup_dir"], prefix=prefix)
    try:
        counts = _sqlite_backup_and_verify(db_path, target_path)
        ts = now_timestamp()
        status = {
            "ok": True,
            "last_backup_at": ts,
            "last_backup_file": target_path.name,
            "last_backup_path": str(target_path),
            "last_reason": reason,
            "last_error": "",
            "counts": counts,
        }
        _write_status(status)
        if mark_version and prefix == BACKUP_PREFIX:
            try:
                mark_backup_completed_version()
            except Exception:
                # Non-fatal if DB doesn't yet have settings table (e.g. pre-migration).
                pass
        logger.info("Backup created (%s): %s | counts=%s", reason, target_path.name, counts)
        return status
    except Exception as exc:
        err_msg = str(exc)
        logger.error("Backup failed (%s): %s", reason, err_msg)
        prev = _read_status()
        status = {
            "ok": False,
            "last_backup_at": prev.get("last_backup_at", ""),
            "last_backup_file": prev.get("last_backup_file", ""),
            "last_backup_path": prev.get("last_backup_path", ""),
            "last_reason": reason,
            "last_error": err_msg,
            "counts": prev.get("counts", {}),
        }
        _write_status(status)
        raise


def has_backup_for_today() -> bool:
    """Return True if a valid non-partial backup file already exists for today."""
    backup_dir = get_paths()["backup_dir"]
    if not backup_dir.exists():
        return False
    today_str = dt.date.today().isoformat()
    for p in backup_dir.glob(f"{BACKUP_PREFIX}{today_str}*.db"):
        if p.is_file() and p.stat().st_size > 0:
            return True
    return False


def ensure_daily_backup() -> dict[str, Any] | None:
    """Create today's backup at startup if it is missing."""
    db_path = get_paths()["db_path"]
    if not db_path.exists():
        return None
    if has_backup_for_today():
        status = _read_status()
        if status.get("ok"):
            return status
        # Refresh status from newest valid backup if status file was absent.
        backups = list_backups(include_archived=False)
        if backups:
            newest = backups[0]
            try:
                counts = verify_database_file(Path(newest["path"]))
                status = {
                    "ok": True,
                    "last_backup_at": newest["modified_at"],
                    "last_backup_file": newest["filename"],
                    "last_backup_path": newest["path"],
                    "last_reason": "existing-daily",
                    "last_error": "",
                    "counts": counts,
                }
                _write_status(status)
                return status
            except Exception:
                pass
    return create_backup(reason="startup-daily")


def backup_if_changed(reason: str = "app-close") -> dict[str, Any] | None:
    """Create a backup only if data changed since the last completed backup."""
    db_path = get_paths()["db_path"]
    if not db_path.exists():
        return None
    try:
        if has_unsaved_backup_changes():
            return create_backup(reason=reason)
    except Exception:
        # Don't block caller if check fails; try recording failure via create_backup.
        return create_backup(reason=reason)
    return None


def archive_old_backups(retention_days: int = RETENTION_DAYS) -> list[str]:
    """Move backups older than retention_days into Backup/Archive/.

    Never deletes backups. Never moves the newest backup file.
    """
    paths = ensure_dirs()
    backup_dir = paths["backup_dir"]
    archive_dir = paths["archive_dir"]
    logger = configure_logging()

    files = sorted(
        [
            p for p in backup_dir.iterdir()
            if p.is_file() and p.suffix == ".db" and p.name.startswith((BACKUP_PREFIX, SAFETY_PREFIX))
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if len(files) <= 1:
        return []

    cutoff = dt.datetime.now() - dt.timedelta(days=retention_days)
    moved: list[str] = []

    # Always keep the newest backup in Backup/ regardless of age.
    for p in files[1:]:
        mtime = dt.datetime.fromtimestamp(p.stat().st_mtime)
        if mtime < cutoff:
            dst = archive_dir / p.name
            if dst.exists():
                stem = p.stem
                suffix = p.suffix
                counter = 1
                while dst.exists():
                    dst = archive_dir / f"{stem}_{counter}{suffix}"
                    counter += 1
            shutil.move(str(p), str(dst))
            moved.append(dst.name)
            logger.info("Archived old backup: %s -> Archive/%s", p.name, dst.name)
    return moved


def list_backups(*, include_archived: bool = True) -> list[dict[str, Any]]:
    """List available backup files sorted newest first."""
    paths = ensure_dirs()
    entries: list[dict[str, Any]] = []

    sources = [(paths["backup_dir"], False)]
    if include_archived:
        sources.append((paths["archive_dir"], True))

    for folder, is_archived in sources:
        if not folder.exists():
            continue
        for p in folder.iterdir():
            if not p.is_file() or p.suffix != ".db":
                continue
            stat = p.stat()
            mod_dt = dt.datetime.fromtimestamp(stat.st_mtime)
            entries.append({
                "filename": p.name,
                "path": str(p),
                "size_bytes": stat.st_size,
                "modified_at": mod_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "is_archived": is_archived,
                "is_safety_copy": p.name.startswith(SAFETY_PREFIX),
            })

    entries.sort(key=lambda e: (e["modified_at"], e["filename"]), reverse=True)
    return entries


def inspect_backup_file(backup_path: str | Path) -> dict[str, Any]:
    """Verify a backup file and return metadata and table row counts."""
    path = Path(backup_path)
    counts = verify_database_file(path)
    return {
        "filename": path.name,
        "path": str(path),
        "size_bytes": path.stat().st_size,
        "counts": counts,
    }


def restore_backup(backup_path: str | Path) -> dict[str, Any]:
    """Safely restore a verified backup while protecting the live database.

    Steps:
        1. Verify selected backup file.
        2. Stage restore into a temporary file via SQLite backup API.
        3. Verify staged file and run required migrations on it.
        4. Create a safety copy of the current live database (if it exists).
        5. Atomically swap staged file into place as finance.db.
    """
    paths = ensure_dirs()
    logger = configure_logging()
    src = Path(backup_path).resolve()
    live_db = paths["db_path"]

    # Step 1: Reject corrupt or unrelated SQLite files before touching anything.
    src_counts = verify_database_file(src)

    # Step 2: Stage into temporary file using SQLite backup API.
    staged = live_db.with_name(live_db.name + ".restore_staged")
    if staged.exists():
        staged.unlink()

    try:
        src_conn = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=15.0)
        dst_conn = sqlite3.connect(str(staged), timeout=15.0)
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            dst_conn.close()
            src_conn.close()

        # Step 3: Verify staged database and run migrations on it before swapping.
        verify_database_file(staged)
        apply_migrations(staged)
        final_counts = verify_database_file(staged)

        # Step 4: Safety copy of existing live database.
        safety_file = ""
        if live_db.exists():
            safety_path = _next_backup_filename(paths["backup_dir"], prefix=SAFETY_PREFIX)
            _sqlite_backup_and_verify(live_db, safety_path)
            safety_file = safety_path.name
            logger.info("Created pre-restore safety copy: %s", safety_file)

        # Step 5: Swap staged DB into live position atomically.
        os.replace(staged, live_db)

        ts = now_timestamp()
        status = {
            "ok": True,
            "last_backup_at": ts,
            "last_backup_file": src.name,
            "last_backup_path": str(src),
            "last_reason": "restore",
            "last_error": "",
            "counts": final_counts,
        }
        _write_status(status)
        logger.info("Restored database from %s | counts=%s", src.name, final_counts)

        return {
            "restored_from": src.name,
            "safety_copy": safety_file,
            "source_counts": src_counts,
            "counts": final_counts,
        }
    except Exception as exc:
        if staged.exists():
            try:
                staged.unlink()
            except Exception:
                pass
        logger.error("Restore failed from %s: %s", src, exc)
        raise
