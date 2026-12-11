import { createFileRoute, Link } from "@tanstack/react-router";
import { useInfiniteQuery } from "@tanstack/react-query";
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
import { api, type Extraction } from "@/lib/api";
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
] as const;
type Filter = (typeof FILTERS)[number]["key"];

const matches = (e: Extraction, f: Filter) =>
  f === "all"
    ? true
    : f === "check"
      ? needsReview(e)
      : f === "failed"
        ? e.status === "failed"
        : e.status === "queued" ||
          e.status === "processing" ||
          e.status === "pending";

function Documents() {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");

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
        (!q ||
          [
            e.file.filename,
            headline(e.result?.fields) ?? "",
            supplierOf(e.result?.fields) ?? "",
            e.id,
          ].some((s) => s.toLowerCase().includes(q))),
    );
  }, [all, filter, query]);

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle="Every invoice uploaded here or sent through your API keys."
        actions={
          <Link to="/extract" className={buttonClass("primary")}>
            <Upload /> Upload invoices
          </Link>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div
          className="inline-flex rounded-md border border-rule-strong bg-sheet p-0.5 text-[13px]"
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
                "inline-flex items-center gap-1.5 rounded-[4px] px-3 py-1.5 font-medium transition-colors",
                filter === f.key
                  ? "bg-ink text-white"
                  : "text-pencil hover:text-ink",
              )}
            >
              {f.label}
              {list.data && f.key !== "all" && (
                <span className="tabular opacity-70">{counts[f.key]}</span>
              )}
            </button>
          ))}
        </div>
        <label className="relative ml-auto w-full sm:w-80">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-pencil" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Invoice number, supplier or file name"
            aria-label="Search documents"
            className={cn(inputClass, "pl-9")}
          />
        </label>
      </div>

      <div className="sheet overflow-hidden rounded-[10px]">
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
              bubble="none"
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
          <InvoiceTable items={items} detail />
        )}
      </div>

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
