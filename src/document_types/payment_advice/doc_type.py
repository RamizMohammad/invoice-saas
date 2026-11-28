"""Payment advice / remittance advice. Routes at /api/payment-advices."""

from __future__ import annotations

from typing import Any

from src.document_types.payment_advice.models import AdviceLine, PaymentAdviceExtraction
from src.engine.extraction.generic.extractor import PostProcess, build_schema_extractor_factory
from src.engine.extraction.models.outcome import Warning
from src.engine.extraction.registry import (
    PDF_AND_IMAGES,
    SPREADSHEETS,
    DocumentTypeSpec,
    ResultSchema,
    register_document_type,
)

INSTRUCTIONS = """
The document is a payment advice (remittance advice) sent by a payer to a vendor.
- payer is the company paying; payee is the vendor receiving the money.
- payment_reference is the UTR / cheque / transaction number of the transfer.
- lines: one row per invoice, credit note or debit note settled, in printed order.
  Credit notes reduce the payment: give their amount_paid as a negative number.
- total_amount_paid is the amount actually transferred, after TDS and deductions.
"""

TOLERANCE = 1.0


def _n(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def check_totals(data: dict[str, Any]) -> PostProcess:
    """Line arithmetic (gross - TDS - deductions = paid) and lines summing to the total paid."""
    post = PostProcess()
    lines = data.get("lines") or []
    broken = 0
    for index, line in enumerate(lines):
        gross, paid = line.get("invoice_amount"), line.get("amount_paid")
        if not (isinstance(gross, int | float) and isinstance(paid, int | float) and gross > 0):
            continue
        if abs(gross - _n(line.get("tds_amount")) - _n(line.get("other_deductions")) - paid) > TOLERANCE:
            broken += 1
            post.caps[f"lines.{index}.amount_paid"] = 0.5
    if broken:
        post.warnings.append(
            Warning("line_amount_mismatch", f"{broken} line(s): amount less deductions is not the amount paid.")
        )
    total = data.get("total_amount_paid")
    paid = [line.get("amount_paid") for line in lines if isinstance(line.get("amount_paid"), int | float)]
    if isinstance(total, int | float) and paid and abs(sum(paid) - total) > TOLERANCE:
        post.caps["total_amount_paid"] = 0.5
        post.warnings.append(Warning("total_paid_mismatch", "The lines do not add up to the total amount paid."))
    return post


register_document_type(
    DocumentTypeSpec(
        name="payment_advice",
        slug="payment-advices",
        label="Payment advice",
        description="Payer, payee, payment reference and the invoices settled, with TDS and deductions.",
        extractor=build_schema_extractor_factory(
            doc_type="payment_advice",
            result_model=PaymentAdviceExtraction,
            line_items_key="lines",
            instructions=INSTRUCTIONS,
            hook=check_totals,
        ),
        result_schema=ResultSchema(PaymentAdviceExtraction, AdviceLine, line_items_key="lines"),
        mime_types=PDF_AND_IMAGES + SPREADSHEETS,
    )
)
