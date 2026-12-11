"""
Gemini response schemas for the three invoice calls.

invoice_response_schema and fs_invoice_response_schema are the base project's
bulk schemas, unchanged (bulk_process/model/bulk_gemini_model.py). Their key
names, typos included (fs_supplimentry_info, scgst_mentioend, ...), are what
the prompts reference, so they stay; the public output renames them
(see models.py).

item_response_schema drops the PO columns (product_id, db_*,
identified_through): extraction reads lines as printed.
"""

from __future__ import annotations

invoice_response_schema: dict = {
    "type": "OBJECT",
    "properties": {
        "extracted_gstin": {"type": "STRING", "description": "15 character GSTIN or empty string"},
        "is_e_invoice": {"type": "BOOLEAN"},
        "invoice_number": {"type": "STRING"},
        "po_number": {
            "type": "STRING",
            "description": "PO number referenced in the invoice. Extract the value "
            "regardless of the label used: 'PO No.', 'PO Number', 'Purchase "
            "Order No.', 'Customer PO No.', 'Our Ref. PO', 'PO#', "
            "\"Buyer's Order No.\", 'Order No.'. Empty string if not "
            "present.",
        },
        "invoice_total": {"type": "NUMBER"},
        "invoice_date": {"type": "STRING", "description": "Invoice date in YYYY-MM-DD format or empty string"},
        "additional_charges": {
            "type": "OBJECT",
            "properties": {
                "freight_charge": {"type": "NUMBER"},
                "loading_charge": {"type": "NUMBER"},
                "other_charge": {
                    "type": "OBJECT",
                    "properties": {"name": {"type": "STRING"}, "amount": {"type": "NUMBER"}},
                },
            },
        },
        "transport_details": {
            "type": "OBJECT",
            "properties": {
                "transporter_name": {"type": "STRING"},
                "vehicle_number": {"type": "STRING"},
                "awb_number": {"type": "STRING"},
            },
        },
        "ewaybill_details": {
            "type": "OBJECT",
            "properties": {
                "ewaybill_number": {"type": "STRING", "description": "12-digit E-way bill number or empty string"},
                "ewaybill_date": {"type": "STRING", "description": "E-way bill date in YYYY-MM-DD or empty string"},
            },
        },
    },
}

fs_invoice_response_schema: dict = {
    "type": "OBJECT",
    "properties": {
        "fs_supplier_info": {
            "type": "OBJECT",
            "properties": {
                "supplier_name": {"type": "STRING", "description": "Supplier (issuer) legal name from letterhead"},
                "supplier_gstin": {"type": "STRING", "description": "15-character GSTIN of supplier or empty string"},
                "supplier_pan": {"type": "STRING", "description": "10-character PAN of supplier or empty string"},
                "supplier_address": {"type": "STRING", "description": "Full supplier address (comma-joined)"},
            },
        },
        "fs_buyer_info": {
            "type": "OBJECT",
            "properties": {
                "buyer_name": {"type": "STRING", "description": "Buyer (Bill-to) name"},
                "buyer_gstin": {"type": "STRING", "description": "15-character GSTIN of buyer"},
                "buyer_pan": {"type": "STRING", "description": "10-character PAN of buyer"},
                "buyer_address": {"type": "STRING", "description": "Full Bill-to address"},
            },
        },
        "fs_consignee_info": {
            "type": "OBJECT",
            "properties": {
                "consignee_name": {
                    "type": "STRING",
                    "description": "Consignee (Ship-to) name; fallback to buyer if absent",
                },
                "consignee_gstin": {"type": "STRING", "description": "15-character GSTIN of consignee"},
                "consignee_pan": {"type": "STRING", "description": "10-character PAN of consignee"},
                "consignee_address": {"type": "STRING", "description": "Full Ship-to address"},
            },
        },
        "fs_supplimentry_info": {
            "type": "OBJECT",
            "properties": {
                "isOrignalInvocie": {"type": "BOOLEAN", "description": "True if 'ORIGINAL FOR RECIPIENT' marked"},
                "isNotDuplicate": {
                    "type": "BOOLEAN",
                    "description": "False only if the "
                    "copy is marked "
                    "DUPLICATE/TRIPLICATE/QUADRUPLICATE/EXTRA "
                    "COPY (or an "
                    "equivalent copy "
                    "label); True if "
                    "marked ORIGINAL "
                    "FOR RECIPIENT or "
                    "no copy marking "
                    "is printed",
                },
                "isTaxInvocie": {"type": "BOOLEAN", "description": "True if 'Tax Invoice' text present"},
                "isOverwriting": {"type": "BOOLEAN", "description": "True if document states overwriting not allowed"},
                "isQRPresent": {
                    "type": "BOOLEAN",
                    "description": "True if QR/IRN on main invoice (not just e-way bill)",
                },
            },
        },
        "fs_signature_info": {
            "type": "OBJECT",
            "properties": {
                "signatureSupplierName": {
                    "type": "STRING",
                    "description": "Company name "
                    "printed in "
                    "the signatory "
                    "block ('for "
                    "<Company "
                    "Name>' above "
                    "'Authorised "
                    "Signatory'), "
                    "without the "
                    "leading "
                    "'for'. Empty "
                    "string if the "
                    "signatory "
                    "block carries "
                    "no company "
                    "name",
                },
                "isSigned": {
                    "type": "BOOLEAN",
                    "description": "True if a handwritten ink "
                    "signature is visible in "
                    "the signatory area, with "
                    "or without a stamp",
                },
                "isStamped": {"type": "BOOLEAN", "description": "True if stamp or signature visible"},
                "isStampedSigned": {"type": "BOOLEAN", "description": "True only if signature lies inside the stamp"},
            },
        },
        "fs_gst_info": {
            "type": "OBJECT",
            "properties": {
                "scgst_mentioend": {"type": "BOOLEAN", "description": "True if CGST/SGST present"},
                "igst_mentioend": {"type": "BOOLEAN", "description": "True if IGST present"},
                "gst_details": {
                    "type": "OBJECT",
                    "properties": {
                        "cgst": {
                            "type": "OBJECT",
                            "properties": {
                                "rate": {"type": "NUMBER", "description": "CGST rate percentage (0.0 if absent)"}
                            },
                        },
                        "sgst": {
                            "type": "OBJECT",
                            "properties": {
                                "rate": {"type": "NUMBER", "description": "SGST rate percentage (0.0 if absent)"}
                            },
                        },
                        "igst": {
                            "type": "OBJECT",
                            "properties": {
                                "rate": {"type": "NUMBER", "description": "IGST rate percentage (0.0 if absent)"}
                            },
                        },
                    },
                },
            },
        },
        "fs_eway_info": {
            "type": "OBJECT",
            "properties": {
                "eway_bill_number": {"type": "STRING", "description": "12-digit E-way bill number"},
                "eway_bill_date": {"type": "STRING", "description": "E-way bill date in YYYY-MM-DD"},
                "document_number": {"type": "STRING", "description": "Linked invoice/document number on e-way bill"},
                "supplier_gstin": {"type": "STRING", "description": "Supplier GSTIN from e-way bill 'From' section"},
                "recipient_gstin": {"type": "STRING", "description": "Recipient GSTIN from e-way bill 'To' section"},
                "dispatch_pincode": {"type": "STRING", "description": "6-digit dispatch pincode"},
                "delivery_pincode": {"type": "STRING", "description": "6-digit delivery pincode"},
                "total_invoice_amount": {"type": "NUMBER", "description": "Total invoice amount from e-way bill"},
            },
        },
    },
}

item_response_schema: dict = {
    "type": "object",
    "properties": {
        "ocr_item_count": {"type": "integer"},
        "item_info": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "serial_no": {
                        "type": "string",
                        "description": "SI No. printed at the start of the row, null if none",
                    },
                    "description": {
                        "type": "string",
                        "description": "Product name/description with all differentiating attributes joined by ' | '",
                    },
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                    "unit_price": {"type": "number"},
                    "amount": {
                        "type": "number",
                        "description": "The line's own amount/value column, null if not printed",
                    },
                    "discount_percentage": {"type": "number"},
                    "hsn_code": {"type": "string"},
                    "item_code": {
                        "type": "string",
                        "description": "Buyer item id or MSN printed in the row, null if none",
                    },
                    "vendor_article_code": {"type": "string"},
                    "cgst_rate": {
                        "type": "number",
                        "description": "CGST rate percentage "
                        "from the item row's own "
                        "tax columns, null if "
                        "not printed in the row",
                    },
                    "sgst_rate": {
                        "type": "number",
                        "description": "SGST rate percentage "
                        "from the item row's own "
                        "tax columns, null if "
                        "not printed in the row",
                    },
                    "igst_rate": {
                        "type": "number",
                        "description": "IGST rate percentage "
                        "from the item row's own "
                        "tax columns, null if "
                        "not printed in the "
                        "row",
                    },
                },
                "required": ["description", "quantity"],
            },
        },
    },
    "required": ["ocr_item_count", "item_info"],
}
