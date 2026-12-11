"""
GSTIN helpers, ported from the base project's gstin_utils.py.

`fix_gstin_checksum` is unchanged: it forces position 14 to 'Z' and recomputes
the 15th character (Luhn mod-36), and leaves anything that is not exactly 15
characters alone. The base's compare-against-provided-GSTIN logic is matching,
which belongs to the validation product, so it is not here.
"""

from __future__ import annotations

import re

GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_CHAR_TO_VAL = {char: i for i, char in enumerate(_CHARS)}


def calculate_gstin_checksum(gstin_14: str) -> str:
    """Checksum character (15th) for the first 14 characters of a GSTIN."""
    gstin_14 = gstin_14.upper().strip()
    if len(gstin_14) != 14:
        raise ValueError(f"GSTIN must be exactly 14 characters, got {len(gstin_14)}")

    total_sum = 0
    for i, char in enumerate(gstin_14):
        if char not in _CHAR_TO_VAL:
            raise ValueError(f"Invalid character '{char}' at position {i}")
        product = _CHAR_TO_VAL[char] * (1 if i % 2 == 0 else 2)
        total_sum += (product // 36) + (product % 36)

    return _CHARS[(36 - total_sum % 36) % 36]


def fix_gstin_checksum(gstin: str) -> tuple[str, bool]:
    """Returns (corrected_gstin, was_corrected). Not 15 characters: returned untouched."""
    if not gstin or len(gstin) != 15:
        return gstin, False

    original = gstin
    gstin = gstin.upper().strip()
    gstin = gstin[:13] + "Z" + gstin[14:]
    try:
        corrected = gstin[:14] + calculate_gstin_checksum(gstin[:14])
    except (KeyError, IndexError, ValueError):
        return gstin, False
    # Compared with the input, not the Z-forced copy: the base compared with the
    # copy, so a fix of position 14 alone reported False and was then discarded.
    return corrected, corrected != original


def is_valid_gstin(gstin: str | None) -> bool:
    """Format and checksum both hold."""
    if not gstin or not GSTIN_PATTERN.match(gstin):
        return False
    return calculate_gstin_checksum(gstin[:14]) == gstin[14]


def pan_of(gstin: str | None) -> str | None:
    """Characters 3-12 of a GSTIN are the holder's PAN."""
    return gstin[2:12] if gstin and len(gstin) == 15 else None
