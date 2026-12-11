"""
Signature block helpers, ported from the base project's item_response_mapper.py.

  * has_pdf_digital_signature: the PDF carries a signature field (/FT == /Sig)
  * name_matches_supplier: the company printed in the signatory block is the
    supplier (substring or token subset, after dropping "for" / "M/s." and
    expanding legal-form abbreviations), base: _is_subset_name
"""

from __future__ import annotations

import io
import logging
import re

logger = logging.getLogger(__name__)

# Signatory lead-ins: "for ABC LTD", "For and on behalf of ABC LTD", "M/s. ABC LTD".
# Each alternative must be followed by a separator, so a name like "FORBES" is safe.
_SIGN_PREFIX_RE = re.compile(
    r"^(?:\s*(?:for\s+and\s+on\s+behalf\s+of|for|m\s*/\s*s|messrs)[\s.,]+)+",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^A-Za-z0-9 ]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Legal-form abbreviations expanded so "PVT LTD" and "PRIVATE LIMITED" compare equal.
_LEGAL_TOKEN_MAP = {
    "PVT": "PRIVATE",
    "PVTLTD": "PRIVATELIMITED",
    "LTD": "LIMITED",
    "LMTD": "LIMITED",
    "LTDD": "LIMITED",
    "CO": "COMPANY",
    "CORP": "CORPORATION",
    "INDS": "INDUSTRIES",
    "ENTP": "ENTERPRISES",
}


def normalise_company_name(name: str | None) -> str:
    """'for M/s. Chennai Poly-Pack Pvt. Ltd.' -> 'CHENNAI POLY PACK PRIVATE LIMITED'"""
    if not name:
        return ""
    cleaned = _SIGN_PREFIX_RE.sub("", str(name).strip())
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip().upper()
    return " ".join(_LEGAL_TOKEN_MAP.get(token, token) for token in cleaned.split())


def name_matches_supplier(signature_name: str | None, supplier_name: str | None) -> bool:
    signed = normalise_company_name(signature_name)
    supplier = normalise_company_name(supplier_name)
    if not signed or not supplier:
        return False
    if signed in supplier:
        return True
    return set(signed.split()).issubset(set(supplier.split()))


def has_pdf_digital_signature(file_bytes: bytes | None, mime_type: str | None = None) -> bool:
    """
    True if the PDF carries a cryptographic signature field. Non-PDF input,
    unreadable or encrypted PDFs and parse errors return False: this is an
    enrichment flag, never a hard failure.
    """
    if not file_bytes:
        return False
    if mime_type and "pdf" not in mime_type.lower():
        return False

    try:
        from pypdf import PdfReader

        fields = PdfReader(io.BytesIO(file_bytes)).get_fields() or {}
        for value in fields.values():
            try:
                if value.get("/FT") == "/Sig":
                    return True
            except AttributeError:
                continue
        return False
    except Exception as exc:
        logger.warning("[signature] Digital signature check failed: %s", exc)
        return False
