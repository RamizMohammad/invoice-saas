"""
QR scan over a whole document, ported from the base project's core/file_processor.py.

process_bytes(file_bytes, mime_type) -> [{"page": n, "data": decoded}, ...]
PDFs are rendered page by page at 300 DPI (base PDF_DPI) and each page is
freed before the next; images are decoded directly. Only the bytes path is
ported: the base's file-path and JSON-export helpers were for local scripts.

Runs synchronously; the pipeline calls it with asyncio.to_thread, in parallel
with the model calls, exactly as the base did.
"""

from __future__ import annotations

import gc
import logging
from typing import Any

import cv2
import numpy as np
import pymupdf

from src.document_types.invoice.qr.decoder import UltimateQRDecoder

pymupdf.TOOLS.mupdf_display_errors(False)

logger = logging.getLogger(__name__)


class FileProcessor:
    def __init__(self, *, pdf_dpi: int = 300, max_pages: int | None = None) -> None:
        self.decoder = UltimateQRDecoder()
        self._pdf_dpi = pdf_dpi
        self._max_pages = max_pages

    @staticmethod
    def _log_scan_summary(page_count: int, results: list[dict[str, Any]]) -> None:
        if results:
            pages = ", ".join(str(r["page"]) for r in results)
            logger.info("QR scan | pages=%d | codes=%d (page %s)", page_count, len(results), pages)
        else:
            logger.debug("QR scan | pages=%d | no codes found", page_count)

    def process_bytes(self, file_bytes: bytes, mime_type: str) -> list[dict[str, Any]]:
        if mime_type == "application/pdf":
            return self._process_pdf_bytes(file_bytes)
        return self._process_image_bytes(file_bytes)

    def _process_pdf_bytes(self, file_bytes: bytes) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        try:
            page_count = len(doc)
            limit = page_count if self._max_pages is None else min(page_count, self._max_pages)
            for page_num in range(limit):
                pix = doc[page_num].get_pixmap(dpi=self._pdf_dpi)
                # .copy() detaches from pix.samples so pix can be freed immediately
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
                pix = None
                if img.shape[2] == 4:
                    img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                elif img.shape[2] == 1:
                    img = img[:, :, 0]
                result = self.decoder.decode_full_page(img)
                del img
                if result:
                    results.append({"page": page_num + 1, "data": result})
        finally:
            doc.close()
            gc.collect()  # once after the full PDF, not per page

        self._log_scan_summary(page_count, results)
        return results

    def _process_image_bytes(self, file_bytes: bytes) -> list[dict[str, Any]]:
        img = cv2.imdecode(np.frombuffer(file_bytes, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            # GIF and some TIFFs are not readable by OpenCV; render them with PyMuPDF.
            img = self._render_with_pymupdf(file_bytes)
        if img is None:
            logger.warning("QR scan | could not decode image bytes")
            return []
        result = self.decoder.decode_full_page(img)
        results = [{"page": 1, "data": result}] if result else []
        self._log_scan_summary(1, results)
        return results

    @staticmethod
    def _render_with_pymupdf(file_bytes: bytes) -> np.ndarray | None:
        try:
            with pymupdf.open(stream=file_bytes) as doc:
                pix = doc[0].get_pixmap(colorspace=pymupdf.csRGB, alpha=False)
                return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
        except Exception:
            return None
