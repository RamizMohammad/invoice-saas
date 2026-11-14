"""Engine blocks for the schema-driven types, shaped like a model answer (strings, Indian formats)."""

from __future__ import annotations

from typing import Any

STATEMENT_BLOCK: dict[str, Any] = {
    "account": {
        "account_holder_name": "ACME TRADERS",
        "account_number": "XXXX1234",
        "bank_name": "Example Bank",
        "ifsc": "EXMP0001234",
        "currency": "INR",
    },
    "statement_period_from": "01/10/2026",
    "statement_period_to": "31-Oct-26",
    "opening_balance": "10,000.00",
    "closing_balance": "13,000.00 Cr",
    "total_credits": 5000,
    "total_debits": "2,000",
    "transactions": [
        {
            "date": "03/10/2026",
            "description": "NEFT-ABC LTD",
            "reference": "UTR001",
            "credit": "5,000",
            "balance": 15000,
        },
        {"date": "05/10/2026", "description": "UPI-RENT", "reference": "UTR002", "debit": 2000, "balance": "13,000.00"},
    ],
}

ADVICE_BLOCK: dict[str, Any] = {
    "payer": {"name": "Big Buyer Ltd", "gstin": "29aabcu9603r1zj"},
    "payee": {"name": "Acme Traders", "gstin": "27AAPFU0939F1ZX"},  # check character misread
    "payment_date": "12-11-2026",
    "payment_reference": "UTR998877",
    "payment_mode": "NEFT",
    "total_amount_paid": "9,800",
    "lines": [
        {"invoice_number": "INV-1", "invoice_amount": 10000, "tds_amount": 200, "amount_paid": 9800},
    ],
}
