"""
QR scan for invoices, ported from the base project (core/file_processor.py,
core/decoder.py, qr_gst_decoder.py).

FileProcessor.process_bytes(file_bytes, mime_type) -> [{"page": n, "data": decoded}, ...]
PDFs are rendered page by page at 300 DPI and each page is freed before the
next; images are decoded directly. Runs synchronously: the extractor calls it
with asyncio.to_thread, in parallel with the model calls.

Decode order per page (UltimateQRDecoder):
  1. direct:        raw grayscale, CLAHE, sharpen
  2. binarization:  Otsu, blurred Otsu, adaptive threshold
  3. extreme:       histogram equalisation, 2x upscale, morphological close
Each image is tried with pyzbar first, then OpenCV's detectAndDecodeMulti.
A 20px white quiet zone is added before decoding. A GST e-invoice QR is a
signed JWT, decoded by GSTDecoder.
"""

from __future__ import annotations

import gc
import json
import logging
from typing import Any

import cv2
import jwt
import numpy as np
import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)

logger = logging.getLogger(__name__)


class GSTDecoder:
    @staticmethod
    def is_gst_jwt(text: object) -> bool:
        return isinstance(text, str) and text.count(".") == 2 and text.startswith("eyJ")

    @staticmethod
    def decode_jwt(token: str) -> dict[str, Any] | None:
        # The IRP signature is not verified here: the QR values are used to
        # correct OCR reads, not as proof of authenticity.
        try:
            decoded = jwt.decode(token, options={"verify_signature": False})
            inner = decoded.get("data")
            if inner:
                invoice_data = json.loads(inner) if isinstance(inner, str) else inner
                return {
                    "type": "GST E-Invoice",
                    "SellerGstin": invoice_data.get("SellerGstin"),
                    "BuyerGstin": invoice_data.get("BuyerGstin"),
                    "InvoiceNo": invoice_data.get("DocNo"),
                    "InvoiceDate": invoice_data.get("DocDt"),
                    "TotalValue": invoice_data.get("TotInvVal"),
                    "IRN": invoice_data.get("Irn"),
                }
        except Exception:
            pass
        return None

    @staticmethod
    def parse_qr_data(data: str) -> Any:
        """Decoded GST payload when the QR is a GST JWT, otherwise the raw text."""
        if not data:
            return data
        if GSTDecoder.is_gst_jwt(data):
            decoded = GSTDecoder.decode_jwt(data)
            if decoded:
                return decoded
        return data


# From the base qr_settings.Config, tuned on real invoices.
MAX_PROCESSING_DIM = 3000  # larger pages are scaled down to this
SAFE_UPSCALE_LIMIT = 2000  # only upscale when smaller than this


def _to_gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img


class UltimateQRDecoder:
    def __init__(self) -> None:
        self.opencv_detector = cv2.QRCodeDetector()
        self.pyzbar_available = self._check_pyzbar()

    @staticmethod
    def _check_pyzbar() -> bool:
        try:
            from pyzbar import pyzbar  # noqa: F401
        except Exception:
            return False
        return True

    # -- entry --------------------------------------------------------------

    def decode_full_page(self, img: np.ndarray | None) -> Any:
        if img is None:
            return None

        h, w = img.shape[:2]
        if max(h, w) > MAX_PROCESSING_DIM:
            scale = MAX_PROCESSING_DIM / max(h, w)
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        gray = _to_gray(img).copy()
        gray = cv2.copyMakeBorder(gray, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)

        for attempt in (self._attempt_direct, self._attempt_binarization, self._attempt_extreme):
            result = attempt(gray)
            if result:
                return result
        return None

    # -- attempts -----------------------------------------------------------

    def _first_decoded(self, gray: np.ndarray, *transforms: Any) -> Any:
        for transform in transforms:
            try:
                candidate = transform(gray)
                if candidate is None:
                    continue
                result = self._decode_with_both(candidate)
                if result:
                    return result
            except Exception:
                continue
        return None

    def _attempt_direct(self, gray: np.ndarray) -> Any:
        return self._first_decoded(
            gray,
            lambda g: g,  # raw grayscale (best for pyzbar)
            lambda g: cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g),
            self._sharpen,
        )

    def _attempt_binarization(self, gray: np.ndarray) -> Any:
        return self._first_decoded(
            gray,
            lambda g: cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
            lambda g: cv2.threshold(cv2.GaussianBlur(g, (5, 5), 0), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
            lambda g: cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2),
        )

    def _attempt_extreme(self, gray: np.ndarray) -> Any:
        def upscale(g: np.ndarray) -> np.ndarray | None:
            h, w = g.shape[:2]
            if max(h, w) >= SAFE_UPSCALE_LIMIT:
                return None
            return cv2.resize(g, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)

        def morph_close(g: np.ndarray) -> np.ndarray:
            binary = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
            return cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))

        return self._first_decoded(gray, cv2.equalizeHist, upscale, morph_close)

    # -- decoders -----------------------------------------------------------

    def _decode_with_both(self, img: np.ndarray) -> Any:
        if self.pyzbar_available:
            result = self._decode_pyzbar(img)
            if result:
                return result
        return self._decode_opencv(img)

    def _decode_opencv(self, img: np.ndarray) -> Any:
        try:
            img_bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if len(img.shape) == 2 else img
            retval, decoded_info, _points, _ = self.opencv_detector.detectAndDecodeMulti(img_bgr)
            if retval:
                for data in decoded_info:
                    if data:
                        return GSTDecoder.parse_qr_data(data)
        except Exception:
            pass
        return None

    @staticmethod
    def _decode_pyzbar(img: np.ndarray) -> Any:
        try:
            from pyzbar import pyzbar

            for obj in pyzbar.decode(_to_gray(img)):
                if obj.type == "QRCODE" and obj.data:
                    return GSTDecoder.parse_qr_data(obj.data.decode("utf-8"))
        except Exception:
            pass
        return None

    @staticmethod
    def _sharpen(img: np.ndarray) -> np.ndarray:
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        return cv2.filter2D(img, -1, kernel)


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
