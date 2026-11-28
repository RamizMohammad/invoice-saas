"""
A canned engine for load tests: answers after a fixed delay with a fixed,
valid result and no model call, so a load test measures the platform (API,
queue, worker, Mongo, storage) without spending on Gemini.

Enabled with EXTRACTION__ENGINE_ORDER=["loadtest"]; refused in production.
"""

from __future__ import annotations

import asyncio

from src.engine.extraction.engines.base import EngineCall, EngineOutput, EngineRequest

_INVOICE = {
    "invoice": {
        "extracted_gstin": "27AAPFU0939F1ZV",
        "is_e_invoice": False,
        "invoice_number": "LOAD-0001",
        "invoice_total": 1180,
        "invoice_date": "2026-11-01",
    },
    "fs": None,
    "items": {"ocr_item_count": 1, "item_info": [{"serial_no": "1", "description": "Load test item", "amount": 1000}]},
}


class CannedEngine:
    name = "loadtest"

    def __init__(self, delay_seconds: float = 0.5) -> None:
        self._delay = delay_seconds

    async def extract(self, request: EngineRequest) -> EngineOutput:
        await asyncio.sleep(self._delay)
        blocks = _INVOICE if request.doc_type == "invoice" else {request.doc_type: {"loadtest": True}}
        return EngineOutput(
            engine=self.name,
            model_version="canned-1",
            blocks={k: (dict(v) if isinstance(v, dict) else v) for k, v in blocks.items()},
            calls=[EngineCall("canned")],
        )
