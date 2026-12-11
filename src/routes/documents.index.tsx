import { createFileRoute, Link } from "@tanstack/react-router";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { FileStack, Loader2, Search, ScanLine } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell } from "@/components/brand/AppShell";
import {
  GlassCard,
  GradientButton,
  PageHeader,
  StatusBadge,
} from "@/components/brand/ui";
import { api } from "@/lib/api";
import {
  formatBytes,
  headline,
  inr,
  needsReview,
  relativeTime,
  totalOf,
} from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/documents/")({
  head: () => ({ meta: [{ title: "Documents · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Documents />
    </AppShell>
  ),
});

function Documents() {
  const types = useDocTypes();
  const [docType, setDocType] = useState<string>("");
  const [query, setQuery] = useState("");

  const list = useInfiniteQuery({
    queryKey: ["extractions", "list", docType],
    queryFn: ({ pageParam }) =>
      api.extractions.list({
        limit: 25,
        cursor: pageParam,
        doc_type: docType || undefined,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) =>
        p.items.some((e) => e.status === "queued" || e.status === "processing"),
      )
        ? 3000
        : false,
  });

  const items = useMemo(() => {
    const all = list.data?.pages.flatMap((p) => p.items) ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter((e) =>
      [e.file.filename, headline(e.result?.fields) ?? "", e.id].some((s) =>
        s.toLowerCase().includes(q),
      ),
    );
  }, [list.data, query]);

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle="Everything your team and your API keys have sent the bear."
        actions={
          <Link to="/extract">
            <GradientButton>
              <ScanLine className="h-4 w-4" /> New extraction
            </GradientButton>
          </Link>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div className="flex rounded-full border border-white/10 bg-white/[0.04] p-1 text-sm">
          {[{ name: "", label: "All" }, ...types.items].map((t) => (
            <button
              key={t.name}
              onClick={() => setDocType(t.name)}
              className={cn(
                "rounded-full px-4 py-1.5 font-medium transition",
                docType === t.name
                  ? "bg-secondary text-secondary-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        <label className="relative ml-auto w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search file or invoice number"
            aria-label="Search documents"
            className="w-full rounded-full border border-white/10 bg-white/[0.04] py-2 pl-10 pr-4 text-sm outline-none focus:border-accent/50"
          />
        </label>
      </div>

      <GlassCard className="overflow-hidden p-0">
        {list.isLoading ? (
          <div className="grid place-items-center py-20">
            <Loader2 className="h-6 w-6 animate-spin text-accent" />
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-16 text-center">
            <Bear
              pose={query ? "review" : "upload"}
              say={query ? "Nothing by that name…" : "Nothing here yet."}
              bubble="right"
              glow={false}
              className="w-32"
            />
            <p className="mt-6 text-muted-foreground">
              {query
                ? "Try another search."
                : "Upload a document and it shows up here."}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <thead>
                <tr className="border-b hairline text-left font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
                  <th className="px-6 py-3 font-normal">Document</th>
                  <th className="px-3 py-3 font-normal">Type</th>
                  <th className="px-3 py-3 text-right font-normal">Amount</th>
                  <th className="px-3 py-3 font-normal">Status</th>
                  <th className="px-6 py-3 text-right font-normal">Added</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {items.map((e) => {
                  const total = totalOf(e.result?.fields);
                  return (
                    <tr
                      key={e.id}
                      className="group transition hover:bg-white/[0.03]"
                    >
                      <td className="px-6 py-3.5">
                        <Link
                          to="/documents/$id"
                          params={{ id: e.id }}
                          className="flex items-center gap-3"
                        >
                          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white/[0.06]">
                            <FileStack className="h-4 w-4 text-accent" />
                          </span>
                          <span className="min-w-0">
                            <span className="block truncate font-medium group-hover:text-accent">
                              {headline(e.result?.fields) ?? e.file.filename}
                            </span>
                            <span className="block truncate text-xs text-muted-foreground">
                              {e.file.filename} · {e.file.page_count} page
                              {e.file.page_count === 1 ? "" : "s"} ·{" "}
                              {formatBytes(e.file.size_bytes)}
                            </span>
                          </span>
                        </Link>
                      </td>
                      <td className="px-3 py-3.5 text-muted-foreground">
                        {types.byName(e.doc_type)?.label ?? e.doc_type}
                      </td>
                      <td className="px-3 py-3.5 text-right font-mono">
                        {total !== null ? inr(total) : "—"}
                      </td>
                      <td className="px-3 py-3.5">
                        {needsReview(e) ? (
                          <span className="rounded-full bg-gold/15 px-2.5 py-0.5 text-xs font-semibold text-gold ring-1 ring-gold/30">
                            Needs review
                          </span>
                        ) : (
                          <StatusBadge
                            status={e.status}
                            reviewed={e.result?.reviewed}
                          />
                        )}
                      </td>
                      <td className="px-6 py-3.5 text-right text-muted-foreground">
                        {relativeTime(e.created_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </GlassCard>

      {list.hasNextPage && (
        <div className="mt-6 flex justify-center">
          <button
            onClick={() => list.fetchNextPage()}
            disabled={list.isFetchingNextPage}
            className="inline-flex items-center gap-2 rounded-full border border-white/15 px-5 py-2 text-sm font-semibold hover:bg-white/10"
          >
            {list.isFetchingNextPage && (
              <Loader2 className="h-4 w-4 animate-spin" />
            )}{" "}
            Load more
          </button>
        </div>
      )}
    </>
  );
}
