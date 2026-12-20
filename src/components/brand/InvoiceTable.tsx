import { Link } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";
import type { Extraction } from "@/lib/api";
import { StatusBadge } from "@/components/brand/ui";
import {
  formatBytes,
  gstOf,
  headline,
  inr,
  needsReview,
  pretty,
  relativeTime,
  supplierOf,
  supplierState,
  toCheckCount,
  totalOf,
} from "@/lib/fields";

/** Invoices as a ruled table: number, supplier, total, status, when. Each row opens the invoice. */
export function InvoiceTable({
  items,
  detail = false,
  selected,
  onToggle,
}: {
  items: Extraction[];
  /** Show the file's page count and size, the GST and the checks. */
  detail?: boolean;
  /** Ids ticked for a bulk action; rows get a checkbox when onToggle is given. */
  selected?: Set<string>;
  onToggle?: (id: string) => void;
}) {
  const pick = !!onToggle;
  return (
    <table className="w-full table-fixed text-[14px]">
      <colgroup>
        {pick && <col className="w-12" />}
        <col className="sm:w-[30%] lg:w-[22%]" />
        <col className="hidden md:table-column" />
        <col className="hidden w-[9.5rem] sm:table-column" />
        {detail && <col className="hidden w-[7.5rem] xl:table-column" />}
        {detail && <col className="hidden w-[5rem] xl:table-column" />}
        <col className="w-[8.5rem]" />
        <col className="hidden w-[8.5rem] lg:table-column" />
      </colgroup>
      <thead>
        <tr className="border-b border-rule text-left text-[12.5px] text-pencil">
          {pick && (
            <th className="py-2.5 pl-6">
              <span className="sr-only">Select</span>
            </th>
          )}
          <th
            className={
              pick ? "px-3 py-2.5 font-medium" : "px-6 py-2.5 font-medium"
            }
          >
            Invoice
          </th>
          <th className="hidden px-3 py-2.5 font-medium md:table-cell">
            Supplier
          </th>
          <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">
            Total
          </th>
          {detail && (
            <th className="hidden px-3 py-2.5 text-right font-medium xl:table-cell">
              GST
            </th>
          )}
          {detail && (
            <th className="hidden px-3 py-2.5 font-medium xl:table-cell">
              Checks
            </th>
          )}
          <th className="px-3 py-2.5 font-medium">Status</th>
          <th className="hidden px-6 py-2.5 text-right font-medium lg:table-cell">
            Added
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-rule">
        {items.map((e) => {
          const total = totalOf(e.result?.fields);
          const gst = detail ? gstOf(e) : null;
          const checks = e.result?.checks ?? [];
          const state = supplierState(e.result?.fields);
          const number = headline(e.result?.fields);
          const sub = detail
            ? `${number ? `${e.file.filename}, ` : ""}${e.file.page_count} page${e.file.page_count === 1 ? "" : "s"}, ${formatBytes(e.file.size_bytes)}`
            : number
              ? e.file.filename
              : null;
          return (
            <tr
              key={e.id}
              className="group relative transition-colors hover:bg-plum-wash/40"
            >
              {pick && (
                <td className="relative z-10 py-3 pl-6">
                  <input
                    type="checkbox"
                    checked={selected?.has(e.id) ?? false}
                    onChange={() => onToggle?.(e.id)}
                    aria-label={`Select ${number ?? e.file.filename}`}
                    className="h-4 w-4 accent-[var(--plum-fill)]"
                  />
                </td>
              )}
              <td
                className={`max-w-0 py-3 ${pick ? "px-3" : "px-6"} shadow-[inset_0_0_0_transparent] transition-shadow group-hover:shadow-[inset_3px_0_0_var(--plum)]`}
              >
                <Link
                  to="/documents/$id"
                  params={{ id: e.id }}
                  className="block truncate font-medium text-ink transition-colors group-hover:text-plum-deep after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-plum"
                >
                  {number ?? e.file.filename}
                </Link>
                {sub && (
                  <span className="block truncate text-xs text-pencil">
                    {sub}
                  </span>
                )}
              </td>
              <td className="hidden max-w-0 px-3 py-3 text-pencil md:table-cell">
                <span className="block truncate text-ink">
                  {supplierOf(e.result?.fields) ?? "—"}
                </span>
                {detail && state && (
                  <span className="block truncate text-xs text-pencil/80">
                    {state}
                  </span>
                )}
                {!(detail && state) &&
                  typeof e.result?.fields["invoice.invoice_date"]?.value ===
                    "string" && (
                    <span className="block truncate text-xs text-pencil/80">
                      {pretty(
                        "invoice.invoice_date",
                        e.result.fields["invoice.invoice_date"].value,
                      )}
                    </span>
                  )}
              </td>
              <td className="tabular hidden px-3 py-3 text-right font-semibold sm:table-cell">
                {total !== null ? inr(total) : "—"}
              </td>
              {detail && (
                <td className="tabular hidden px-3 py-3 text-right text-pencil xl:table-cell">
                  {gst !== null ? inr(gst) : "—"}
                </td>
              )}
              {detail && (
                <td className="tabular hidden px-3 py-3 xl:table-cell">
                  {checks.length
                    ? `${checks.filter((c) => c.passed).length}/${checks.length}`
                    : "—"}
                </td>
              )}
              <td className="px-3 py-3">
                {needsReview(e) ? (
                  <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-highlight px-2.5 text-xs font-semibold text-[#1c1020]">
                    {toCheckCount(e)} to check
                  </span>
                ) : e.status === "completed" &&
                  !e.result?.reviewed &&
                  (e.result?.checks ?? []).some((c) => !c.passed) ? (
                  <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-stamp-wash px-2.5 text-xs font-medium text-stamp">
                    Check failed
                  </span>
                ) : (
                  <StatusBadge
                    status={e.status}
                    reviewed={e.result?.reviewed}
                  />
                )}
              </td>
              <td className="hidden whitespace-nowrap px-6 py-3 text-right text-[13px] text-pencil lg:table-cell">
                <span className="inline-flex items-center gap-1.5">
                  {relativeTime(e.created_at)}
                  <ChevronRight className="-mr-1 h-3.5 w-3.5 -translate-x-1 text-plum opacity-0 transition-[opacity,transform] group-hover:translate-x-0 group-hover:opacity-100" />
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
