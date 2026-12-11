"""
The master invoice format: what every engine's reading becomes, and what every output
format is mapped from (src/extraction/mappings/).

    engine reading ──► build.from_engine() ──► MasterInvoice ──► finalize: QR, GSTIN repair,
    (rules / Gemini)                                              signature, products, checks
                                                                      │
                                                  mappings/bear_docs_api.py ──► API JSON, CSV, Excel
                                                  mappings/<next>.py        ──► (Tally, ...)

It has the API result's sections under the same names and paths (invoice.invoice_number,
supplier.gstin, line_items.0.quantity, ...), so field confidence and user corrections
address the master and the API JSON alike. On top of those it carries:

  * derived values: each party's state code and state (from its GSTIN), the tax type
    (intra- or inter-state) and the sum of the line amounts
  * checks: every cross-check run on the document and whether it held (checks.py)
  * schema_version, bumped on any incompatible change to this shape

Values are normalised when the master is built: text stripped (the prompts' "Not Found"
becomes null), GSTIN and PAN upper-case without spaces, HSN digits only, dates
YYYY-MM-DD or null, amounts as numbers. Missing is always null, never "" or 0.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.extraction.models.invoice import (
    DocumentFlags,
    EwayBillInfo,
    GstInfo,
    InvoiceData,
    LineItem,
    MatchedLineItem,
    Party,
    SignatureInfo,
)

SCHEMA_VERSION = "1"

TaxType = Literal["intra_state", "inter_state"]


class MasterParty(Party):
    # Derived from the GSTIN (its first two digits); null without a valid one.
    state_code: str | None = None
    state: str | None = None


class MasterGst(GstInfo):
    # intra_state: CGST + SGST; inter_state: IGST. From the rates and labels printed, or else
    # from the supplier's and buyer's states.
    tax_type: TaxType | None = None


class Check(BaseModel):
    """One cross-check on the document. `fields` are the paths it casts doubt on when it fails."""

    code: str
    passed: bool
    message: str
    fields: list[str] = Field(default_factory=list)


class Totals(BaseModel):
    # The sum of the line items' amounts, when every line has one.
    items_amount: float | None = None


class MasterInvoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    gstin: str | None = Field(default=None, description="Supplier GSTIN, QR-verified if present")
    is_e_invoice: bool = False
    irn: str | None = None
    po_number: str | None = None
    invoice: InvoiceData = Field(default_factory=InvoiceData)
    supplier: MasterParty | None = None
    buyer: MasterParty | None = None
    consignee: MasterParty | None = None
    document_flags: DocumentFlags | None = None
    signature: SignatureInfo = Field(default_factory=SignatureInfo)
    gst: MasterGst | None = None
    eway: EwayBillInfo | None = None
    extracted_item_count: int = 0
    line_items: list[LineItem | MatchedLineItem] = Field(default_factory=list)
    totals: Totals = Field(default_factory=Totals)
    product_match: dict | None = None
    checks: list[Check] = Field(default_factory=list)

    def failed_checks(self) -> list[Check]:
        return [check for check in self.checks if not check.passed]


# GST state codes (first two digits of a GSTIN).
STATES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
    "99": "Centre Jurisdiction",
}
