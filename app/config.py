"""Application paths, environment resolution, logging, and PIN hashing."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent


def get_finance_home() -> Path:
    """Return the user data directory outside the program directory.

    Uses FINANCE_HOME environment variable if set (for testing or custom paths),
    otherwise defaults to ~/FinanceCollection.
    """
    env_home = os.environ.get("FINANCE_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return (Path.home() / "FinanceCollection").resolve()


def get_paths() -> dict[str, Path]:
    """Return all standard application data directories and file paths."""
    home = get_finance_home()
    data_dir = home / "Data"
    backup_dir = home / "Backup"
    archive_dir = backup_dir / "Archive"
    exports_dir = home / "Exports"
    logs_dir = home / "Logs"
    return {
        "home": home,
        "data_dir": data_dir,
        "db_path": data_dir / "finance.db",
        "backup_status_path": data_dir / "backup_status.json",
        "backup_dir": backup_dir,
        "archive_dir": archive_dir,
        "exports_dir": exports_dir,
        "logs_dir": logs_dir,
        "log_path": logs_dir / "app.log",
    }


def ensure_dirs() -> dict[str, Path]:
    """Create all required user data folders safely if they do not exist."""
    paths = get_paths()
    for key in ("home", "data_dir", "backup_dir", "archive_dir", "exports_dir", "logs_dir"):
        paths[key].mkdir(parents=True, exist_ok=True)
    return paths


def configure_logging() -> logging.Logger:
    """Configure local rotating file logging without exposing sensitive values."""
    paths = ensure_dirs()
    logger = logging.getLogger("finance_app")
    logger.setLevel(logging.INFO)
    log_path = paths["log_path"]

    # Avoid duplicate handlers when reconfigured or during tests.
    existing_paths = {
        getattr(h, "baseFilename", None) for h in logger.handlers
    }
    if str(log_path) not in existing_paths:
        # Remove stale handlers pointing at old FINANCE_HOME paths.
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        from logging.handlers import RotatingFileHandler

        fh = RotatingFileHandler(
            log_path, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    return logger


# ---------------------------------------------------------------------------
# Manager PIN hashing (salted PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------

PIN_ITERATIONS = 200_000
DEFAULT_MANAGER_PIN = "1234"


def hash_pin(pin: str) -> str:
    """Hash a manager PIN with a random salt using PBKDF2-HMAC-SHA256."""
    pin_str = (pin or "").strip()
    if not pin_str:
        raise ValueError("PIN cannot be empty.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin_str.encode("utf-8"), salt, PIN_ITERATIONS)
    return f"pbkdf2_sha256${PIN_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Verify a plaintext PIN against a stored PBKDF2 hash in constant time."""
    if not pin or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha256", pin.strip().encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual, expected)
