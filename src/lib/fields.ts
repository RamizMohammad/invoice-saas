import type { Check, Extraction, FieldValue } from "@/lib/api";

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

// -- reading values ----------------------------------------------------------------

/** GST state codes (first two digits of a GSTIN). */
const STATES: Record<string, string> = {
  "01": "Jammu and Kashmir",
  "02": "Himachal Pradesh",
  "03": "Punjab",
  "04": "Chandigarh",
  "05": "Uttarakhand",
  "06": "Haryana",
  "07": "Delhi",
  "08": "Rajasthan",
  "09": "Uttar Pradesh",
  "10": "Bihar",
  "11": "Sikkim",
  "12": "Arunachal Pradesh",
  "13": "Nagaland",
  "14": "Manipur",
  "15": "Mizoram",
  "16": "Tripura",
  "17": "Meghalaya",
  "18": "Assam",
  "19": "West Bengal",
  "20": "Jharkhand",
  "21": "Odisha",
  "22": "Chhattisgarh",
  "23": "Madhya Pradesh",
  "24": "Gujarat",
  "26": "Dadra and Nagar Haveli and Daman and Diu",
  "27": "Maharashtra",
  "29": "Karnataka",
  "30": "Goa",
  "31": "Lakshadweep",
  "32": "Kerala",
  "33": "Tamil Nadu",
  "34": "Puducherry",
  "35": "Andaman and Nicobar Islands",
  "36": "Telangana",
  "37": "Andhra Pradesh",
  "38": "Ladakh",
  "97": "Other Territory",
  "99": "Centre Jurisdiction",
};

const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

/** "27AABCU9603R1ZM" -> { state: "Maharashtra", pan: "AABCU9603R" }, or null when it isn't GSTIN-shaped. */
export function gstinInfo(
  v: unknown,
): { state: string | null; pan: string } | null {
  if (typeof v !== "string") return null;
  const g = v.trim().toUpperCase();
  if (!GSTIN_RE.test(g)) return null;
  return { state: STATES[g.slice(0, 2)] ?? null, pan: g.slice(2, 12) };
}

const isGstinPath = (p: string) => p === "gstin" || p.endsWith(".gstin");
const isDatePath = (p: string) => /(^|[._])date$/.test(p);
const MONEY = new Set([
  "invoice.invoice_total",
  "invoice.additional_charges.freight_charge",
  "invoice.additional_charges.loading_charge",
  "invoice.additional_charges.other_charge.amount",
  "eway.total_invoice_amount",
  "amount",
  "unit_price",
]);
const RATE = /(^|\.)(cgst|sgst|igst)_rate$|discount_percentage$/;

/**
 * A value as a person reads it: "2026-12-04" -> "4 Dec 2026", 11800 -> "₹11,800.00",
 * 18 (a rate) -> "18%". Editing still shows the raw value.
 */
export function pretty(path: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "";
  if (
    typeof v === "string" &&
    isDatePath(path) &&
    /^\d{4}-\d{2}-\d{2}$/.test(v)
  ) {
    const d = new Date(`${v}T00:00:00`);
    if (!Number.isNaN(d.getTime()))
      return d.toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
  }
  if (typeof v === "number") {
    const last = path.split(".").at(-1) ?? path;
    if (MONEY.has(path) || MONEY.has(last))
      return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }).format(v);
    if (RATE.test(path)) return `${v}%`;
    return v.toLocaleString("en-IN");
  }
  return display(v);
}

/** A line under a value that explains it, when there is one: a GSTIN's state and PAN. */
export function valueNote(path: string, v: unknown): string | null {
  if (!isGstinPath(path)) return null;
  const info = gstinInfo(v);
  if (!info) return null;
  return `${info.state ?? "Unknown state"} · PAN ${info.pan}`;
}

/** Plain names for the backend's cross-checks. */
export const CHECK_LABEL: Record<string, string> = {
  gstin_valid: "GSTIN is valid",
  pan_matches_gstin: "PAN matches the GSTIN",
  tax_type_matches_states: "Tax type fits the states",
  cgst_equals_sgst: "CGST equals SGST",
  line_arithmetic: "Quantity × price = amount",
  items_within_total: "Lines fit within the total",
  total_adds_up: "Lines + charges + GST = total",
  hsn_format: "HSN/SAC codes well-formed",
  date_readable: "Dates readable",
  invoice_date_plausible: "Invoice date is plausible",
  eway_matches_invoice: "E-way bill matches the invoice",
};

export const checkLabel = (code: string) => CHECK_LABEL[code] ?? humanize(code);

/** Checks grouped by code: one row per kind, failed if any instance failed. */
export function groupChecks(checks: Check[]) {
  const by = new Map<
    string,
    { code: string; passed: number; failed: Check[] }
  >();
  for (const c of checks) {
    const g = by.get(c.code) ?? { code: c.code, passed: 0, failed: [] };
    if (c.passed) g.passed += 1;
    else g.failed.push(c);
    by.set(c.code, g);
  }
  return [...by.values()].sort(
    (a, b) => Number(b.failed.length > 0) - Number(a.failed.length > 0),
  );
}

/** Failed-check messages per field path ("invoice.invoice_total", "line_items.2.amount"). */
export function doubtsByField(
  checks: Check[] | undefined,
): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const c of checks ?? [])
    if (!c.passed)
      for (const f of c.fields) out.set(f, [...(out.get(f) ?? []), c.message]);
  return out;
}

/** "6.2 s", "1 min 5 s". */
export function seconds(s: number): string {
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`;
  const m = Math.floor(s / 60);
  return `${m} min ${Math.round(s % 60)} s`;
}

/** How many values a person should look at: present but unsure, or missing. */
export function toCheckCount(e: Extraction): number {
  if (!e.result) return 0;
  return Object.values(e.result.fields).filter(
    (f) =>
      f.value !== null && f.value !== "" && f.confidence < REVIEW_THRESHOLD,
  ).length;
}

const numOf = (v: unknown): number | null => {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v.replace(/[,\s₹]/g, ""));
    return Number.isFinite(n) ? n : null;
  }
  return null;
};

/**
 * The GST on an invoice, worked out from its lines: each line's amount times its
 * IGST rate, or CGST plus SGST. Null when no line has both an amount and a rate.
 */
export function gstOf(e: Extraction): number | null {
  let tax = 0;
  let seen = false;
  for (const r of e.result?.line_items ?? []) {
    const a = numOf(r["amount"]?.value);
    const rate =
      (numOf(r["igst_rate"]?.value) ?? 0) ||
      (numOf(r["cgst_rate"]?.value) ?? 0) + (numOf(r["sgst_rate"]?.value) ?? 0);
    if (a !== null && rate > 0) {
      tax += (a * rate) / 100;
      seen = true;
    }
  }
  return seen ? Math.round(tax * 100) / 100 : null;
}

/** True when checks ran on this invoice and every one passed. */
export function passedEveryCheck(e: Extraction): boolean {
  const checks = e.result?.checks;
  return !!checks && checks.length > 0 && checks.every((c) => c.passed);
}

/** The supplier's state, from the first two digits of its GSTIN. */
export function supplierState(
  fields: Record<string, FieldValue> | undefined,
): string | null {
  return gstinInfo(fields?.["supplier.gstin"]?.value)?.state ?? null;
}

/** "₹38.4 L", "₹1.2 Cr", "₹62,480": short Indian money for headline figures. */
export function inrShort(n: number): string {
  if (Math.abs(n) >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
  if (Math.abs(n) >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
  return `₹${Math.round(n).toLocaleString("en-IN")}`;
}
