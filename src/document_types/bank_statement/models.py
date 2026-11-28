"""Bank statement result: account, period, balances and every transaction as printed."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AccountInfo(BaseModel):
    account_holder_name: str | None = Field(default=None, description="Name the account is held in")
    account_number: str | None = Field(default=None, description="As printed, masking included")
    account_type: str | None = Field(default=None, description="Savings, Current, OD, CC ...")
    bank_name: str | None = None
    branch: str | None = None
    ifsc: str | None = Field(default=None, description="11-character IFSC")
    micr: str | None = None
    customer_id: str | None = None
    currency: str | None = Field(default=None, description="ISO code, e.g. INR")


class Transaction(BaseModel):
    date: str | None = Field(default=None, description="Transaction (posting) date, YYYY-MM-DD")
    value_date: str | None = Field(default=None, description="Value date, YYYY-MM-DD")
    description: str | None = Field(default=None, description="Narration exactly as printed")
    reference: str | None = Field(default=None, description="Cheque no., UTR, RRN or reference no.")
    transaction_type: str | None = Field(default=None, description="NEFT, RTGS, IMPS, UPI, ATM, CHQ, POS ... if clear")
    debit: float | None = Field(default=None, description="Withdrawal amount, positive; null for a credit row")
    credit: float | None = Field(default=None, description="Deposit amount, positive; null for a debit row")
    balance: float | None = Field(default=None, description="Running balance after the row; negative if overdrawn")


class BankStatementExtraction(BaseModel):
    account: AccountInfo | None = None
    statement_period_from: str | None = Field(default=None, description="YYYY-MM-DD")
    statement_period_to: str | None = Field(default=None, description="YYYY-MM-DD")
    opening_balance: float | None = None
    closing_balance: float | None = None
    total_debits: float | None = Field(default=None, description="As printed in the summary, if any")
    total_credits: float | None = Field(default=None, description="As printed in the summary, if any")
    transactions: list[Transaction] = Field(default_factory=list, description="Every row, in printed order")
