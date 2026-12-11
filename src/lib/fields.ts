import type { Extraction, FieldValue } from "@/lib/api";

/** "invoice.invoice_number" -> "Invoice number"; "account.ifsc" -> "IFSC". */
export function humanize(path: string): string {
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
  return parts.length > 1 ? humanize(parts[0] ?? "") : "General";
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
  c > 0.95
    ? "bg-mint/15 text-mint ring-1 ring-mint/30"
    : c >= threshold
      ? "bg-gold/15 text-gold ring-1 ring-gold/30"
      : "bg-destructive/20 text-[oklch(0.85_0.1_20)] ring-1 ring-destructive/40";

export const formatBytes = (n: number) =>
  n < 1024
    ? `${n} B`
    : n < 1024 * 1024
      ? `${(n / 1024).toFixed(1)} KB`
      : `${(n / 1024 / 1024).toFixed(1)} MB`;
export const formatDate = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString() : "—";

export type { FieldValue };

/** "3 min ago", "yesterday", or a date. */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (seconds < 45) return "just now";
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  for (const [unit, size] of [
    ["minute", 60],
    ["hour", 3600],
    ["day", 86400],
  ] as const) {
    const next = unit === "minute" ? 3600 : unit === "hour" ? 86400 : 86400 * 7;
    if (seconds < next) return rtf.format(-Math.round(seconds / size), unit);
  }
  return new Date(iso).toLocaleDateString();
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
