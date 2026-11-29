"""
light-ocr engine: local OCR first, then a text-only Gemini call to structure it.

    file ──► pages (PDF rendered with PyMuPDF; images passed as PNG/JPEG)
         ──► light-ocr sidecar  POST {LIGHTOCR__URL}/api/v1/ocr   (multipart "image")
             response {"lines": [{"id", "text", "confidence", "box": [{"x","y"} x4]}]}
         ──► layout text: lines grouped into rows and placed in columns, so tables
             keep their shape ("## Page 1" heading per page)
         ──► the type's Gemini engine, given that text as text/plain instead of the
             file: the same prompts, schemas and JSON repair, a fraction of the tokens
         ──► grounding: every value Gemini returned is looked up in the OCR lines.
             Found, it scores the OCR confidence of that line; not found, it scores
             UNGROUNDED_CONFIDENCE (the model may have guessed it).

Hand-offs to the next engine (Gemini reading the file itself):
  * the sidecar fails or times out (a busy sidecar, 429, is waited for first), or the document
    has more than max_pages pages
  * the scan is unreadable: no text, or mean OCR confidence below min_ocr_confidence
  * the fields are poorly grounded: mean below LIGHTOCR__MIN_CONFIDENCE (router)

Spreadsheets reach engines as text already, so they skip OCR and go straight
to the text call.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
import statistics
from dataclasses import dataclass
from typing import Any

import httpx2

from src.common.config.settings import LightOcrSettings
from src.common.context.request_context import RequestContext
from src.extraction.engines.base import EngineCall, EngineError, EngineOutput, EngineRequest, ExtractionEngine

logger = logging.getLogger(__name__)

TEXT_MIME = "text/plain"
# The sidecar answers 429 when more pages arrive than its QUEUE_CAPACITY. Pages wait for a slot
# on a semaphore shared by every job in this process, and a 429 (another worker got there first)
# is retried with backoff for up to BUSY_RETRY_SECONDS before the document moves on.
BUSY_RETRY_SECONDS = 45.0
_slots: dict[tuple[str, int], asyncio.Semaphore] = {}


def _page_slots(url: str, size: int) -> asyncio.Semaphore:
    key = (url, max(1, size))
    if key not in _slots:
        _slots[key] = asyncio.Semaphore(key[1])
    return _slots[key]


UNGROUNDED_CONFIDENCE = 0.55
_PASS_THROUGH = {"image/png", "image/jpeg"}
_MAX_COLUMNS = 240
_HEADER = (
    "OCR transcript of the document. Text was read by an OCR engine and laid out with its original\n"
    "rows and columns (tables keep their columns). Read it as you would read the document itself.\n"
)


# --------------------------------------------------------------------------
# OCR lines and layout
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class OcrLine:
    text: str
    confidence: float
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def height(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def y_center(self) -> float:
        return (self.y0 + self.y1) / 2

    @classmethod
    def from_json(cls, line: dict[str, Any]) -> OcrLine | None:
        text = str(line.get("text") or "").strip()
        box = line.get("box") or []
        if not text or len(box) != 4:
            return None
        xs = [float(p["x"]) for p in box]
        ys = [float(p["y"]) for p in box]
        return cls(text, float(line.get("confidence") or 0.0), min(xs), min(ys), max(xs), max(ys))


def layout_text(lines: list[OcrLine]) -> str:
    """Rows by vertical overlap, columns by x position in character cells."""
    if not lines:
        return ""
    char_width = statistics.median(max(1.0, (ln.x1 - ln.x0) / max(1, len(ln.text))) for ln in lines)
    row_gap = statistics.median(ln.height for ln in lines) * 0.5

    rows: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda ln: (ln.y_center, ln.x0)):
        if rows and abs(line.y_center - statistics.fmean(ln.y_center for ln in rows[-1])) <= row_gap:
            rows[-1].append(line)
        else:
            rows.append([line])

    left = min(ln.x0 for ln in lines)
    out: list[str] = []
    for row in rows:
        text = ""
        for line in sorted(row, key=lambda ln: ln.x0):
            column = min(_MAX_COLUMNS, int((line.x0 - left) / char_width))
            text += " " * max(2 if text else 0, column - len(text)) + line.text
        out.append(text.rstrip())
    return "\n".join(out)


# --------------------------------------------------------------------------
# Grounding: how well each returned value is backed by the OCR text
# --------------------------------------------------------------------------

_SKIP_KEY = re.compile(r"(date|_from|_to)$|^is|^has|mentioend|count$", re.IGNORECASE)


def _norm(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.lower())


def _number_forms(value: float) -> list[str]:
    forms = {f"{value:.2f}", f"{value:.1f}", str(value)}
    if float(value).is_integer():
        forms.add(str(int(value)))
    return [_norm(f) for f in forms]


_PARTY = re.compile(r"^fs\.fs_(supplier|buyer|consignee)_info\.\1_(name|gstin|pan|address)$")
_ITEM = re.compile(r"^items\.item_info\.(\d+)\.(\w+)$")


def invoice_output_path(raw: str) -> str:
    """Raw invoice block path -> the output field path (see document_types/invoice/extraction/models.py)."""
    if raw == "invoice.extracted_gstin":
        return "gstin"
    if raw == "invoice.po_number":
        return "po_number"
    if match := _ITEM.match(raw):
        return f"line_items.{match[1]}.{match[2]}"
    if match := _PARTY.match(raw):
        return f"{match[1]}.{match[2]}"
    return raw


def grounding(blocks: dict[str, Any], lines: list[OcrLine], doc_type: str) -> dict[str, float]:
    """Field path -> confidence for every string or number leaf that can be checked."""
    normalised = [(_norm(ln.text), ln.confidence) for ln in lines]
    whole = "".join(text for text, _ in normalised)
    scores: dict[str, float] = {}
    out = invoice_output_path if doc_type == "invoice" else (lambda path: path)

    def find(candidates: list[str]) -> float | None:
        best: float | None = None
        for candidate in candidates:
            if len(candidate) < 2:
                continue
            for text, confidence in normalised:
                if candidate in text:
                    best = max(best or 0.0, confidence)
            if best is None and candidate in whole:  # value split across two OCR lines
                best = statistics.fmean(c for _, c in normalised)
        return best

    def walk(node: Any, path: str, key: str) -> None:
        if isinstance(node, dict):
            for child_key, child in node.items():
                walk(child, f"{path}.{child_key}" if path else child_key, child_key)
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f"{path}.{index}", key)
        elif isinstance(node, bool) or node is None or _SKIP_KEY.search(key):
            return
        elif isinstance(node, int | float):
            if node == 0:
                return
            found = find(_number_forms(float(node)))
            scores[out(path)] = round(found if found is not None else UNGROUNDED_CONFIDENCE, 4)
        elif isinstance(node, str) and len(_norm(node)) >= 2:
            found = find([_norm(node)])
            scores[out(path)] = round(found if found is not None else UNGROUNDED_CONFIDENCE, 4)

    for name, block in blocks.items():
        if block:
            # Schema-driven types address fields without the block name ("transactions.0.amount");
            # invoice paths are translated by invoice_output_path.
            walk(block, "" if name == doc_type and doc_type != "invoice" else name, name)
    return scores


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------


def to_page_images(data: bytes, mime_type: str, *, dpi: int, max_pages: int) -> list[tuple[bytes, str]]:
    if mime_type in _PASS_THROUGH:
        return [(data, mime_type)]

    import pymupdf

    filetype = "pdf" if mime_type == "application/pdf" else None
    with pymupdf.open(stream=data, filetype=filetype) as document:
        if document.page_count > max_pages:
            raise EngineError(
                "lightocr_too_many_pages",
                "The document is too long for local OCR.",
                detail=f"pages={document.page_count} max={max_pages}",
            )
        zoom = dpi / 72 if document.is_pdf else 1
        pages = []
        for page in document:
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
            pages.append((pixmap.tobytes("png"), "image/png"))
        return pages


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------


class LightOcrEngine:
    name = "lightocr"

    def __init__(
        self,
        settings: LightOcrSettings,
        text_engine: ExtractionEngine,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if not settings.url:
            raise ValueError("LightOcrEngine needs LIGHTOCR__URL")
        self._settings = settings
        self._text_engine = text_engine
        self._transport = transport

    async def extract(self, request: EngineRequest) -> EngineOutput:
        if request.mime_type == TEXT_MIME:  # spreadsheets: already text
            output = await self._text_engine.extract(request)
            return self._wrap(output, ocr_calls=0, confidence=output.confidence)

        pages = await asyncio.to_thread(
            to_page_images,
            request.file_bytes,
            request.mime_type,
            dpi=self._settings.pdf_dpi,
            max_pages=self._settings.max_pages,
        )
        page_lines = await self._ocr_pages(pages)
        lines = [line for page in page_lines for line in page]
        if not lines:
            raise EngineError("lightocr_no_text", "No text was found on the document.")
        mean_ocr = statistics.fmean(line.confidence for line in lines)
        if mean_ocr < self._settings.min_ocr_confidence:
            raise EngineError(
                "lightocr_unreadable",
                "The scan is too unclear for local OCR.",
                detail=f"mean_ocr_confidence={mean_ocr:.3f}",
            )

        transcript = _HEADER + "\n\n".join(
            f"## Page {index}\n{layout_text(page)}" for index, page in enumerate(page_lines, start=1)
        )
        text_request = dataclasses.replace(request, file_bytes=transcript.encode("utf-8"), mime_type=TEXT_MIME)
        output = await self._text_engine.extract(text_request)
        scores = grounding(output.blocks, lines, request.doc_type)
        logger.info(
            "light-ocr extraction done | pages=%d | lines=%d | mean_ocr=%.3f | grounded=%d/%d",
            len(pages),
            len(lines),
            mean_ocr,
            sum(1 for s in scores.values() if s != UNGROUNDED_CONFIDENCE),
            len(scores),
        )
        return self._wrap(output, ocr_calls=len(pages), confidence=scores)

    async def _ocr_pages(self, pages: list[tuple[bytes, str]]) -> list[list[OcrLine]]:
        url = (self._settings.url or "").rstrip("/") + "/api/v1/ocr"
        slots = _page_slots(url, self._settings.concurrency)
        headers = {"X-Request-ID": RequestContext.get_request_id() or ""}

        async with httpx2.AsyncClient(timeout=self._settings.timeout_seconds, transport=self._transport) as client:

            async def post(image: bytes, mime: str) -> httpx2.Response:
                extension = "png" if mime == "image/png" else "jpg"
                deadline = asyncio.get_running_loop().time() + BUSY_RETRY_SECONDS
                delay = 0.25
                while True:
                    async with slots:
                        response = await client.post(
                            url, files={"image": (f"page.{extension}", image, mime)}, headers=headers
                        )
                    if response.status_code != 429 or asyncio.get_running_loop().time() + delay > deadline:
                        return response
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4.0)

            async def one(image: bytes, mime: str) -> list[OcrLine]:
                response = await post(image, mime)
                if response.status_code != 200:
                    raise EngineError(
                        "lightocr_http_error",
                        "The local OCR service returned an error.",
                        detail=f"status={response.status_code} body={response.text[:300]}",
                    )
                try:
                    raw = response.json()["lines"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise EngineError(
                        "lightocr_bad_response", "The local OCR service returned an unreadable response."
                    ) from exc
                return [line for item in raw if (line := OcrLine.from_json(item)) is not None]

            return list(await asyncio.gather(*(one(image, mime) for image, mime in pages)))

    def _wrap(self, output: EngineOutput, *, ocr_calls: int, confidence: dict[str, float]) -> EngineOutput:
        calls = ([EngineCall("lightocr_ocr")] * ocr_calls) + list(output.calls)
        return EngineOutput(
            engine=self.name,
            model_version=f"light-ocr+{output.model_version}",
            blocks=output.blocks,
            errors=output.errors,
            calls=calls,
            confidence=confidence,
            cost_usd=output.cost_usd,
        )
