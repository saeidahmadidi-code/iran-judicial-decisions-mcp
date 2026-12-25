"""Explicit Persian/Jalali and Gregorian date normalization for legal records."""
from datetime import date

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

def normalize_legal_date(value: str, calendar: str = "jalali") -> dict:
    """Return ISO Gregorian date while preserving the source representation."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("date value is required")
    original = value.strip()
    normalized = original.translate(_DIGITS).replace("/", "-").replace(".", "-")
    parts = normalized.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError("date must use YYYY-MM-DD, YYYY/MM/DD or Persian digits")
    year, month, day = map(int, parts)
    if calendar == "gregorian":
        result = date(year, month, day)
    elif calendar == "jalali":
        try:
            import jdatetime
        except ImportError as exc:
            raise RuntimeError("jdatetime dependency is required for Jalali conversion") from exc
        result = jdatetime.date(year, month, day).togregorian()
    else:
        raise ValueError("calendar must be jalali or gregorian")
    return {"source_date_original": original, "source_calendar": calendar,
            "normalized_gregorian": result.isoformat()}

def normalize_optional_legal_date(value: str | None, calendar: str = "jalali"):
    if value in (None, ""):
        return None
    return normalize_legal_date(value, calendar)
