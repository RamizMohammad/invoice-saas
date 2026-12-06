"""
The light-ocr engine: local OCR, then rules. No AI call when it works.

    file ──► light-ocr sidecar (src/extraction/rules/ocr.py)
         ──► rules (src/extraction/rules/invoice.py) ──► invoice / fs / items blocks

It hands the document to the next engine (Gemini) by raising EngineError when:

  lightocr_no_text      the sidecar found no text
  lightocr_unreadable   mean OCR confidence below LIGHTOCR__MIN_OCR_CONFIDENCE
  lightocr_incomplete   rules missed a required field: invoice number, total,
                        supplier GSTIN or line items (or rows that add up to
                        more than the total)
  lightocr_*            the sidecar is down, busy, or the file has too many pages
"""

from __future__ import annotations

import logging
import statistics
from datetime import datetime
from zoneinfo import ZoneInfo

from src.common.config import LightOcrSettings
from src.extraction.models.outcome import EngineCall, EngineError, EngineOutput, EngineRequest, IncompleteRead
from src.extraction.rules.invoice import extract_blocks
from src.extraction.rules.ocr import OcrClient

logger = logging.getLogger(__name__)
_REFERENCE_TZ = ZoneInfo("Asia/Kolkata")


class LightOcrRulesEngine:
    name = "lightocr"

    def __init__(self, settings: LightOcrSettings, *, ocr: OcrClient | None = None) -> None:
        self._settings = settings
        self._ocr = ocr or OcrClient(settings)

    async def extract(self, request: EngineRequest) -> EngineOutput:
        pages = await self._ocr.read(request.file_bytes, request.mime_type)
        lines = [line for page in pages for line in page.lines]
        if not lines:
            raise EngineError("lightocr_no_text", "No text was found on the document.")
        mean_ocr = statistics.fmean(line.confidence for line in lines)
        if mean_ocr < self._settings.min_ocr_confidence:
            raise EngineError(
                "lightocr_unreadable", "The scan is too unclear for local OCR.", detail=f"mean_ocr={mean_ocr:.3f}"
            )

        result = extract_blocks(
            pages,
            reference=datetime.now(_REFERENCE_TZ).date(),
            excluded_pans=[str(pan) for pan in request.options.get("excluded_pans") or []],
        )
        logger.info(
            "light-ocr rules | pages=%d | lines=%d | mean_ocr=%.3f | items=%d | missing=%s",
            len(pages),
            len(lines),
            mean_ocr,
            len(result.blocks["items"]["item_info"]),
            result.missing or "none",
        )
        output = EngineOutput(
            engine=self.name,
            model_version="light-ocr+rules",
            blocks=result.blocks,
            calls=[EngineCall("lightocr_ocr")] * len(pages),
            confidence=result.confidence,
        )
        if result.missing:
            raise IncompleteRead(
                "lightocr_incomplete",
                "Local OCR could not find every required field.",
                partial=output,
                missing=result.missing,
            )
        return output
