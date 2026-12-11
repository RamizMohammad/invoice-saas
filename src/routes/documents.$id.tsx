import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowLeft,
  Download,
  Loader2,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Bear } from "@/components/bear/Bear";
import { AppShell, USAGE_KEY, useSession } from "@/components/brand/AppShell";
import { FieldsEditor, LineItemsTable } from "@/components/brand/Review";
import { GhostButton, GlassCard, StatusBadge } from "@/components/brand/ui";
import {
  api,
  errorMessage,
  isDone,
  saveBlob,
  type CorrectionBody,
  type ExportFormat,
} from "@/lib/api";
import {
  formatBytes,
  formatDate,
  headline,
  REVIEW_THRESHOLD,
} from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/documents/$id")({
  head: () => ({ meta: [{ title: "Review · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <DocumentPage />
    </AppShell>
  ),
});

function DocumentPage() {
  const { id } = Route.useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { isAdmin } = useSession();
  const types = useDocTypes();
  const [filter, setFilter] = useState<"review" | "all">("review");
  const [exporting, setExporting] = useState<ExportFormat | null>(null);
  const key = ["extraction", id];

  const q = useQuery({
    queryKey: key,
    queryFn: () => api.extractions.get(id),
    refetchInterval: (query) =>
      query.state.data && !isDone(query.state.data.status) ? 2000 : false,
  });

  const e = q.data;
  const result = e?.result ?? null;
  const type = e ? types.byName(e.doc_type) : undefined;

  const correct = async (body: Omit<CorrectionBody, "revision">) => {
    if (!result) return;
    try {
      const updated = await api.extractions.correct(id, {
        ...body,
        revision: result.revision,
      });
      queryClient.setQueryData(key, updated);
      queryClient.invalidateQueries({ queryKey: ["extractions"] });
    } catch (err) {
      queryClient.invalidateQueries({ queryKey: key });
      throw err;
    }
  };

  const download = async (format: ExportFormat) => {
    setExporting(format);
    try {
      const { blob, filename } = await api.extractions.export(id, format);
      saveBlob(blob, filename);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setExporting(null);
    }
  };

  const remove = async () => {
    try {
      await api.extractions.remove(id);
      queryClient.invalidateQueries({ queryKey: ["extractions"] });
      queryClient.invalidateQueries({ queryKey: USAGE_KEY });
      toast.success("Deleted. The bear shredded it.");
      navigate({ to: "/documents" });
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  if (q.isLoading)
    return (
      <div className="grid place-items-center py-32">
        <Loader2 className="h-6 w-6 animate-spin text-accent" />
      </div>
    );
  if (!e)
    return (
      <div className="flex flex-col items-center py-24 text-center">
        <Bear
          pose="review"
          say="Can't find that one."
          bubble="right"
          className="w-40"
        />
        <p className="mt-6 text-muted-foreground">
          {q.error ? errorMessage(q.error) : "Not found."}
        </p>
        <Link to="/documents" className="mt-4 text-accent hover:underline">
          Back to documents
        </Link>
      </div>
    );

  const low = result
    ? Object.values(result.fields).filter(
        (f) => f.value !== null && f.confidence < REVIEW_THRESHOLD,
      ).length +
      result.line_items.reduce(
        (n, row) =>
          n +
          Object.values(row).filter(
            (c) => c.value !== null && c.confidence < REVIEW_THRESHOLD,
          ).length,
        0,
      )
    : 0;

  // Same rule as FieldsEditor's "review" filter: empty fields are listed too, so they can be filled in.
  const toCheck = result
    ? [
        ...new Set([...(type?.fields ?? []), ...Object.keys(result.fields)]),
      ].filter((p) => (result.fields[p]?.confidence ?? 0) < REVIEW_THRESHOLD)
        .length
    : 0;

  const bear = !isDone(e.status)
    ? { pose: "scan" as const, say: ["Reading every page…", "Almost there…"] }
    : e.status === "failed"
      ? {
          pose: "review" as const,
          say: e.error?.message ?? "I couldn't read this one.",
        }
      : result?.reviewed
        ? { pose: "done" as const, say: "Reviewed and ready to export!" }
        : low
          ? {
              pose: "review" as const,
              say: `${low} value${low === 1 ? "" : "s"} I'm not sure about.`,
            }
          : { pose: "done" as const, say: "Everything looks right to me." };

  return (
    <>
      <Link
        to="/documents"
        className="mb-6 inline-flex items-center gap-2 text-sm text-muted-foreground transition hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" /> Documents
      </Link>

      <div className="mb-8 grid items-center gap-6 md:grid-cols-[1fr_10rem]">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={e.status} reviewed={result?.reviewed} />
            <span className="text-sm text-muted-foreground">
              {type?.label ?? e.doc_type}
            </span>
          </div>
          <h1 className="mt-3 break-all font-display text-3xl font-semibold md:text-4xl">
            {headline(result?.fields) ?? e.file.filename}
          </h1>
          <p className="mt-2 text-sm text-muted-foreground">
            {e.file.filename} · {e.file.page_count} page
            {e.file.page_count === 1 ? "" : "s"} ·{" "}
            {formatBytes(e.file.size_bytes)} · added {formatDate(e.created_at)}
            {result?.engine && (
              <>
                {" "}
                · read by{" "}
                <span className="font-mono text-accent">{result.engine}</span>
              </>
            )}
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            {(["xlsx", "csv", "json"] as const).map((f) => (
              <GhostButton
                key={f}
                onClick={() => download(f)}
                disabled={!result || !!exporting}
                className="px-4 py-2"
              >
                {exporting === f ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Download className="h-4 w-4" />
                )}
                {f.toUpperCase()}
              </GhostButton>
            ))}
            {isAdmin && (
              <>
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <GhostButton className="px-4 py-2 text-[oklch(0.85_0.1_20)] hover:bg-destructive/20">
                      <Trash2 className="h-4 w-4" /> Delete
                    </GhostButton>
                  </AlertDialogTrigger>
                  <AlertDialogContent className="border-white/10 bg-popover">
                    <AlertDialogHeader>
                      <AlertDialogTitle>Delete this document?</AlertDialogTitle>
                      <AlertDialogDescription>
                        The file and its extracted data are removed for good.
                        This month's usage stays as it is.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Keep it</AlertDialogCancel>
                      <AlertDialogAction
                        onClick={remove}
                        className="bg-destructive text-destructive-foreground"
                      >
                        Delete
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </>
            )}
          </div>
        </div>
        <Bear
          pose={bear.pose}
          say={bear.say}
          bubble="left"
          glow={false}
          className="mx-auto hidden w-40 md:block"
        />
      </div>

      {e.status === "failed" && (
        <GlassCard className="mb-6 flex items-start gap-4 border-destructive/40">
          <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-[oklch(0.85_0.1_20)]" />
          <div>
            <p className="font-semibold">
              {e.error?.message ?? "Extraction failed"}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              Code <span className="font-mono">{e.error?.code}</span>. Upload
              the file again to retry; a clearer scan usually helps.
            </p>
          </div>
        </GlassCard>
      )}

      {!isDone(e.status) && (
        <GlassCard className="flex items-center gap-4">
          <Loader2 className="h-5 w-5 animate-spin text-accent" />
          <p>
            The bear is reading this document. This page updates on its own.
          </p>
        </GlassCard>
      )}

      {result && (
        <div className="space-y-8">
          {result.warnings.length > 0 && (
            <GlassCard className="border-gold/30 bg-gold/[0.05]">
              <p className="font-semibold text-gold">Heads up</p>
              <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
                {result.warnings.map((w) => (
                  <li key={w.code + w.message}>{w.message}</li>
                ))}
              </ul>
            </GlassCard>
          )}

          <GlassCard>
            <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">Fields</h2>
              <div className="flex rounded-full border border-white/10 bg-white/[0.04] p-1 text-sm">
                {(["review", "all"] as const).map((f) => (
                  <button
                    key={f}
                    onClick={() => setFilter(f)}
                    className={cn(
                      "rounded-full px-4 py-1.5 font-medium transition",
                      filter === f
                        ? "bg-secondary text-secondary-foreground"
                        : "text-muted-foreground",
                    )}
                  >
                    {f === "review" ? `To check (${toCheck})` : "All fields"}
                  </button>
                ))}
              </div>
            </div>
            <FieldsEditor
              data={result}
              paths={type?.fields ?? []}
              threshold={REVIEW_THRESHOLD}
              filter={filter}
              onCorrect={correct}
            />
          </GlassCard>

          <GlassCard>
            <LineItemsTable
              data={result}
              columns={type?.line_item_fields ?? []}
              threshold={REVIEW_THRESHOLD}
              onCorrect={correct}
              title={
                e.doc_type === "bank_statement"
                  ? "Transactions"
                  : e.doc_type === "payment_advice"
                    ? "Settled invoices"
                    : "Line items"
              }
            />
          </GlassCard>
        </div>
      )}
    </>
  );
}
