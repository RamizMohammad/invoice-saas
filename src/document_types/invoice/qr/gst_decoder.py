"""GST e-invoice QR (signed JWT) decoder, ported from the base project's qr_gst_decoder.py."""

from __future__ import annotations

import json
from typing import Any

import jwt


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
