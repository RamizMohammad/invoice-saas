"""
Reading pages with the light-ocr sidecar (services/lightocr, github.com/arcships/light-ocr).

    file ──► pages (PDF rendered with PyMuPDF at LIGHTOCR__PDF_DPI; JPEG/PNG as-is)
         ──► POST {LIGHTOCR__URL}/api/v1/ocr   multipart "image"
             200 {"lines": [{"text", "confidence", "box": [{"x","y"} x4]}]}
         ──► rows: lines grouped by vertical overlap, left to right

Pages from every job in this process share one semaphore sized to the
sidecar's QUEUE_CAPACITY, and a busy sidecar (429) is retried with backoff for
up to BUSY_RETRY_SECONDS.
"""

from __future__ import annotations

import asyncio
import statistics
from dataclasses import dataclass, field
from typing import Any

import httpx2

from src.common.config import LightOcrSettings
from src.common.context import RequestContext
from src.extraction.models.outcome import EngineError

BUSY_RETRY_SECONDS = 45.0
_PASS_THROUGH = {"image/png", "image/jpeg"}
_slots: dict[tuple[str, int], asyncio.Semaphore] = {}


def _page_slots(url: str, size: int) -> asyncio.Semaphore:
    key = (url, max(1, size))
    if key not in _slots:
        _slots[key] = asyncio.Semaphore(key[1])
    return _slots[key]


@dataclass(frozen=True)
class OcrLine:
    text: str
    confidence: float
    x0: float
    y0: float
    x1: float
    y1: float
    page: int = 1

    @property
    def height(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def y_center(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def x_center(self) -> float:
        return (self.x0 + self.x1) / 2

    @classmethod
    def from_json(cls, line: dict[str, Any], page: int = 1) -> OcrLine | None:
        text = str(line.get("text") or "").strip()
        box = line.get("box") or []
        if not text or len(box) != 4:
            return None
        xs = [float(p["x"]) for p in box]
        ys = [float(p["y"]) for p in box]
        return cls(text, float(line.get("confidence") or 0.0), min(xs), min(ys), max(xs), max(ys), page)


@dataclass
class Row:
    """OCR lines on one visual row of a page, left to right."""

    cells: list[OcrLine]
    page: int
    index: int = 0
    text: str = field(init=False)

    def __post_init__(self) -> None:
        self.cells.sort(key=lambda line: line.x0)
        self.text = "  ".join(cell.text for cell in self.cells)

    @property
    def y(self) -> float:
        return statistics.fmean(cell.y_center for cell in self.cells)

    @property
    def confidence(self) -> float:
        return min(cell.confidence for cell in self.cells)


@dataclass
class Page:
    number: int
    lines: list[OcrLine]
    width: float
    height: float
    rows: list[Row] = field(default_factory=list)


def group_rows(lines: list[OcrLine], page: int) -> list[Row]:
    if not lines:
        return []
    gap = statistics.median(line.height for line in lines) * 0.5
    rows: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda ln: (ln.y_center, ln.x0)):
        if rows and abs(line.y_center - statistics.fmean(ln.y_center for ln in rows[-1])) <= gap:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [Row(cells, page, index) for index, cells in enumerate(rows)]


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


def _image_size(image: bytes) -> tuple[float, float]:
    import pymupdf

    pixmap = pymupdf.Pixmap(image)
    return float(pixmap.width), float(pixmap.height)


class OcrClient:
    def __init__(self, settings: LightOcrSettings, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        if not settings.url:
            raise ValueError("OcrClient needs LIGHTOCR__URL")
        self._settings = settings
        self._url = settings.url.rstrip("/") + "/api/v1/ocr"
        self._transport = transport

    async def read(self, file_bytes: bytes, mime_type: str) -> list[Page]:
        images = await asyncio.to_thread(
            to_page_images, file_bytes, mime_type, dpi=self._settings.pdf_dpi, max_pages=self._settings.max_pages
        )
        slots = _page_slots(self._url, self._settings.concurrency)
        headers = {"X-Request-ID": RequestContext.get_request_id() or ""}

        async with httpx2.AsyncClient(timeout=self._settings.timeout_seconds, transport=self._transport) as client:

            async def post(image: bytes, mime: str) -> httpx2.Response:
                extension = "png" if mime == "image/png" else "jpg"
                deadline = asyncio.get_running_loop().time() + BUSY_RETRY_SECONDS
                delay = 0.25
                while True:
                    async with slots:
                        response = await client.post(
                            self._url, files={"image": (f"page.{extension}", image, mime)}, headers=headers
                        )
                    if response.status_code != 429 or asyncio.get_running_loop().time() + delay > deadline:
                        return response
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4.0)

            async def one(number: int, image: bytes, mime: str) -> Page:
                try:
                    response = await post(image, mime)
                except httpx2.TimeoutException as exc:
                    raise EngineError("lightocr_timeout", "Local OCR did not answer in time.") from exc
                except httpx2.HTTPError as exc:
                    raise EngineError("lightocr_unavailable", "Local OCR is unreachable.", detail=str(exc)) from exc
                if response.status_code != 200:
                    raise EngineError(
                        "lightocr_http_error",
                        "Local OCR returned an error.",
                        detail=f"status={response.status_code} body={response.text[:300]}",
                    )
                try:
                    raw = response.json()["lines"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise EngineError("lightocr_bad_response", "Local OCR returned an unreadable response.") from exc
                lines = [line for item in raw if (line := OcrLine.from_json(item, number)) is not None]
                try:
                    width, height = await asyncio.to_thread(_image_size, image)
                except Exception:
                    width = max((ln.x1 for ln in lines), default=1.0)
                    height = max((ln.y1 for ln in lines), default=1.0)
                page = Page(number, lines, width, height)
                page.rows = group_rows(lines, number)
                return page

            return list(
                await asyncio.gather(*(one(index, image, mime) for index, (image, mime) in enumerate(images, start=1)))
            )
