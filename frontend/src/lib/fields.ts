import type {
  DocTypeInfo,
  DocTypePath,
  DocumentStatus,
  FieldValue,
} from "@/lib/api";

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
    ? "bg-secondary text-secondary-foreground"
    : c >= threshold
      ? "bg-gold text-primary"
      : "bg-destructive text-destructive-foreground";

export const STATUS_LABEL: Record<DocumentStatus, string> = {
  uploaded: "Uploaded",
  queued: "Queued",
  processing: "Processing",
  extracted: "Extracted",
  reviewed: "Reviewed",
  failed: "Failed",
};
export const statusClass = (s: DocumentStatus) =>
  s === "failed"
    ? "bg-destructive text-destructive-foreground"
    : s === "extracted" || s === "reviewed"
      ? "bg-secondary text-secondary-foreground"
      : "bg-gold text-primary";

/** Fallback when /api/doc-types has not loaded yet. */
export const DOC_TYPES_FALLBACK: Pick<
  DocTypeInfo,
  "name" | "label" | "path"
>[] = [
  { name: "invoice", label: "Invoice", path: "/api/invoices" },
  { name: "bank_statement", label: "Bank statement", path: "/api/bankdoc" },
  {
    name: "payment_advice",
    label: "Payment advice",
    path: "/api/payment-advices",
  },
];

export const isDocTypePath = (v: unknown): v is DocTypePath =>
  v === "invoices" || v === "bankdoc" || v === "payment-advices";

export const formatBytes = (n: number) =>
  n < 1024
    ? `${n} B`
    : n < 1024 * 1024
      ? `${(n / 1024).toFixed(1)} KB`
      : `${(n / 1024 / 1024).toFixed(1)} MB`;
export const formatDate = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString() : "—";

export type { FieldValue };
