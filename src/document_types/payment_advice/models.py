"""Payment advice (remittance advice) result: who paid whom, the payment, and the invoices it settles."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AdviceParty(BaseModel):
    name: str | None = None
    gstin: str | None = Field(default=None, description="15-character GSTIN")
    pan: str | None = None
    address: str | None = None


class AdviceLine(BaseModel):
    document_type: str | None = Field(default=None, description="invoice, credit_note, debit_note or other")
    invoice_number: str | None = Field(default=None, description="The settled document's number as printed")
    invoice_date: str | None = Field(default=None, description="YYYY-MM-DD")
    invoice_amount: float | None = Field(default=None, description="Gross amount of the settled document")
    tds_amount: float | None = Field(default=None, description="TDS deducted against it")
    other_deductions: float | None = Field(default=None, description="Any other deduction against it")
    amount_paid: float | None = Field(
        default=None, description="Net amount paid against it; negative for a credit note"
    )
    remarks: str | None = None


class PaymentAdviceExtraction(BaseModel):
    payer: AdviceParty | None = Field(default=None, description="The company making the payment")
    payee: AdviceParty | None = Field(default=None, description="The vendor being paid")
    advice_number: str | None = None
    advice_date: str | None = Field(default=None, description="YYYY-MM-DD")
    payment_date: str | None = Field(default=None, description="YYYY-MM-DD")
    payment_reference: str | None = Field(default=None, description="UTR, cheque number or transaction reference")
    payment_mode: str | None = Field(default=None, description="NEFT, RTGS, IMPS, cheque ...")
    bank_name: str | None = Field(default=None, description="Bank the payment was made from")
    currency: str | None = Field(default=None, description="ISO code, e.g. INR")
    total_invoice_amount: float | None = None
    total_tds: float | None = None
    total_deductions: float | None = None
    total_amount_paid: float | None = Field(default=None, description="The amount actually transferred")
    lines: list[AdviceLine] = Field(default_factory=list, description="Every settled document, in printed order")
