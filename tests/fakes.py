"""Test doubles for extraction engines and the Gemini SDK."""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from typing import Any

from src.engine.extraction.engines.base import EngineCall, EngineOutput, EngineRequest

INVOICE_BLOCK: dict[str, Any] = {
    "extracted_gstin": "27AAPFU0939F1ZV",
    "is_e_invoice": False,
    "invoice_number": "SE/25-26/1741",
    "po_number": "PO-7781",
    "invoice_total": 11800,
    "invoice_date": "05-11-2026",
    "additional_charges": {"freight_charge": 250, "loading_charge": 0, "other_charge": {"name": "", "amount": 0}},
    "transport_details": {"transporter_name": "Safe Movers", "vehicle_number": "HR55AG3046", "awb_number": ""},
}

FS_BLOCK: dict[str, Any] = {
    "fs_supplier_info": {
        "supplier_name": "Chennai Poly Pack Private Limited",
        "supplier_gstin": "27AAPFU0939F1ZV",
        "supplier_pan": "AAPFU0939F",
        "supplier_address": "12 Industrial Estate, Pune",
    },
    "fs_buyer_info": {
        "buyer_name": "Acme Traders",
        "buyer_gstin": "29AABCU9603R1ZM",
        "buyer_pan": "AABCU9603R",
        "buyer_address": "Bengaluru",
    },
    "fs_consignee_info": {"consignee_name": "Acme Traders", "consignee_gstin": "29AABCU9603R1ZM"},
    "fs_supplimentry_info": {
        "isOrignalInvocie": True,
        "isNotDuplicate": True,
        "isTaxInvocie": True,
        "isOverwriting": False,
        "isQRPresent": False,
    },
    "fs_signature_info": {
        "signatureSupplierName": "for Chennai Poly-Pack Pvt. Ltd.",
        "isSigned": True,
        "isStamped": True,
        "isStampedSigned": False,
    },
    "fs_gst_info": {
        "scgst_mentioend": False,
        "igst_mentioend": True,
        "gst_details": {"cgst": {"rate": 0}, "sgst": {"rate": 0}, "igst": {"rate": 18}},
    },
}

ITEMS_BLOCK: dict[str, Any] = {
    "ocr_item_count": 2,
    "item_info": [
        {
            "serial_no": "1",
            "description": "SUPREME KRAFT | NATURAL | 140 GSM",
            "quantity": 10,
            "unit": "kg",
            "unit_price": 500,
            "amount": 5000,
            "hsn_code": "4804",
            "igst_rate": 18,
        },
        {"serial_no": "2", "description": "SUPREME KRAFT | NATURAL | 120 GSM", "quantity": 10, "unit_price": 500},
    ],
}


def blocks(**overrides: Any) -> dict[str, Any]:
    data = {"invoice": copy.deepcopy(INVOICE_BLOCK), "fs": copy.deepcopy(FS_BLOCK), "items": copy.deepcopy(ITEMS_BLOCK)}
    data.update(overrides)
    return data


@dataclass
class FakeEngine:
    name: str = "fake"
    output_blocks: dict[str, Any] | None = None
    errors: dict[str, str] = field(default_factory=dict)
    confidence: dict[str, float] = field(default_factory=dict)
    raises: BaseException | None = None
    delay: float = 0.0
    calls: int = 0
    last_request: EngineRequest | None = None

    async def extract(self, request: EngineRequest) -> EngineOutput:
        self.calls += 1
        self.last_request = request
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.raises is not None:
            raise self.raises
        return EngineOutput(
            engine=self.name,
            model_version=f"{self.name}-v1",
            blocks=copy.deepcopy(self.output_blocks if self.output_blocks is not None else blocks()),
            errors=dict(self.errors),
            calls=[EngineCall(f"{self.name}_call", 1000, 200, 0)],
            confidence=dict(self.confidence),
            cost_usd=0.0008,
        )


def request(file_bytes: bytes = b"%PDF-1.4 fake", mime_type: str = "application/pdf", **options: Any) -> EngineRequest:
    return EngineRequest(
        tenant_id="ten_test",
        document_id="doc_test",
        doc_type="invoice",
        file_bytes=file_bytes,
        mime_type=mime_type,
        page_count=1,
        options=options,
    )
