import { useQuery } from "@tanstack/react-query";
import { api, type DocTypeInfo } from "@/lib/api";

/** Shown until GET /api/doc-types answers. */
export const DOC_TYPES_FALLBACK: Pick<
  DocTypeInfo,
  "name" | "label" | "description"
>[] = [
  {
    name: "invoice",
    label: "Invoice",
    description: "GST invoices: supplier, buyer, totals, taxes and line items.",
  },
  {
    name: "bank_statement",
    label: "Bank statement",
    description: "Account, period, balances and every transaction.",
  },
  {
    name: "payment_advice",
    label: "Payment advice",
    description: "Payer, payee, UTR and settled invoices with TDS.",
  },
];

/** GET /api/doc-types, cached for the session. */
export function useDocTypes(enabled = true) {
  const q = useQuery({
    queryKey: ["doc-types"],
    queryFn: api.docTypes,
    staleTime: Infinity,
    enabled,
  });
  const items = q.data?.items ?? DOC_TYPES_FALLBACK;
  const byName = (name: string) => q.data?.items.find((t) => t.name === name);
  return { ...q, items, byName };
}
