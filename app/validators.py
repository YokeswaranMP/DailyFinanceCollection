"""Validation helpers and domain exceptions."""

from __future__ import annotations

import re

_WHITESPACE_RE = re.compile(r"\s+")


class FinanceAppError(Exception):
    """Base domain exception."""


class ValidationError(FinanceAppError):
    """Raised when user input violates business rules."""


class DuplicateEntryError(FinanceAppError):
    """Raised when a duplicate customer, account number, loan, or token is submitted."""


class OverpaymentError(FinanceAppError):
    """Raised when a payment exceeds the loan's outstanding balance without override."""


class BatchValidationError(FinanceAppError):
    """Raised when one or more rows in a Day-End batch fail validation."""

    def __init__(self, row_errors: list[tuple[int, str]]):
        self.row_errors = row_errors
        lines = [f"Row {row_no}: {msg}" for row_no, msg in row_errors]
        super().__init__("\n".join(lines))


def normalize_text(value: str | None) -> str:
    """Trim and collapse internal whitespace."""
    if not value:
        return ""
    return _WHITESPACE_RE.sub(" ", str(value).strip())


def normalize_account_no(value: str | None) -> str:
    """Normalize account number by trimming whitespace."""
    return normalize_text(value)


def normalize_phone(value: str | None) -> str:
    """Trim phone number keeping digits, +, -, and spaces."""
    if not value:
        return ""
    return _WHITESPACE_RE.sub(" ", str(value).strip())


def validate_required(value: str | None, field_name: str) -> str:
    cleaned = normalize_text(value)
    if not cleaned:
        raise ValidationError(f"{field_name} is required.")
    return cleaned


def validate_frequency(value: str | None) -> str:
    cleaned = normalize_text(value).capitalize()
    if cleaned not in ("Daily", "Weekly"):
        raise ValidationError("Collection Frequency must be either Daily or Weekly.")
    return cleaned
