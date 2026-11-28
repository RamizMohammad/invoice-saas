"""Bank statements (PDF, scans, Excel or CSV exports). Routes at /api/bankdoc."""

from __future__ import annotations

from src.document_types.bank_statement.checks import check_balances
from src.document_types.bank_statement.models import BankStatementExtraction, Transaction
from src.engine.extraction.generic.extractor import build_schema_extractor_factory
from src.engine.extraction.registry import (
    PDF_AND_IMAGES,
    SPREADSHEETS,
    DocumentTypeSpec,
    ResultSchema,
    register_document_type,
)

INSTRUCTIONS = """
The document is a bank account statement from an Indian bank.
- Read the account block (holder, number, IFSC, branch) from the header.
- statement_period_from / statement_period_to: the period the statement covers.
- opening_balance / closing_balance: as printed. If only a "balance brought forward" row exists,
  that is the opening balance.
- transactions: every row across all pages, in printed order. Skip page headers, page totals and "carried forward" rows.
  Put withdrawals in debit and deposits in credit, both as positive numbers; leave the other one null.
  A balance marked "Dr" or shown in brackets is negative.
- total_debits / total_credits: only if the statement prints them.
"""

register_document_type(
    DocumentTypeSpec(
        name="bank_statement",
        slug="bankdoc",
        label="Bank statement",
        description="Account details, period, opening and closing balances, and every transaction, "
        "with running-balance checks.",
        extractor=build_schema_extractor_factory(
            doc_type="bank_statement",
            result_model=BankStatementExtraction,
            line_items_key="transactions",
            instructions=INSTRUCTIONS,
            hook=check_balances,
        ),
        result_schema=ResultSchema(BankStatementExtraction, Transaction, line_items_key="transactions"),
        mime_types=PDF_AND_IMAGES + SPREADSHEETS,
    )
)
