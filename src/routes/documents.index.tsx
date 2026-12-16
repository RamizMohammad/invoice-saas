import { createFileRoute, Link } from "@tanstack/react-router";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useMemo, useState } from "react";
import { Loader2, Search, Upload } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell } from "@/components/brand/AppShell";
import { InvoiceTable } from "@/components/brand/InvoiceTable";
import {
  Button,
  buttonClass,
  inputClass,
  PageHeader,
} from "@/components/brand/ui";
import { api, errorMessage, type Extraction } from "@/lib/api";
import { headline, needsReview, supplierOf } from "@/lib/fields";
import { cn } from "@/lib/utils";
export const Route = createFileRoute("/documents/")({
  head: () => ({ meta: [{ title: "Documents · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Documents />
    </AppShell>
  ),
});

const FILTERS = [
  { key: "all", label: "All" },
  { key: "check", label: "To check" },
  { key: "working", label: "Reading" },
  { key: "failed", label: "Failed" },
  { key: "reviewed", label: "Reviewed" },
] as const;
type Filter = (typeof FILTERS)[number]["key"];

const matches = (e: Extraction, f: Filter) =>
  f === "all"
    ? true
    : f === "check"
      ? needsReview(e)
      : f === "failed"
        ? e.status === "failed"
        : f === "reviewed"
          ? !!e.result?.reviewed
          : e.status === "queued" ||
            e.status === "processing" ||
            e.status === "pending";

const WHEN = [
  { key: "all", label: "Any date" },
  { key: "7d", label: "Last 7 days" },
  { key: "month", label: "This month" },
  { key: "last", label: "Last month" },
] as const;
type When = (typeof WHEN)[number]["key"];

/** Whether an invoice was added in the chosen period. */
function inPeriod(iso: string, when: When): boolean {
  if (when === "all") return true;
  const d = new Date(iso);
  const now = new Date();
  if (when === "7d") return now.getTime() - d.getTime() <= 7 * 864e5;
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  if (when === "month") return d >= start;
  const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  return d >= prev && d < start;
}

function Documents() {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [when, setWhen] = useState<When>("all");
  const [supplier, setSupplier] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [marking, setMarking] = useState(false);
  const queryClient = useQueryClient();
  const toggle = (id: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const markReviewed = async () => {
    setMarking(true);
    const ids = [...selected];
    const results = await Promise.allSettled(
      ids.map((id) => api.extractions.review(id)),
    );
    const failedCount = results.filter((r) => r.status === "rejected").length;
    setMarking(false);
    setSelected(new Set());
    await queryClient.invalidateQueries({ queryKey: ["extractions"] });
    if (failedCount)
      toast.error(
        `${failedCount} of ${ids.length} couldn't be marked: ${errorMessage(
          (
            results.find(
              (r) => r.status === "rejected",
            ) as PromiseRejectedResult
          ).reason,
        )}`,
      );
    else
      toast.success(
        `Marked ${ids.length} invoice${ids.length === 1 ? "" : "s"} as reviewed`,
      );
  };

  const list = useInfiniteQuery({
    queryKey: ["extractions", "list"],
    queryFn: ({ pageParam }) =>
      api.extractions.list({ limit: 25, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) =>
        p.items.some((e) => e.status === "queued" || e.status === "processing"),
      )
        ? 3000
        : false,
  });

  const all = useMemo(
    () => list.data?.pages.flatMap((p) => p.items) ?? [],
    [list.data],
  );
  const counts = useMemo(
    () =>
      Object.fromEntries(
        FILTERS.map((f) => [
          f.key,
          all.filter((e) => matches(e, f.key)).length,
        ]),
      ),
    [all],
  ) as Record<Filter, number>;
  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    return all.filter(
      (e) =>
        matches(e, filter) &&
        inPeriod(e.created_at, when) &&
        (!supplier ||
          (supplierOf(e.result?.fields) ?? "").toLowerCase() === supplier) &&
        (!q ||
          [
            e.file.filename,
            headline(e.result?.fields) ?? "",
            supplierOf(e.result?.fields) ?? "",
            e.id,
          ].some((s) => s.toLowerCase().includes(q))),
    );
  }, [all, filter, query, when, supplier]);
  const suppliers = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of all) {
      const n = supplierOf(e.result?.fields);
      if (n) m.set(n.toLowerCase(), n);
    }
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [all]);

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle={
          list.data
            ? counts.check
              ? `${all.length.toLocaleString("en-IN")}${list.hasNextPage ? "+" : ""} invoices. ${counts.check} need a look before you export.`
              : `${all.length.toLocaleString("en-IN")}${list.hasNextPage ? "+" : ""} invoices, uploaded here or sent through your API keys.`
            : "Every invoice uploaded here or sent through your API keys."
        }
        actions={
          <Link to="/extract" className={buttonClass("primary")}>
            <Upload /> Upload invoices
          </Link>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div
          className="flex flex-wrap gap-2 text-[14px]"
          role="tablist"
          aria-label="Filter"
        >
          {FILTERS.map((f) => (
            <button
              key={f.key}
              role="tab"
              aria-selected={filter === f.key}
              onClick={() => setFilter(f.key)}
              className={cn(
                "inline-flex h-9 items-center gap-1.5 rounded-full px-4 font-semibold transition-colors",
                filter === f.key
                  ? "bg-night text-white"
                  : "border border-rule-strong text-pencil hover:border-ink/40 hover:text-ink",
              )}
            >
              {f.label}
              {list.data && (
                <span className="tabular font-medium opacity-70">
                  {counts[f.key]}
                </span>
              )}
            </button>
          ))}
        </div>
        <div className="flex w-full flex-wrap gap-2.5">
          <label className="relative min-w-[16rem] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-pencil" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search invoice number, supplier or file name"
              aria-label="Search documents"
              className={cn(inputClass, "pl-9")}
            />
          </label>
          <select
            value={when}
            onChange={(e) => setWhen(e.target.value as When)}
            aria-label="Date added"
            className={cn(inputClass, "w-auto pr-8")}
          >
            {WHEN.map((w) => (
              <option key={w.key} value={w.key}>
                {w.label}
              </option>
            ))}
          </select>
          <select
            value={supplier}
            onChange={(e) => setSupplier(e.target.value)}
            aria-label="Supplier"
            className={cn(inputClass, "w-auto max-w-[14rem] pr-8")}
          >
            <option value="">All suppliers</option>
            {suppliers.map(([k, n]) => (
              <option key={k} value={k}>
                {n}
              </option>
            ))}
          </select>
        </div>
      </div>

      {selected.size > 0 && (
        <div className="band mb-3 flex flex-wrap items-center gap-4 rounded-xl px-4 py-2.5 text-[14px]">
          <b className="text-white">{selected.size} selected</b>
          <button
            type="button"
            onClick={markReviewed}
            disabled={marking}
            className="inline-flex items-center gap-1.5 font-semibold text-highlight disabled:opacity-50"
          >
            {marking && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Mark as reviewed
          </button>
          <button
            type="button"
            onClick={() => setSelected(new Set())}
            className="ml-auto text-[#a796ad] hover:text-white"
          >
            Clear
          </button>
        </div>
      )}

      <div className="sheet overflow-hidden rounded-2xl">
        {list.isLoading ? (
          <div className="space-y-3 p-6">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="h-9 animate-pulse rounded bg-ledger" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-16 text-center">
            <Bear
              pose={all.length ? "review" : "upload"}

              glow={false}
              className="w-28"
            />
            <p className="mt-5 font-medium">
              {!all.length
                ? "No invoices yet"
                : query
                  ? `Nothing matches "${query.trim()}"`
                  : `No invoices in "${FILTERS.find((f) => f.key === filter)?.label}"`}
            </p>
            <p className="mt-1 max-w-xs text-sm text-pencil">
              {!all.length
                ? "Upload a PDF or a photo of an invoice and it shows up here."
                : "Try another search or filter. Only loaded invoices are searched."}
            </p>
            {!all.length && (
              <Link
                to="/extract"
                className={buttonClass("primary", "md", "mt-5")}
              >
                Upload invoices
              </Link>
            )}
          </div>
        ) : (
          <InvoiceTable
            items={items}
            detail
            selected={selected}
            onToggle={toggle}
          />
        )}
      </div>

      {counts.check > 0 && filter !== "check" && (
        <div className="sheet mt-4 flex flex-wrap items-center gap-5 rounded-2xl px-6 py-4">
          <Bear pose="review" glow={false} className="w-20 shrink-0" />
          <div className="min-w-[16rem] flex-1">
            <p className="font-display text-[19px] font-bold tracking-[-0.02em]">
              The bear sorted these for you.
            </p>
            <p className="mt-1 max-w-[62ch] text-[14.5px] text-pencil">
              Invoices that passed every check are ready to export. The{" "}
              {counts.check} with a yellow tag have a value the bear wasn't sure
              about.
            </p>
          </div>
          <Button onClick={() => setFilter("check")}>
            Review the {counts.check}
          </Button>
        </div>
      )}

      {list.hasNextPage && (
        <div className="mt-6 flex justify-center">
          <Button
            variant="secondary"
            onClick={() => list.fetchNextPage()}
            disabled={list.isFetchingNextPage}
          >
            {list.isFetchingNextPage && <Loader2 className="animate-spin" />}
            Load older invoices
          </Button>
        </div>
      )}
    </>
  );
}
