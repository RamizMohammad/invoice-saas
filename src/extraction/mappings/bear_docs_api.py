"""
MasterInvoice -> the Bear Docs API result: the `result` JSON, the flat `fields` and
`line_items` with confidence, and the warnings. The CSV and Excel exports are built
from these (src/app/documents/results.py).

The API result is the master without its derived and bookkeeping parts (schema_version,
state codes, tax type, totals, checks), validated against InvoiceExtraction so its shape
stays the published contract. Failed checks become warnings, and the fields they doubt
are capped at DOUBT_CONFIDENCE so they are marked for review.

Other output formats are mappings like this one: a module here taking a MasterInvoice.
"""

from __future__ import annotations

from typing import Any

from src.extraction.master.checks import DOUBT_CONFIDENCE
from src.extraction.master.model import MasterInvoice
from src.extraction.models.invoice import InvoiceExtraction
from src.extraction.models.outcome import (
    EngineOutput,
    ExtractionOutcome,
    ExtractionStatus,
    FieldSource,
    Usage,
    Warning,
)
from src.extraction.utils.confidence import flatten

_MASTER_ONLY = {"schema_version", "totals", "checks", "product_match"}
_PARTY_ONLY = {"state_code", "state"}


def to_result(master: MasterInvoice) -> dict[str, Any]:
    data = master.model_dump(mode="json", exclude=_MASTER_ONLY)
    for name in ("supplier", "buyer", "consignee"):
        if data.get(name):
            for key in _PARTY_ONLY:
                data[name].pop(key, None)
    if data.get("gst"):
        data["gst"].pop("tax_type", None)
    result = InvoiceExtraction.model_validate(data).model_dump(mode="json")
    if master.product_match is not None:
        result["product_match"] = master.product_match
    return result


def to_outcome(
    master: MasterInvoice,
    engine_output: EngineOutput,
    *,
    sources: dict[str, FieldSource],
    default_confidence: float,
) -> ExtractionOutcome:
    result = to_result(master)
    doubted = {path for check in master.failed_checks() for path in check.fields}
    fields, item_fields = flatten(
        result,
        sources=sources,
        reported=engine_output.confidence,
        default=default_confidence,
        caps=dict.fromkeys(doubted, DOUBT_CONFIDENCE),
    )
    warnings = [Warning(f"{block}_extraction_failed", message) for block, message in engine_output.errors.items()]
    warnings += [Warning(f"check_{check.code}", check.message) for check in master.failed_checks()]
    sections_failed = bool(engine_output.errors)
    return ExtractionOutcome(
        status=ExtractionStatus.PARTIAL_SUCCESS if sections_failed else ExtractionStatus.SUCCESS,
        message=(
            "Invoice data extracted successfully, but some sections could not be extracted"
            if sections_failed
            else "Data extracted successfully"
        ),
        usage=Usage(pages=0),
        engine=engine_output.engine,
        model_version=engine_output.model_version,
        result=result,
        fields=fields,
        line_items=item_fields,
        warnings=warnings,
        master=master.model_dump(mode="json"),
    )
