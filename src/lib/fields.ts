import type { Extraction, FieldValue } from "@/lib/api";

/** Invoice fields whose generated names read badly: [label inside its group, label on its own]. */
const LABELS: Record<string, [string, string]> = {
  gstin: ["GSTIN", "GSTIN"],
  is_e_invoice: ["E-invoice", "E-invoice"],
  irn: ["IRN", "IRN"],
  po_number: ["PO number", "PO number"],
  "invoice.invoice_number": ["Number", "Invoice number"],
  "invoice.invoice_date": ["Date", "Invoice date"],
  "invoice.invoice_total": ["Total", "Invoice total"],
  "invoice.additional_charges.freight_charge": ["Freight", "Freight charge"],
  "invoice.additional_charges.loading_charge": ["Loading", "Loading charge"],
  "invoice.additional_charges.other_charge.name": [
    "Other charge",
    "Other charge name",
  ],
  "invoice.additional_charges.other_charge.amount": [
    "Other charge amount",
    "Other charge amount",
  ],
  "invoice.transport_details.transporter_name": ["Transporter", "Transporter"],
  "invoice.transport_details.vehicle_number": [
    "Vehicle number",
    "Vehicle number",
  ],
  "invoice.transport_details.awb_number": ["AWB number", "AWB number"],
  "invoice.ewaybill_details.ewaybill_number": [
    "E-way bill number",
    "E-way bill number",
  ],
  "invoice.ewaybill_details.ewaybill_date": [
    "E-way bill date",
    "E-way bill date",
  ],
  "document_flags.is_original_invoice": ["Marked original", "Marked original"],
  "document_flags.is_not_duplicate": [
    "Not a duplicate copy",
    "Not a duplicate copy",
  ],
  "document_flags.is_tax_invoice": ["Says tax invoice", "Says tax invoice"],
  "document_flags.overwriting_not_allowed": [
    "No overwriting",
    "No overwriting",
  ],
  "document_flags.qr_present": ["QR code present", "QR code"],
  "signature.signatory_name": ["Signatory", "Signatory"],
  "signature.name_matches_supplier": [
    "Matches supplier",
    "Signatory matches supplier",
  ],
  "signature.is_digitally_signed": ["Digitally signed", "Digital signature"],
  "signature.is_signed": ["Signed", "Signature"],
  "signature.is_stamped": ["Stamped", "Stamp"],
  "signature.is_signed_inside_stamp": [
    "Signed inside stamp",
    "Signed inside stamp",
  ],
  "gst.cgst_sgst_mentioned": ["CGST and SGST shown", "CGST and SGST shown"],
  "gst.igst_mentioned": ["IGST shown", "IGST shown"],
  "gst.cgst_rate": ["CGST rate", "CGST rate"],
  "gst.sgst_rate": ["SGST rate", "SGST rate"],
  "gst.igst_rate": ["IGST rate", "IGST rate"],
  extracted_item_count: ["Line items read", "Line items read"],
};

/** A field's name with its group, for places that show it alone: "supplier.address" -> "Supplier address". */
export function fieldLabel(path: string): string {
  const known = LABELS[path];
  if (known) return known[1];
  const parts = path.split(".");
  if (parts.length === 1) return humanize(path);
  const group = humanize(parts[0] ?? "");
  const own = humanize(path);
  return own.toLowerCase().startsWith(group.toLowerCase())
    ? own
    : `${group} ${own.charAt(0).toLowerCase()}${own.slice(1)}`;
}

/** "invoice.invoice_number" -> "Number" (inside its group); "account.ifsc" -> "IFSC". */
export function humanize(path: string): string {
  const known = LABELS[path];
  if (known) return known[0];
  const last = path.split(".").at(-1) ?? path;
  const acronyms: Record<string, string> = {
    gstin: "GSTIN",
    pan: "PAN",
    ifsc: "IFSC",
    micr: "MICR",
    irn: "IRN",
    tds: "TDS",
    hsn: "HSN",
    po: "PO",
    utr: "UTR",
    awb: "AWB",
    id: "ID",
    cgst: "CGST",
    sgst: "SGST",
    igst: "IGST",
  };
  const words = last.split("_").map((w) => acronyms[w] ?? w);
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The group a field belongs to: its first path segment, or "General" for top-level fields. */
export function groupOf(path: string): string {
  const parts = path.split(".");
  if (parts.length === 1) return "Invoice";
  const g = parts[0] ?? "";
  return g === "document_flags"
    ? "Document"
    : g === "gst"
      ? "GST"
      : humanize(g);
}

export function groupFields(paths: string[]): [string, string[]][] {
  const groups = new Map<string, string[]>();
  for (const p of paths) {
    const g = groupOf(p);
    groups.set(g, [...(groups.get(g) ?? []), p]);
  }
  return [...groups.entries()];
}

export const display = (v: unknown): string =>
  v === null || v === undefined
    ? ""
    : typeof v === "boolean"
      ? v
        ? "Yes"
        : "No"
      : typeof v === "object"
        ? JSON.stringify(v)
        : String(v);

/**
 * Turn the text a user typed back into a value for PATCH /fields, using the type of
 * the value it replaces. The backend re-validates; a wrong type comes back as 422.
 */
export function coerce(text: string, previous: unknown): unknown {
  const t = text.trim();
  if (t === "") return null;
  if (typeof previous === "number") {
    const n = Number(t.replace(/,/g, ""));
    return Number.isFinite(n) ? n : t;
  }
  if (typeof previous === "boolean") {
    if (/^(true|yes|1)$/i.test(t)) return true;
    if (/^(false|no|0)$/i.test(t)) return false;
  }
  return t;
}

export const pct = (c: number) => `${Math.round(c * 100)}%`;
export const confidenceClass = (c: number, threshold = 0.8) =>
  c >= threshold ? "bg-tick-wash text-tick" : "bg-highlight text-ink";

export const formatBytes = (n: number) =>
  n < 1024
    ? `${n} B`
    : n < 1024 * 1024
      ? `${(n / 1024).toFixed(1)} KB`
      : `${(n / 1024 / 1024).toFixed(1)} MB`;
export const formatDate = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "—";

export type { FieldValue };

/** "3 min ago", "yesterday", or a date. */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (seconds < 45) return "just now";
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  for (const [unit, size] of [
    ["minute", 60],
    ["hour", 3600],
    ["day", 86400],
  ] as const) {
    const next = unit === "minute" ? 3600 : unit === "hour" ? 86400 : 86400 * 7;
    if (seconds < next) return rtf.format(-Math.round(seconds / size), unit);
  }
  return new Date(iso).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** The headline value of an extraction for list views (invoice number, account, payer...). */
export function headline(
  fields: Record<string, FieldValue> | undefined,
): string | null {
  if (!fields) return null;
  for (const key of [
    "invoice.invoice_number",
    "supplier.name",
    "account.account_number",
    "account_number",
    "payer.name",
    "bank_name",
    "payer.name",
    "payment_reference",
  ]) {
    const v = fields[key]?.value;
    if (v !== null && v !== undefined && v !== "") return String(v);
  }
  return null;
}

/** The total of an extraction, when the type has one. */
export function totalOf(
  fields: Record<string, FieldValue> | undefined,
): number | null {
  if (!fields) return null;
  for (const key of [
    "invoice.invoice_total",
    "closing_balance",
    "total_amount_paid",
    "total_paid",
  ]) {
    const v = fields[key]?.value;
    if (typeof v === "number") return v;
  }
  return null;
}

export const inr = (n: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(n);

export const REVIEW_THRESHOLD = 0.8;

/** A finished, not yet reviewed extraction with a field below the review threshold. */
export function needsReview(e: Extraction): boolean {
  if (e.status !== "completed" || !e.result || e.result.reviewed) return false;
  return Object.values(e.result.fields).some(
    (f) => f.value !== null && f.confidence < REVIEW_THRESHOLD,
  );
}

/** Field paths that read below the review threshold, least confident first. */
export function lowFields(e: Extraction): string[] {
  if (!e.result) return [];
  return Object.entries(e.result.fields)
    .filter(([, f]) => f.value !== null && f.confidence < REVIEW_THRESHOLD)
    .sort(([, a], [, b]) => a.confidence - b.confidence)
    .map(([path]) => path);
}

/** The supplier's name on an invoice, when it was read. */
export function supplierOf(
  fields: Record<string, FieldValue> | undefined,
): string | null {
  const v = fields?.["supplier.name"]?.value;
  return typeof v === "string" && v ? v : null;
}
