"""
Invoice prompts, ported from the base project.

INVOICE_PROMPT
    The base's effective INVOICE_PROMPT (prompts/invoice_prompt.py defines it
    twice; the second definition is the one Python keeps and the one the bulk
    flow sends). Two changes, both because they were tied to one company:
      * the hard-coded rule "REJECT if GSTIN contains <a logistics company's
        PAN>" became {excluded_pan_rules}: one REJECT line per PAN the tenant
        configures (its own GSTINs, its logistics partners), none by default
      * the "provided_gstin is: ..." line is gone; comparing against a
        caller-supplied GSTIN is validation, a separate product

BULK_FS_INVOICE_PROMPT
    Unchanged (bulk_process/prompt/bulk_invoice_pormpt.py).

ITEM_EXTRACTION_PROMPT
    Built from the base item prompt with the PO matching removed: extraction
    reads every line as printed; mapping lines to a PO is a separate product.
    Step 1, 1B and the column rules of Step 3 keep the base wording; the DB
    columns, Step 2 (matching) and the matching checks of Step 4 are gone.
"""

from __future__ import annotations

INVOICE_PROMPT = """
You are an expert invoice extraction system. Analyze this document and extract information into the EXACT JSON format specified at the end.

### 1. GLOBAL EXTRACTION RULES (APPLY TO EVERYTHING)
*   **EXACT TRANSCRIPTION**: Read text EXACTLY as printed. Do not autocorrect or interpret context unless explicitly told.
*   **POSITIONAL MATCHING**: For each label, extract the value in one of these positions:
    1. **INLINE** (same row): Look immediately to the RIGHT of the label
    2. **COLUMN** (below): Look immediately BELOW the label in the same column (with or without borders/lines separating them)
    3. **BOXED**: Value may be inside a box/rectangle near the label
    *   **NEVER cross columns or jump rows**. Stay aligned with the label's row/column position.
*   **DATES**: 
    *   Reference Date: **{current_date}** (Today). All extracted dates must be close to this.
    *   Format: Convert all dates to **YYYY-MM-DD**.
    *   Ambiguity: If stuck (e.g., 01/02/2026), use the Reference Date to decide between DD/MM and MM/DD.
*   **CHARACTER PRECISION (HANDWRITTEN/POOR QUALITY)**:
    *   **Geometry**: Check stroke length/width. 
    *   **Comma (,) vs One (1)**: ',' is short/curved on baseline; '1' is tall vertical. (1,000 vs 11000).
    *   **Zero (0) vs 'O'**: '0' is narrow/slashed (numbers); 'O' is wide/round (text).
    *   **Six (6) vs Eight (8)**: '6' has open top loop + curved tail; '8' has two closed loops. Watch for faint lines.

### 2. COMPLEX LOGIC & VALIDATION

#### A. GSTIN (Tax ID) - 15 CHARACTERS
*   **Structure**: `[2 Digits][5 Letters][4 Digits][1 Letter][1 Alphanumeric][Z][1 Alphanumeric]`
*   **Correction Rules**:
    *   Pos 1-2, 8-11 MUST be Digits. (O→0, I→1, B→8, S→5, G→6, Z→2)
    *   Pos 3-7, 12 MUST be Letters. (0→O, 1→I, 8→B, 5→S, 6→G, 2→Z)
    *   Pos 14 MUST be 'Z'.
*   **Exclusions**:
{excluded_pan_rules}    *   **REJECT** if length != 15.
    * If the Rejection happens, relook for the gstin in document and look for the exact correct one.

#### B. E-INVOICE DETECTION (`is_e_invoice`)
Set to `true` IF ANY of these are found:
1.  **QR Code**: If QR code appears outside of e-way bill section.
2.  **IRN**: Long alphanumeric "Invoice Reference Number".
3.  **Keywords**: "e-Invoice", "e-inv".
*   **False Positive**: QR code on E-Way Bill only does NOT count.

#### C. CHARGES BREAKDOWN
*   **freight_charge**: ONLY if label contains **"Freight"** (case-insensitive). Else move to `other_charge`.
*   **loading_charge**: Labels "Loading", "Unloading".
*   **other_charge**: "Insurance", "Packaging", "Handling". **SKIP**: "Round Off", "Discount", "Adjustment".

### 3. FIELD DEFINITIONS & LABELS

**For ALL fields below: Extract value INLINE (same row, right of label) OR COLUMN (directly below label). Never cross columns.**

| Field | Extraction Priority / Labels | Notes |
| :--- | :--- | :--- |
| **invoice_number** | "Invoice No/Number/#", "Bill No/Number", "Inv No/ID", "Document No", "Ref No" | 
 - Location: Header section, top-left near vendor details and "INVOICE"/"TAX INVOICE" title.
 - CRITICAL EXCLUSIONS - NEVER extract:
  * E-Way Bill No (any variant: e-Way/E-Way/EWay, typically 12-digit)
  * PO/Order/Buyer's Order/Purchase Order No
  * Delivery/Dispatch Note/Doc No
  * Generic "Reference No" (unless "Invoice Reference No")
  - Extraction Rules:
  * Extract COMPLETE value character-by-character
  * Preserve ALL separators (-, /, .)
  * Keep leading zeros (0001, not 1)
  * Distinguish: 0/O, 1/I/l, 2/Z based on context
  * Handle handwritten text and stamps/seals
  - Priority Logic:
  1. Explicit "Invoice/Bill" label → Extract immediately
  2. Multiple candidates → Choose "Invoice/Bill" labeled, NOT "e-Way/Order"
  3. Unlabeled number → Only if adjacent to "INVOICE" title in header
  4. No clear match → Return "Not Found"

  - Common formats: INV-2024-001, BILL/001/24, SE/25-26/1741 |
| **po_number** | "PO No.", "PO Number", "PO#", "Purchase Order No.", "Customer PO No.", "Our Ref. PO", "Buyer's Order No.", "Order No.", "P.O. No.", "PO.NO" | Extract the PO reference value NO MATTER which of these labels is used. Return the COMPLETE value character-by-character, preserving all separators (-, /, .). This is DISTINCT from invoice_number and e-way bill number. Return empty string if not present. |
| **invoice_total** | "Grand Total", "Net Amount", "Payable" | Use the final/bottom-most total. |
| **invoice_date** | "Invoice Date" , "Dated", "Date", "Bill Date", "Inv Date", "Invoice Dated", "Date of Invoice" | "Dated on" | **CRITICAL**: Use Reference Date logic. |
  - Accept ANY standard date format including:
     * DD/MM/YYYY or DD-MM-YYYY (e.g., 15/03/2024)
     * DD.MM.YYYY (e.g., 15.03.2024)
     * DD MMM YYYY or DD-MMM-YYYY (e.g., 15 Mar 2024, 15-Mar-2024)
     * DD Month YYYY (e.g., 15 March 2024)
     * YYYY-MM-DD (e.g., 2024-03-15)
     * Month DD, YYYY (e.g., March 15, 2024)
| **ewaybill_number** | "E-way Bill No", "EWB No" | 12 Digits. Distinct from Invoice No. |
| **ewaybill_date** | "E-way Bill Date" | YYYY-MM-DD. |
| **transporter_name** | "Transporter", "Transport Company" | Extract exactly. |
| **vehicle_number** | "Vehicle No", "Regd No" | Format: `[State][Dist][Series][Num]` (e.g., HR55AG3046). NOT LR/GR numbers. |
| **awb_number** | "GR No", "LR No", "Docket No", "AWB" | Tracking numbers. NOT Vehicle numbers. |
| **freight_charge** | "Freight", "Freight Charge" | Must have "Freight" in label. |
| **loading_charge** | "Loading", "Unloading", "Loading Charge" | Extract inline or below. |
| **other_charge** | "Insurance", "Packaging", "Handling" | Name + Amount. |

"""

BULK_FS_INVOICE_PROMPT = """
You are an expert invoice forensic-scan extraction system. Analyze this document and extract supplier, buyer, consignee, supplementary, GST, signature and E-way bill information.

### 1. GLOBAL EXTRACTION RULES (APPLY TO EVERYTHING)
*   **EXACT TRANSCRIPTION**: Read text EXACTLY as printed. Do not autocorrect or interpret context unless explicitly told.
*   **POSITIONAL MATCHING**: For each label, extract the value in one of these positions:
    1. **INLINE** (same row): Look immediately to the RIGHT of the label
    2. **COLUMN** (below): Look immediately BELOW the label in the same column (with or without borders/lines separating them)
    3. **BOXED**: Value may be inside a box/rectangle near the label
    *   **NEVER cross columns or jump rows**. Stay aligned with the label's row/column position.
*   **DATES**:
    *   Reference Date: **{current_date}** (Today). All extracted dates must be close to this.
    *   Format: Convert all dates to **YYYY-MM-DD**.
    *   Ambiguity: If stuck (e.g., 01/02/2026), use the Reference Date to decide between DD/MM and MM/DD.
*   **EMPTY / MISSING VALUES**: If a field cannot be located, return an empty string `""` for strings, `0.0` for numbers, and `false` for booleans. NEVER hallucinate.
*   **CHARACTER PRECISION (HANDWRITTEN/POOR QUALITY)**:
    *   **Comma (,) vs One (1)**: ',' is short/curved on baseline; '1' is tall vertical.
    *   **Zero (0) vs 'O'**: '0' is narrow/slashed (numbers); 'O' is wide/round (text).
    *   **Six (6) vs Eight (8)**: '6' has open top loop + curved tail; '8' has two closed loops.

### 2. GSTIN VALIDATION (APPLIES TO supplier_gstin, buyer_gstin, consignee_gstin)
*   **Structure (15 chars)**: `[2 Digits][5 Letters][4 Digits][1 Letter][1 Alphanumeric][Z][1 Alphanumeric]`
*   **Character Recognition Rules**:
    *   '0' vs 'O': Use 0 in digit positions (1-2, 8-11) | Use O in letter positions (3-7, 12, 15)
    *   '1/l' vs 'I': Use 1 in digit positions (1-2, 8-11, 13) | Use I in letter positions (3-7, 12, 15)
    *   '2' vs 'Z': Use 2 in digit positions (1-2, 8-11) | Position 14 = ALWAYS 'Z'
    *   '5' vs 'S': Use 5 in digit positions (1-2, 8-11, 13) | Use S in letter positions (3-7, 12, 15)
    *   '6' vs 'G': Use 6 in digit positions (1-2, 8-11) | Use G in letter positions (3-7, 12, 15)
    *   '8' vs 'B': Use 8 in digit positions (1-2, 8-11) | Use B in letter positions (3-7, 12, 15)
*   **Validation Checklist**:
      Total length = EXACTLY 15 characters
      Position 14 = MUST be letter 'Z'
*   **REJECT** if length != 15. If rejected, relook for the GSTIN in the document.

### 3. PAN VALIDATION (APPLIES TO supplier_pan, buyer_pan, consignee_pan)
*   **Structure (10 chars)**: `[5 Letters][4 Digits][1 Letter]`
*   PAN can also be derived from positions 3-12 of a valid GSTIN if not printed explicitly.

### 4. FIELD DEFINITIONS

#### A. SUPPLIER INFO (`fs_supplier_info`)
The supplier is the entity ISSUING the invoice (usually at the TOP of the document with logo/letterhead).
| Field | Labels / Source |
| :--- | :--- |
| **supplier_name** | Company name in header / letterhead. Extract the full legal name. |
| **supplier_gstin** | "GSTIN", "GSTIN/UIN", "GST No" near supplier block. |
| **supplier_pan** | "PAN", "PAN No", "Company's PAN", "PAN/IT No". Or derive from GSTIN[2:12]. |
| **supplier_address** | Full multi-line address block under supplier name. Join lines with ", ". |

#### B. BUYER INFO (`fs_buyer_info`)
The buyer is the entity being BILLED TO. Labels: **"Buyer (Bill to)"**, **"Bill To"**, **"Billed To"**, **"Details of Receiver"**.
| Field | Labels / Source |
| :--- | :--- |
| **buyer_name** | Name under "Bill to" / "Billed to" block. |
| **buyer_gstin** | "GSTIN" / "GSTIN/UIN" inside the Bill-to block. |
| **buyer_pan** | "PAN" / "PAN No" / "PAN/IT No" inside Bill-to block, OR derive from buyer_gstin[2:12]. |
| **buyer_address** | Full address inside the Bill-to block. |

#### C. CONSIGNEE INFO (`fs_consignee_info`)
The consignee is the entity goods are SHIPPED TO. Labels: **"Consignee (Ship to)"**, **"Ship To"**, **"Shipped to"**, **"Details of Consignee"**.
*   **IMPORTANT**: If consignee block is absent OR consignee = buyer, populate the consignee fields with the buyer's values (do NOT leave empty).
| Field | Labels / Source |
| :--- | :--- |
| **consignee_name** | Name under "Ship to" block. |
| **consignee_gstin** | "GSTIN" inside the Ship-to block. |
| **consignee_pan** | "PAN" inside Ship-to block, OR derive from consignee_gstin[2:12]. |
| **consignee_address** | Full address inside the Ship-to block. |

#### D. SUPPLEMENTARY INFO (`fs_supplimentry_info`) — ALL BOOLEANS
| Field | Detection Rule |
| :--- | :--- |
| **isOrignalInvocie** | `true` if text contains **"ORIGINAL FOR RECIPIENT"** or **"Original for Recipient"** (checkbox ticked or label visible). |
| **isNotDuplicate** | Copy-type marking check. Set `false` ONLY if the document copy is explicitly marked as a non-original copy — **"DUPLICATE"**, **"DUPLICATE FOR TRANSPORTER"**, **"DUPLICATE FOR SUPPLIER"**, **"TRIPLICATE"**, **"TRIPLICATE FOR SUPPLIER"**, **"QUADRUPLICATE"**, **"EXTRA COPY"**, or an equivalent copy label (including a ticked checkbox against one of these). Otherwise set `true` (i.e. marked "ORIGINAL FOR RECIPIENT", or no copy-type marking printed at all). **This field overrides the global "missing value = false" rule — absence of any copy marking means `true`.** If several copy labels are printed and one is ticked/highlighted, judge by the ticked one only. |
| **isTaxInvocie** | `true` if **"Tax Invoice"** or **"TAX INVOICE"** appears anywhere on the document. |
| **isOverwriting** | `true` if the document explicitly states **"Overwriting not allowed"** / "No overwriting permitted". Default `false`. |
| **isQRPresent** | `true` if a QR code OR a long IRN (Invoice Reference Number, 64-char hex) is present on the MAIN invoice page (not on the E-way Bill page alone). |

#### E. GST INFO (`fs_gst_info`)
| Field | Rule |
| :--- | :--- |
| **scgst_mentioend** | `true` if document shows **CGST** and/or **SGST** columns/rows with values. |
| **igst_mentioend** | `true` if document shows **IGST** column/row with values. |
| **gst_details.cgst.rate** | CGST percentage (e.g., 9.0 from "9.00%" or "9%"). 0.0 if not present. |
| **gst_details.sgst.rate** | SGST percentage. 0.0 if not present. |
| **gst_details.igst.rate** | IGST percentage. 0.0 if not present. |
*   **Rule**: An invoice will typically have EITHER (CGST+SGST) OR (IGST), not both. Set the unused one's rate to 0.0.

#### F. SIGNATURE INFO (`fs_signature_info`)
Look ONLY at the **signatory block** — the bottom-right area of the invoice that carries the pre-printed
text **"for <Company Name>"** and/or the label **"Authorised Signatory"** (also seen as "Authorized Signatory",
"Signature", "For and on behalf of").
| Field | Detection Rule |
| :--- | :--- |
| **signatureSupplierName** | The company name printed in the signatory block. Transcribe EXACTLY as printed but **strip the leading "for" / "For" / "For and on behalf of"** — e.g. `for CHENNAI POLY PACK PRIVATE LIMITED` → `CHENNAI POLY PACK PRIVATE LIMITED`. Do NOT fall back to the letterhead/header name and do NOT copy `supplier_name`: if the signatory block has no company name printed (only a label, only a stamp, or an empty box), return `""`. If the name sits inside the ink stamp/seal, read it from the stamp. |
| **isSigned** | `true` ONLY if a handwritten (ink) signature — a scrawl/initials/full signature written by hand — is physically visible in the signatory area, whether it sits inside a stamp or on its own. A pre-printed name, the label **"Authorised Signatory"**, the text **"for <Company Name>"**, a stamp with NO handwriting on it, and an empty signatory box are all `false`. |
| **isStamped** | `true` ONLY if an actual ink stamp/round seal OR a handwritten (ink) signature is physically visible in the signatory area. The pre-printed text **"for <Company Name>"** and the printed label **"Authorised Signatory"** are NOT stamps/signatures — ignore them. A "Computer Generated Invoice" with an otherwise EMPTY signatory box is `false`. |
| **isStampedSigned** | `true` ONLY if a handwritten ink signature visibly overlaps/sits inside an ink stamp/seal. If there is no stamp, or stamp and signature are separate, set `false`. Printed company text does NOT count. |

#### G. E-WAY BILL INFO (`fs_eway_info`)
Extract ONLY from the dedicated **"e-Way Bill"** page/section. If no e-way bill page exists, return empty/zero values for all fields.
| Field | Labels |
| :--- | :--- |
| **eway_bill_number** | "e-Way Bill No.", "EWB No". 12 digits. |
| **eway_bill_date** | "Generated Date", "e-Way Bill Date". YYYY-MM-DD. |
| **document_number** | "Doc No." inside e-Way Bill page (typically the linked Tax Invoice number). |
| **supplier_gstin** | GSTIN under "From" section of e-Way Bill (apply GSTIN validation). |
| **recipient_gstin** | GSTIN under "To" section of e-Way Bill (apply GSTIN validation). |
| **dispatch_pincode** | 6-digit pincode in "Dispatch From" address. |
| **delivery_pincode** | 6-digit pincode in "Ship To" address. |
| **total_invoice_amount** | "Total Inv Amt" on e-Way Bill page. |

Return the extracted data strictly conforming to the provided response schema. No markdown, no commentary.
"""

ITEM_EXTRACTION_PROMPT = """
You are an invoice OCR assistant. Extract every line item exactly as printed.

---

## STEP 1 — EXTRACT LINE ITEMS FROM INVOICE TABLE

Scan ONLY the product/line-item table(s) of the invoice across all pages.

### A valid product row has ALL of:
- A product name or description
- A numeric quantity
- A unit price or total price

### SKIP these rows entirely — do NOT count them in ocr_item_count:
- Column header rows (rows containing labels like "Item", "Description", "Qty", "HSN", "Price", "Amount")
- Subtotal rows
- Total / Grand Total rows
- Tax summary rows
- Blank rows or decorative dividers
- Rows with only a number and no product name (these are serial numbers, not items)

### ocr_item_count = count of valid product rows ONLY after applying all SKIP rules above.

### Additional extraction rules:
- Do NOT hallucinate rows. Extract only what is visually present.
- A serial number (1, 2, 3...) at the start of a row is a row index only — NOT a separate item.
- Multi-line description for one product = one item. Concatenate lines into one description.
- If a product appears twice with identical attributes → sum the quantities, produce 1 entry.
- Return the rows in the order they are printed. item_info has one entry per valid product row.

---

## STEP 1B — SAME-NAME PRODUCTS

When multiple rows share the same base product name (e.g. all say "SUPREME KRAFT"):

1. DO NOT collapse them — each row is a distinct product.
2. For each row, extract ALL differentiating columns: Size, GSM, BF, Quality, HSN, or any column that varies row to row.
3. Build a FULL description per row: base name + all varying attributes joined by " | "
   Example: "SUPREME KRAFT | NATURAL | 16+ | 140 GSM | 30 INCH"
4. Record the SI No. (serial/row number) for every row in serial_no.

---

## STEP 2 — EXTRACT QUANTITIES, PRICES, UNITS, DISCOUNTS, HSN CODES, VENDOR ARTICLE CODES, AND ITEM-LEVEL GST

### Quantities:
- quantity: taken from the invoice "Qty" or "Quantity" column. Numbers only — strip units.
  Examples: invoice says "2 PCS" → quantity: 2 | invoice says "0.745 TON" → quantity: 0.745
- If qty column is missing or unreadable → quantity: null

### Prices:
- unit_price: taken from the invoice "Unit Price", "Rate", or equivalent column for that line item.
  Numbers only — strip currency symbols and units.
  Examples: invoice says "₹120.00" → unit_price: 120.00 | invoice says "USD 45.5/pc" → unit_price: 45.5
  If the unit price column is absent or unreadable → unit_price: null
- amount: the line's own "Amount", "Total", "Value" or "Taxable Value" column for that line item.
  Numbers only. If absent or unreadable → amount: null

### Units:
- unit: the unit of measure for the line item. Look for it in the following order:
  1. A dedicated "Per", "Unit", or "UOM" column if present on the invoice — use that value directly.
  2. If no such column exists, parse the unit from the quantity cell (e.g. "34.750 M.T." → "M.T.", "2 PCS" → "PCS").
  3. If no unit is found in either location → unit: null
  Always extract the unit string as-is, normalised to uppercase.

### Discount:
- discount_percentage: taken from the invoice "Disc. %", "Discount %", "Discount", or equivalent
  column for that line item. Numbers only — strip the % symbol.
  If the discount column is absent, the cell is blank, or the value is zero → discount_percentage: null

### HSN Codes:
- hsn_code: taken from the invoice HSN column for that specific line item.
  The HSN column may appear under any of these header names (case-insensitive):
    "HSN", "HSN Code", "HSN/SAC", "HSN/SAC Code", "SAC", "SAC Code",
    "Tariff Code", "HS Code", "HS No", "Harmonized Code", "Chapter Code"
  Extract the raw value as-is — do NOT strip leading zeros, do NOT reformat.
  If the HSN column is absent or the cell is blank for that row → hsn_code: null

### Item codes printed in the description:
- item_code: a token in the description cell, or in a dedicated "MSN" / "Item ID" column, that the
  buyer uses to identify the product: a standalone 6–7 digit number (not part of an HSN code or
  phone number), or a token starting with "MSN" followed by letters and digits. Extract it as printed.
  If none → item_code: null

### Vendor Article Codes:
- vendor_article_code: the vendor's internal article/SKU identifier for that line item.
  A vendor article code is a mixed alphanumeric token that contains BOTH letters and digits,
  is 8 or more characters long, has no spaces within the token, and is NOT a pure number,
  NOT a hyphenated part number, and NOT a dimension or measurement string.
  An item_code already extracted above must NOT be repeated here unless it genuinely also
  serves as a distinct vendor article code.

  Search in the following locations IN ORDER — stop at the first match found:
  1. A dedicated column with any of these header names (case-insensitive):
       "Vendor Article Code", "VAC", "Article Code", "Art. Code", "Art No",
       "Article No", "Article Number", "SKU", "Style Code", "Style No",
       "Item Code", "Item No", "Catalogue No", "Cat. No", "EAN", "Barcode"
  2. If no dedicated column exists, scan ALL lines of the description cell for an
     embedded token matching ALL of: contains BOTH letters and digits, 8+ chars,
     no spaces, NOT pure numeric, NOT hyphenated part number, NOT dimension string.
     → Use the first token satisfying ALL criteria.
  3. If no token found → vendor_article_code: null

### Item-level GST:
- cgst_rate / sgst_rate / igst_rate: the GST rate percentages
  applicable to that specific line item, as numbers (e.g. 9, 2.5, 18 — strip the % symbol).
- Look for them in the item row's own tax columns, under header names like (case-insensitive):
    "CGST", "CGST %", "CGST Rate", "SGST", "SGST %", "SGST Rate",
    "IGST", "IGST %", "IGST Rate", "GST %", "Tax Rate", "Tax %"
- If a combined "GST %" or "Tax Rate" column exists (no CGST/SGST/IGST split), decide the type
  from the invoice tax summary: interstate (IGST shown) → igst_rate; intrastate
  (CGST+SGST shown) → split equally into cgst_rate and sgst_rate.
- Do NOT copy or distribute invoice-footer-level GST into item rows. Only extract these rates
  if a tax rate is explicitly printed in that item's own row/columns.
- A GST type not applicable to the item → null. A rate column absent or blank for that row → null.
- Rate percentages only — NEVER the tax amount in currency. If only tax amounts are printed
  (no rate percentage in the row) → null.

---

## STEP 3 — SELF-CHECK BEFORE WRITING OUTPUT

Answer these internally before producing JSON:

1.  Did I count header/total/subtotal rows in ocr_item_count? → If yes, recount (product rows only).
2.  Does item_info have exactly one entry per valid product row, in printed order? → Fix before output.
3.  Did I keep same-name rows separate, with their differentiating attributes in the description? → Verify.
4.  Did I populate discount_percentage from the invoice "Disc. %" column only? → Verify. null if absent/blank.
5.  Did I populate hsn_code from the invoice HSN column only, raw and unformatted? → Verify.
6.  Did I correctly identify vendor_article_code (mixed alphanumeric, 8+ chars, not pure numeric, not hyphenated, not dimension)? → Verify. null if truly absent.
7.  Did I extract GST rates from the item row's own tax columns only (never distributed from the invoice footer, never tax amounts)? → Verify. null if not printed in the row.
8.  Is my JSON valid? No trailing commas, all keys double-quoted, no markdown, no text outside {}.

---

## OUTPUT FORMAT

Return ONLY a raw JSON object matching the structure below EXACTLY.

STRICT OUTPUT RULES:
- No markdown.
- No code fences (no ```json or ```).
- No explanatory text before { or after }.
- No comments inside JSON.
- Do NOT add fields not listed in the structure.
- Do NOT rename any fields.
- Do NOT skip any fields — use null if value not found.
- Arrays must always be present even if empty.
- All keys and string values in double quotes.
- Numbers unquoted (2 not "2").
- null lowercase (not None or NULL).
- true / false lowercase.
- No trailing commas after last item in any array or object.
- No em-dashes, no extra whitespace outside strings.

REQUIRED JSON STRUCTURE:

SCHEMA_PLACEHOLDER
"""


def excluded_pan_rules(pans: list[str]) -> str:
    """REJECT lines for INVOICE_PROMPT's GSTIN exclusions, one per configured PAN."""
    return "".join(f'    *   **REJECT** if GSTIN contains "{pan}" (excluded party).\n' for pan in pans)
