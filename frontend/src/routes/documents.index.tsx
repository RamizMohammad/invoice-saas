import { createFileRoute, Link } from "@tanstack/react-router";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { FileText, RefreshCw, Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AppShell,
  EmptyState,
  ErrorNote,
  PageHeader,
  inputClass,
  selectClass,
} from "@/components/fieldiq/AppShell";
import { GhostButton, GradientButton } from "@/components/fieldiq/ui";
import {
  api,
  errorMessage,
  slugOf,
  type DocTypePath,
  type DocumentInfo,
  type DocumentStatus,
} from "@/lib/api";
import {
  STATUS_LABEL,
  formatBytes,
  formatDate,
  isDocTypePath,
  statusClass,
} from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

const STATUSES = Object.keys(STATUS_LABEL) as DocumentStatus[];

export const Route = createFileRoute("/documents/")({
  validateSearch: (
    s: Record<string, unknown>,
  ): { type?: DocTypePath; status?: DocumentStatus } => ({
    ...(isDocTypePath(s["type"]) ? { type: s["type"] } : {}),
    ...(STATUSES.includes(s["status"] as DocumentStatus)
      ? { status: s["status"] as DocumentStatus }
      : {}),
  }),
  head: () => ({
    meta: [
      { title: "Documents — FieldIQ" },
      {
        name: "description",
        content: "Your uploaded documents and their extraction status.",
      },
    ],
  }),
  component: Documents,
});

function Documents() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const type = search.type ?? "invoices";
  const docTypes = useDocTypes();
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  const list = useInfiniteQuery({
    queryKey: ["documents", type, search.status ?? "all"],
    queryFn: ({ pageParam }) =>
      api
        .documents(type)
        .list({
          limit: 25,
          ...(pageParam ? { cursor: pageParam } : {}),
          ...(search.status ? { status: search.status } : {}),
        }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // Keep refreshing while something is queued or running.
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) =>
        p.items.some((d) => d.status === "queued" || d.status === "processing"),
      )
        ? 3000
        : false,
  });
  const docs = (list.data?.pages.flatMap((p) => p.items) ?? []).filter((d) =>
    d.filename.toLowerCase().includes(text.trim().toLowerCase()),
  );
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["documents", type] });

  const act = async (doc: DocumentInfo, what: "extract" | "delete") => {
    if (
      what === "delete" &&
      !window.confirm(
        `Delete “${doc.filename}” and its extraction results? Usage records are kept.`,
      )
    )
      return;
    setBusy(doc.id);
    try {
      if (what === "delete") {
        await api.documents(type).remove(doc.id);
        toast.success("Document deleted");
      } else {
        const r = await api.documents(type).extract(doc.id);
        toast.success(
          r.already_queued ? "Already queued" : "Extraction queued",
        );
      }
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <AppShell>
      <PageHeader
        title="Documents"
        description="Every document you uploaded, newest first."
        actions={
          <Link to="/extract">
            <GradientButton className="py-2">New extraction</GradientButton>
          </Link>
        }
      />

      <div className="mb-6 flex flex-wrap items-center gap-3">
        <div
          className="glass flex flex-wrap gap-1 rounded-full p-1"
          role="tablist"
          aria-label="Document type"
        >
          {docTypes.items.map((t) => {
            const slug = slugOf(t);
            return (
              <button
                key={slug}
                role="tab"
                aria-selected={slug === type}
                onClick={() => navigate({ search: { ...search, type: slug } })}
                className={cn(
                  "rounded-full px-4 py-1.5 text-sm transition",
                  slug === type
                    ? "bg-secondary font-semibold text-secondary-foreground"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {t.label}
              </button>
            );
          })}
        </div>
        <select
          aria-label="Status"
          value={search.status ?? ""}
          onChange={(e) =>
            navigate({
              search: {
                ...(search.type ? { type: search.type } : {}),
                ...(e.target.value
                  ? { status: e.target.value as DocumentStatus }
                  : {}),
              },
            })
          }
          className={selectClass}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
        <label className="relative min-w-48 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Filter loaded documents by file name"
            aria-label="Filter by file name"
            className={cn(inputClass, "pl-9")}
          />
        </label>
        <GhostButton className="py-2" onClick={refresh} aria-label="Refresh">
          <RefreshCw className="h-4 w-4" />
        </GhostButton>
      </div>

      <ErrorNote error={list.error} />
      {list.isPending ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="glass h-16 animate-pulse rounded-xl" />
          ))}
        </div>
      ) : docs.length === 0 ? (
        <EmptyState
          title={text ? "No loaded document matches" : "No documents yet"}
        >
          {!text && (
            <Link to="/extract" className="underline underline-offset-4">
              Upload your first document
            </Link>
          )}
        </EmptyState>
      ) : (
        <div className="relative glass overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-border text-left font-mono text-xs uppercase tracking-widest text-muted-foreground">
                <th className="px-4 py-3">File</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Pages</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Uploaded</th>
                <th className="px-4 py-3">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {docs.map((d) => (
                <tr
                  key={d.id}
                  className="border-b border-border/50 last:border-0 hover:bg-foreground/5"
                >
                  <td className="px-4 py-3">
                    <Link
                      to="/documents/$type/$id"
                      params={{ type, id: d.id }}
                      className="flex items-center gap-2 font-semibold hover:underline"
                    >
                      <FileText className="h-4 w-4 shrink-0 text-accent" />
                      <span className="max-w-xs truncate">{d.filename}</span>
                    </Link>
                    <span className="text-xs text-muted-foreground">
                      {formatBytes(d.size_bytes)}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={cn(
                        "rounded-full px-2.5 py-0.5 text-xs font-semibold",
                        statusClass(d.status),
                      )}
                      title={d.error?.message}
                    >
                      {STATUS_LABEL[d.status]}
                    </span>
                  </td>
                  <td className="px-4 py-3">{d.page_count}</td>
                  <td className="px-4 py-3 capitalize">{d.source}</td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {formatDate(d.created_at)}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-1">
                      <button
                        disabled={
                          busy === d.id ||
                          d.status === "queued" ||
                          d.status === "processing"
                        }
                        onClick={() => act(d, "extract")}
                        className="rounded-full px-3 py-1 text-xs font-semibold hover:bg-foreground/15 disabled:opacity-40"
                      >
                        {d.status === "uploaded" ? "Extract" : "Re-extract"}
                      </button>
                      <button
                        disabled={busy === d.id}
                        onClick={() => act(d, "delete")}
                        aria-label={`Delete ${d.filename}`}
                        className="grid h-7 w-7 place-items-center rounded-full hover:bg-destructive disabled:opacity-40"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {list.hasNextPage && (
        <div className="mt-6 text-center">
          <GhostButton
            disabled={list.isFetchingNextPage}
            onClick={() => list.fetchNextPage()}
          >
            {list.isFetchingNextPage ? "Loading…" : "Load more"}
          </GhostButton>
        </div>
      )}
      <p className="mt-4 text-xs text-muted-foreground">
        The file-name filter searches the documents loaded on this page; the API
        has no server-side search.
      </p>
    </AppShell>
  );
}
