"""
PII redaction for log lines.

Documents carry identifiers that must not end up in log storage, where
retention and access are much looser than in the database. Every record's
message (and exception text) is masked before it is written:

    GSTIN          27AAPFU0939F1ZV   ->  27*********1ZV
    PAN            AAPFU0939F        ->  AA*******F
    Aadhaar        1234 5678 9012    ->  ********9012
    e-mail         rohan@example.com ->  r***@example.com
    phone (India)  +91 98765 43210   ->  ******3210
    account / card 9-18 digit runs   ->  ******<last 4>

Ids the platform issues (doc_..., ten_..., ext_...) and amounts with
decimals are left alone. LOG_REDACT_PII=0 turns it off for local debugging.
"""

from __future__ import annotations

import logging
import os
import re

_GSTIN = re.compile(r"\b(\d{2})[A-Z]{5}\d{4}[A-Z](?=[1-9A-Z]Z[0-9A-Z]\b)", re.IGNORECASE)
_PAN = re.compile(r"\b([A-Z]{2})[A-Z]{3}\d{4}([A-Z])\b")
_EMAIL = re.compile(r"\b([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_AADHAAR = re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?(\d{4})\b")
_PHONE = re.compile(r"(?<![\w.])(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d(\d{4})\b")
# Long digit runs (bank accounts, cards); a run inside an id like doc_6736a0f1... has letters around it.
_DIGITS = re.compile(r"(?<![\w.])\d{5,14}(\d{4})(?![\w.])")


def redact(text: str) -> str:
    text = _GSTIN.sub(lambda m: m.group(1) + "*" * 9, text)
    text = _PAN.sub(lambda m: m.group(1) + "*" * 7 + m.group(2), text)
    text = _EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", text)
    text = _AADHAAR.sub(lambda m: "********" + m.group(1), text)
    text = _PHONE.sub(lambda m: "******" + m.group(1), text)
    return _DIGITS.sub(lambda m: "******" + m.group(1), text)


def enabled() -> bool:
    return os.getenv("LOG_REDACT_PII", "1").lower() not in ("0", "false", "off", "no")


class RedactionFilter(logging.Filter):
    """Masks the formatted message in place; args are folded in first so nothing escapes through them."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        record.msg = redact(message)
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True
