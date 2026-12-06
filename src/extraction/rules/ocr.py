"""
Reading pages with the light-ocr sidecar (services/lightocr, github.com/arcships/light-ocr).

    file ──► pages: PDF rendered with PyMuPDF at LIGHTOCR__PDF_DPI; photos and scans
             turned upright by their EXIF orientation and shrunk to MAX_IMAGE_SIDE
         ──► POST {LIGHTOCR__URL}/api/v1/ocr   multipart "image"
             200 {"lines": [{"text", "confidence", "box": [{"x","y"} x4]}]}
         ──► a page read sideways (most text boxes taller than wide) is turned 90° both
             ways and read again; one read with low confidence is tried upside down;
             the best reading is kept
         ──► rows: lines grouped by vertical overlap, left to right

Pages from every job in this process share one semaphore sized to the
sidecar's QUEUE_CAPACITY. A busy sidecar (429), one restarting its model (5xx)
or one briefly unreachable (container restarting) is retried with backoff for
up to BUSY_RETRY_SECONDS.
"""

from __future__ import annotations

import asyncio
import logging
import statistics
from dataclasses import dataclass, field
from typing import Any

import httpx2

from src.common.config import LightOcrSettings
from src.common.context import RequestContext
from src.extraction.models.outcome import EngineError

logger = logging.getLogger(__name__)
BUSY_RETRY_SECONDS = 45.0
# Longest side of a photo or scan sent to OCR: about an A4 page at 200 DPI. A 12 MP phone
# photo is shrunk to this; it reads as well and takes a third of the time.
MAX_IMAGE_SIDE = 2400
# A page is read sideways when more than this share of its text boxes stand upright.
SIDEWAYS_SHARE = 0.5
# A page read upright with mean confidence under this is also tried upside down.
UPSIDE_DOWN_CHECK = 0.85
_RETRY_STATUSES = {429, 500, 502, 503, 504}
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


def _upright_image(data: bytes) -> bytes | None:
    """A photo or scan decoded with its EXIF orientation applied, shrunk, as PNG; None if OpenCV can't read it."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)  # applies EXIF orientation
    if image is None:
        return None
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest > MAX_IMAGE_SIDE:
        scale = MAX_IMAGE_SIDE / longest
        image = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".png", image)
    return encoded.tobytes() if ok else None


def rotate_image(data: bytes, degrees: int) -> bytes:
    """The image turned clockwise by 90, 180 or 270 degrees, as PNG."""
    import cv2
    import numpy as np

    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[degrees]
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    ok, encoded = cv2.imencode(".png", cv2.rotate(image, code))
    if not ok:
        raise ValueError("could not encode the rotated page")
    return encoded.tobytes()


def to_page_images(data: bytes, mime_type: str, *, dpi: int, max_pages: int) -> list[tuple[bytes, str]]:
    if mime_type.startswith("image/") and mime_type != "image/tiff":
        upright = _upright_image(data)
        if upright is not None:
            return [(upright, "image/png")]

    import pymupdf

    filetype = "pdf" if mime_type == "application/pdf" else None
    with pymupdf.open(stream=data, filetype=filetype) as document:
        if document.page_count > max_pages:
            raise EngineError(
                "lightocr_too_many_pages",
                "The document is too long for local OCR.",
                detail=f"pages={document.page_count} max={max_pages}",
            )
        pages = []
        for page in document:
            zoom = dpi / 72 if document.is_pdf else 1
            if not document.is_pdf:
                zoom = min(1.0, MAX_IMAGE_SIDE / max(page.rect.width, page.rect.height, 1))
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
            pages.append((pixmap.tobytes("png"), "image/png"))
        return pages


def _orientation(lines: list[OcrLine]) -> tuple[float, float]:
    """(share of text boxes standing upright, mean confidence) over lines of 3+ characters."""
    words = [line for line in lines if len(line.text) >= 3]
    if not words:
        return 0.0, 0.0
    upright = sum(1 for line in words if (line.y1 - line.y0) > 1.5 * (line.x1 - line.x0))
    return upright / len(words), statistics.fmean(line.confidence for line in words)


def _reading_score(lines: list[OcrLine]) -> float:
    """How well a page read: confident text in level boxes."""
    sideways, confidence = _orientation(lines)
    words = sum(len(line.text) for line in lines if len(line.text) >= 3)
    return confidence * words * (1.0 - sideways)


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
                loop = asyncio.get_running_loop()
                deadline = loop.time() + BUSY_RETRY_SECONDS
                delay = 0.25
                while True:
                    try:
                        async with slots:
                            response = await client.post(
                                self._url, files={"image": (f"page.{extension}", image, mime)}, headers=headers
                            )
                    except (httpx2.ConnectError, httpx2.RemoteProtocolError):
                        # The sidecar restarting (container restart, deploy): wait for it.
                        if loop.time() + delay > deadline:
                            raise
                    else:
                        if response.status_code not in _RETRY_STATUSES or loop.time() + delay > deadline:
                            return response
                        if response.status_code != 429:
                            logger.warning(
                                "light-ocr answered %s; retrying | body=%s", response.status_code, response.text[:200]
                            )
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4.0)

            async def lines_of(number: int, image: bytes, mime: str) -> list[OcrLine]:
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
                return [line for item in raw if (line := OcrLine.from_json(item, number)) is not None]

            async def one(number: int, image: bytes, mime: str) -> Page:
                lines = await lines_of(number, image, mime)
                sideways, confidence = _orientation(lines)
                turns = [90, 270] if sideways > SIDEWAYS_SHARE else [180] if confidence < UPSIDE_DOWN_CHECK else []
                best = (_reading_score(lines), 0, lines, image)
                for degrees in turns:
                    turned = await asyncio.to_thread(rotate_image, image, degrees)
                    turned_lines = await lines_of(number, turned, "image/png")
                    score = _reading_score(turned_lines)
                    if score > best[0]:
                        best = (score, degrees, turned_lines, turned)
                _, degrees, lines, image = best
                if degrees:
                    logger.info("Page %s read turned %s degrees", number, degrees)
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
