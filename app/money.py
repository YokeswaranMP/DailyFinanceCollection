"""Exact integer-paise money arithmetic and ISO/display date utilities.

All monetary values are stored and calculated strictly as integer paise.
Floating-point arithmetic is never used for financial calculations.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

# Sensible maximum: ₹10,00,00,000 (100 Crore = 10,00,00,00,000 paise)
MAX_RUPEES = 100_000_000
MAX_PAISE = MAX_RUPEES * 100

DAILY_DEFAULT_DAYS = 100
WEEKLY_DEFAULT_DAYS = 70
DUE_SOON_DAYS = 7

_PREFIX_RE = re.compile(r"^\s*(?:₹|INR|Rs\.?|rs\.?)\s*", re.IGNORECASE)
_PLAIN_NUM_RE = re.compile(r"^[0-9,]+(?:\.[0-9]+)?$")
_INDIAN_DATE_RE = re.compile(r"^(\d{1,2})([-/.])(\d{1,2})\2(\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def parse_rupees(
    text: str | int,
    *,
    allow_zero: bool = False,
    max_paise: int = MAX_PAISE,
) -> int:
    """Parse a rupee string into exact integer paise.

    Accepts examples like: '₹500', 'Rs.500', 'Rs 1,250.50', '500', '1,250.50'.
    Rejects empty strings, negative values, zero (unless allow_zero=True),
    more than two decimal places, scientific notation, underscores, and values
    above max_paise.
    """
    if isinstance(text, bool):
        raise ValueError("Please enter a valid amount.")
    if isinstance(text, int):
        if text < 0:
            raise ValueError("Amount cannot be negative.")
        if text == 0 and not allow_zero:
            raise ValueError("Amount must be greater than zero.")
        paise = text * 100
        if paise > max_paise:
            raise ValueError(f"Amount exceeds maximum limit ({format_inr(max_paise)}).")
        return paise
    if isinstance(text, float):
        raise ValueError("Floating-point values are not permitted; pass text or integer rupees.")

    if text is None:
        raise ValueError("Amount cannot be empty.")

    raw = str(text).strip()
    if not raw:
        raise ValueError("Amount cannot be empty.")

    # Reject scientific notation and underscores early.
    if "e" in raw.lower():
        raise ValueError("Scientific notation is not allowed.")
    if "_" in raw:
        raise ValueError("Underscores are not allowed in amounts.")

    cleaned = _PREFIX_RE.sub("", raw).strip()
    if not cleaned:
        raise ValueError("Amount cannot be empty.")

    if cleaned.startswith("-") or cleaned.startswith("("):
        raise ValueError("Amount cannot be negative.")
    if cleaned.startswith("+"):
        cleaned = cleaned[1:].strip()

    if not _PLAIN_NUM_RE.match(cleaned):
        raise ValueError(f"Invalid amount format: '{raw}'.")

    # Validate comma usage: commas cannot be adjacent or trailing/leading.
    if ",," in cleaned or cleaned.startswith(",") or cleaned.split(".")[0].endswith(","):
        raise ValueError(f"Invalid comma placement in amount: '{raw}'.")

    numeric_str = cleaned.replace(",", "")
    if "." in numeric_str:
        _, frac_part = numeric_str.split(".", 1)
        if len(frac_part) > 2:
            raise ValueError("Amount cannot have more than 2 decimal places.")

    try:
        dec = Decimal(numeric_str)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid amount: '{raw}'.") from exc

    paise_dec = dec * 100
    if paise_dec != int(paise_dec):
        raise ValueError("Amount cannot have more than 2 decimal places.")

    paise = int(paise_dec)
    if paise < 0:
        raise ValueError("Amount cannot be negative.")
    if paise == 0 and not allow_zero:
        raise ValueError("Amount must be greater than zero.")
    if paise > max_paise:
        raise ValueError(f"Amount exceeds maximum limit ({format_inr(max_paise)}).")
    return paise


def _indian_group(integer_part: str) -> str:
    """Format a non-negative integer string using Indian digit grouping."""
    if len(integer_part) <= 3:
        return integer_part
    last3 = integer_part[-3:]
    rest = integer_part[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def format_inr(
    amount_paise: int,
    *,
    symbol: str = "₹",
    show_sign: bool = False,
    always_decimals: bool = False,
) -> str:
    """Format integer paise in Indian numbering format.

    Examples:
        50000 -> ₹500
        125000 -> ₹1,250
        123456700 -> ₹12,34,567
        123456750 -> ₹12,34,567.50
    """
    if amount_paise is None:
        amount_paise = 0
    if not isinstance(amount_paise, int):
        amount_paise = int(amount_paise)

    sign = ""
    if amount_paise < 0:
        sign = "-"
    elif show_sign and amount_paise > 0:
        sign = "+"

    abs_paise = abs(amount_paise)
    rupees, paise = divmod(abs_paise, 100)
    rupee_str = _indian_group(str(rupees))

    if paise != 0 or always_decimals:
        return f"{sign}{symbol}{rupee_str}.{paise:02d}"
    return f"{sign}{symbol}{rupee_str}"


def format_rs(
    amount_paise: int,
    *,
    show_sign: bool = False,
    always_decimals: bool = False,
) -> str:
    """Format integer paise using ASCII 'Rs. ' prefix for PDF compatibility."""
    return format_inr(
        amount_paise,
        symbol="Rs. ",
        show_sign=show_sign,
        always_decimals=always_decimals,
    )


def paise_to_excel_number(amount_paise: int) -> int | Decimal:
    """Convert integer paise to an exact int or Decimal for openpyxl cells."""
    if amount_paise is None:
        return 0
    amount_paise = int(amount_paise)
    if amount_paise % 100 == 0:
        return amount_paise // 100
    return Decimal(amount_paise) / Decimal(100)


def paise_to_plain_input(amount_paise: int) -> str:
    """Convert integer paise to a plain editable string without currency symbols."""
    if amount_paise is None:
        return ""
    rupees, paise = divmod(abs(int(amount_paise)), 100)
    sign = "-" if int(amount_paise) < 0 else ""
    if paise == 0:
        return f"{sign}{rupees}"
    return f"{sign}{rupees}.{paise:02d}"


# ---------------------------------------------------------------------------
# Date helpers (store ISO YYYY-MM-DD, display DD-MM-YYYY)
# ---------------------------------------------------------------------------

def today_iso() -> str:
    """Return today's local date in ISO format YYYY-MM-DD."""
    return dt.date.today().isoformat()


def now_timestamp() -> str:
    """Return current local timestamp as ISO string YYYY-MM-DD HH:MM:SS."""
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def format_timestamp_display(ts: str | None) -> str:
    """Convert 'YYYY-MM-DD HH:MM:SS' to 'DD-MM-YYYY HH:MM AM/PM'."""
    if not ts:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            parsed = dt.datetime.strptime(ts[:19], fmt)
            return parsed.strftime("%d-%m-%Y %I:%M %p")
        except ValueError:
            continue
    return str(ts)


def parse_date(text: str) -> str:
    """Parse user-entered date in DD-MM-YYYY, DD/MM/YYYY, or DD.MM.YYYY to ISO.

    Raises ValueError if the input is not a valid real calendar date.
    """
    if text is None:
        raise ValueError("Date cannot be empty.")
    raw = str(text).strip()
    if not raw:
        raise ValueError("Date cannot be empty.")

    m = _INDIAN_DATE_RE.match(raw)
    if m:
        day, _, month, year = m.groups()
        try:
            d = dt.date(int(year), int(month), int(day))
            return d.isoformat()
        except ValueError as exc:
            raise ValueError(f"Invalid calendar date: '{raw}'.") from exc

    raise ValueError(
        f"Invalid date format: '{raw}'. Please use DD-MM-YYYY, DD/MM/YYYY, or DD.MM.YYYY."
    )


def parse_any_date(text: str) -> str:
    """Parse either ISO YYYY-MM-DD or Indian DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY."""
    if text is None:
        raise ValueError("Date cannot be empty.")
    raw = str(text).strip()
    if not raw:
        raise ValueError("Date cannot be empty.")
    m_iso = _ISO_DATE_RE.match(raw)
    if m_iso:
        year, month, day = m_iso.groups()
        try:
            return dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError as exc:
            raise ValueError(f"Invalid calendar date: '{raw}'.") from exc
    return parse_date(raw)


def format_date(iso_date: str | None) -> str:
    """Format an ISO YYYY-MM-DD date as DD-MM-YYYY."""
    if not iso_date:
        return ""
    raw = str(iso_date).strip()[:10]
    try:
        d = dt.date.fromisoformat(raw)
        return d.strftime("%d-%m-%Y")
    except ValueError:
        return str(iso_date)


def format_short_date(iso_date: str | None) -> str:
    """Format an ISO YYYY-MM-DD date as DD-MM."""
    if not iso_date:
        return ""
    raw = str(iso_date).strip()[:10]
    try:
        d = dt.date.fromisoformat(raw)
        return d.strftime("%d-%m")
    except ValueError:
        return str(iso_date)


def iso_to_date(iso_date: str) -> dt.date:
    """Convert ISO YYYY-MM-DD string to a datetime.date object."""
    return dt.date.fromisoformat(str(iso_date).strip()[:10])


def add_days(iso_date: str, days: int) -> str:
    """Add integer days to an ISO date string and return ISO string."""
    return (iso_to_date(iso_date) + dt.timedelta(days=days)).isoformat()


def default_due_date(start_iso: str, frequency: str) -> str:
    """Calculate default loan due date: Daily = +100 days, Weekly = +70 days."""
    start = parse_any_date(start_iso)
    freq = (frequency or "").strip().capitalize()
    if freq == "Daily":
        return add_days(start, DAILY_DEFAULT_DAYS)
    if freq == "Weekly":
        return add_days(start, WEEKLY_DEFAULT_DAYS)
    raise ValueError(f"Unsupported collection frequency: '{frequency}'. Use Daily or Weekly.")


def validate_collection_date(
    collection_iso: str,
    *,
    loan_start_iso: str | None = None,
    today: str | None = None,
) -> str:
    """Validate collection date is real, not in future, and not before loan start."""
    c_iso = parse_any_date(collection_iso)
    ref_today = parse_any_date(today) if today else today_iso()
    if c_iso > ref_today:
        raise ValueError(
            f"Collection date ({format_date(c_iso)}) cannot be in the future "
            f"(today is {format_date(ref_today)})."
        )
    if loan_start_iso:
        s_iso = parse_any_date(loan_start_iso)
        if c_iso < s_iso:
            raise ValueError(
                f"Collection date ({format_date(c_iso)}) cannot be before loan start date "
                f"({format_date(s_iso)})."
            )
    return c_iso


def compute_due_status(
    due_iso: str,
    balance_paise: int,
    ref_iso: str | None = None,
) -> tuple[str, int | None]:
    """Derive due status label and days remaining from due date and balance.

    Returns (status_label, days_remaining).
    Statuses: 'Completed', 'Overdue', 'Due Today', 'Due Soon', 'Normal'.
    Completed loans are never marked as overdue.
    """
    if balance_paise <= 0:
        return "Completed", None

    due = iso_to_date(due_iso)
    ref = iso_to_date(ref_iso) if ref_iso else dt.date.today()
    days_remaining = (due - ref).days

    if days_remaining < 0:
        return "Overdue", days_remaining
    if days_remaining == 0:
        return "Due Today", 0
    if days_remaining <= DUE_SOON_DAYS:
        return "Due Soon", days_remaining
    return "Normal", days_remaining


def date_range_for_preset(preset: str, ref_iso: str | None = None) -> tuple[str | None, str | None]:
    """Return (start_iso, end_iso) for standard filter presets."""
    ref = iso_to_date(ref_iso) if ref_iso else dt.date.today()
    key = (preset or "").strip().lower()
    if key == "today":
        s = ref.isoformat()
        return s, s
    if key == "yesterday":
        y = (ref - dt.timedelta(days=1)).isoformat()
        return y, y
    if key in ("this week", "week", "weekly"):
        monday = ref - dt.timedelta(days=ref.weekday())
        return monday.isoformat(), ref.isoformat()
    if key in ("this month", "month", "monthly"):
        first = ref.replace(day=1)
        return first.isoformat(), ref.isoformat()
    if key == "last month":
        first_this = ref.replace(day=1)
        last_prev = first_this - dt.timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        return first_prev.isoformat(), last_prev.isoformat()
    if key == "all":
        return None, None
    raise ValueError(f"Unknown date range preset: '{preset}'.")
