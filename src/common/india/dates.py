"""Date normalisation to YYYY-MM-DD, ported unchanged from the base project's date_normalizer.py."""

from __future__ import annotations

from datetime import datetime


def normalize_date(date_value: object) -> str:
    if not date_value:
        return ""

    if isinstance(date_value, datetime):
        return date_value.strftime("%Y-%m-%d")

    s = str(date_value).strip()

    # Fast path: already YYYY-MM-DD
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s

    try:
        if "-" in s:
            parts = s.split("-")

            # 9-Jan-26 or 9-January-26
            if parts[1].isalpha():
                fmt = "%d-%b-%y" if len(parts[1]) <= 3 else "%d-%B-%y"
                return datetime.strptime(s, fmt).strftime("%Y-%m-%d")

            # 09-01-2026 or 09-01-26
            fmt = "%d-%m-%Y" if len(parts[2]) == 4 else "%d-%m-%y"
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")

        if "/" in s:
            parts = s.split("/")
            fmt = "%d/%m/%Y" if len(parts[2]) == 4 else "%d/%m/%y"
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")

    except (ValueError, IndexError):
        return ""

    return ""
