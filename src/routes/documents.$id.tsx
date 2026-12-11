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
import { Button, buttonClass, Meta, StatusBadge } from "@/components/brand/ui";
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
  inr,
  REVIEW_THRESHOLD,
} from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/documents/$id")({
  head: () => ({ meta: [{ title: "Invoice · Bear Docs" }] }),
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
      toast.success("Invoice deleted");
      navigate({ to: "/documents" });
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  if (q.isLoading)
    return (
      <div className="space-y-4">
        <div className="h-4 w-24 animate-pulse rounded bg-rule" />
        <div className="h-9 w-72 animate-pulse rounded bg-rule" />
        <div className="h-28 animate-pulse rounded-[10px] bg-sheet" />
      </div>
    );
  if (!e)
    return (
      <div className="flex flex-col items-center py-24 text-center">
        <Bear pose="review" bubble="none" glow={false} className="w-32" />
        <h1 className="mt-6 text-xl font-semibold">This document isn't here</h1>
        <p className="mt-1.5 max-w-sm text-sm text-pencil">
          {q.error
            ? errorMessage(q.error)
            : "It may have been deleted, or the link is wrong."}
        </p>
        <Link
          to="/documents"
          className={buttonClass("secondary", "md", "mt-6")}
        >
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

  const value = (path: string) => {
    const v = result?.fields[path]?.value;
    return v === null || v === undefined || v === "" ? null : v;
  };
  const total = value("invoice.invoice_total");
  const working = !isDone(e.status);

  const verdict = working
    ? {
        pose: "scan" as const,
        title: "Reading the invoice",
        body: "This page updates on its own when the values are in.",
      }
    : e.status === "failed"
      ? {
          pose: "review" as const,
          title: "Couldn't read this file",
          body:
            e.error?.message ??
            "Upload it again, ideally a sharper scan or the original PDF.",
        }
      : result?.reviewed
        ? {
            pose: "done" as const,
            title: "Reviewed",
            body: "Someone on your team has checked these values. Ready to export.",
          }
        : low
          ? {
              pose: "review" as const,
              title: `${low} value${low === 1 ? "" : "s"} to check`,
              body: "Highlighted values read below the confidence line. Fix them in place, or leave them if they're right.",
            }
          : {
              pose: "done" as const,
              title: "Everything read clearly",
              body: "Every value is above the confidence line. Export when ready.",
            };

  return (
    <>
      <Link
        to="/documents"
        className="inline-flex items-center gap-1.5 text-[13px] text-pencil transition-colors hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Documents
      </Link>

      <div className="mt-3 flex flex-wrap items-start justify-between gap-x-8 gap-y-4 border-b border-rule pb-6">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="break-all text-[28px] font-semibold leading-tight tracking-[-0.015em] md:text-[32px]">
              {headline(result?.fields) ?? e.file.filename}
            </h1>
            <StatusBadge status={e.status} reviewed={result?.reviewed} />
          </div>
          <p className="mt-1.5 text-[13px] text-pencil">
            {e.file.filename}, {e.file.page_count} page
            {e.file.page_count === 1 ? "" : "s"},{" "}
            {formatBytes(e.file.size_bytes)}. Added {formatDate(e.created_at)}.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex overflow-hidden rounded-md border border-rule-strong bg-sheet shadow-control"
            role="group"
            aria-label="Export"
          >
            <span className="flex items-center gap-1.5 border-r border-rule px-3 text-[13px] text-pencil">
              <Download className="h-3.5 w-3.5" /> Export
            </span>
            {(["xlsx", "csv", "json"] as const).map((f) => (
              <button
                key={f}
                onClick={() => download(f)}
                disabled={!result || !!exporting}
                className="inline-flex h-9 items-center gap-1.5 border-r border-rule px-3 text-[13px] font-medium text-ink transition-colors last:border-0 hover:bg-ledger disabled:opacity-45"
              >
                {exporting === f && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                )}
                {f === "xlsx" ? "Excel" : f.toUpperCase()}
              </button>
            ))}
          </div>
          {isAdmin && (
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button
                  variant="quiet"
                  size="md"
                  className="text-stamp hover:bg-stamp-wash hover:text-stamp"
                >
                  <Trash2 /> Delete
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Delete this invoice?</AlertDialogTitle>
                  <AlertDialogDescription>
                    The file and every value read from it are removed for good.
                    This month's usage doesn't change.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Keep it</AlertDialogCancel>
                  <AlertDialogAction
                    onClick={remove}
                    className={buttonClass("danger")}
                  >
                    Delete invoice
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          )}
        </div>
      </div>

      {result && (
        <dl className="sheet mt-6 grid grid-cols-2 divide-rule rounded-[10px] md:grid-cols-4 md:divide-x max-md:[&>*:nth-child(-n+2)]:border-b max-md:[&>*]:border-rule max-md:[&>*:nth-child(odd)]:border-r">
          {[
            ["Supplier", value("supplier.name"), value("supplier.gstin")],
            ["Buyer", value("buyer.name"), value("buyer.gstin")],
            [
              "Invoice date",
              value("invoice.invoice_date"),
              value("is_e_invoice") ? "E-invoice" : null,
            ],
            ["Total", typeof total === "number" ? inr(total) : total, null],
          ].map(([label, v, sub]) => (
            <div key={String(label)} className="min-w-0 px-5 py-4">
              <dt className="text-[12.5px] text-pencil">{String(label)}</dt>
              <dd
                className={cn(
                  "mt-1 truncate text-[15px] font-medium text-ink",
                  label === "Total" && "tabular font-mono text-[17px]",
                  v === null && "font-normal italic text-pencil/70",
                )}
              >
                {v === null ? "Not found" : String(v)}
              </dd>
              {sub !== null && (
                <dd className="mt-0.5 truncate font-mono text-[12px] text-pencil">
                  {String(sub)}
                </dd>
              )}
            </div>
          ))}
        </dl>
      )}

      <div className="mt-8 grid grid-cols-1 gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-10">
          {working && (
            <div className="sheet flex items-center gap-4 rounded-[10px] px-6 py-5">
              <Loader2 className="h-5 w-5 animate-spin text-plum" />
              <p className="text-[14px]">
                Reading the invoice. Values appear here as soon as they're in.
              </p>
            </div>
          )}
          {e.status === "failed" && (
            <div className="flex items-start gap-4 rounded-[10px] border border-stamp/30 bg-stamp-wash px-6 py-5">
              <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-stamp" />
              <div>
                <p className="font-medium text-ink">
                  {e.error?.message ?? "This file couldn't be read"}
                </p>
                <p className="mt-1 text-[13px] text-pencil">
                  Error code <span className="font-mono">{e.error?.code}</span>.
                  Upload the file again to retry. The original PDF or a sharper
                  scan usually works.
                </p>
              </div>
            </div>
          )}

          {result && (
            <section>
              <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 className="text-[15px] font-semibold">Values</h2>
                  <p className="mt-0.5 text-[13px] text-pencil">
                    Click any value to correct it. Changes save when you leave
                    the field.
                  </p>
                </div>
                <div
                  className="inline-flex rounded-md border border-rule-strong bg-sheet p-0.5 text-[13px]"
                  role="tablist"
                >
                  {(["review", "all"] as const).map((f) => (
                    <button
                      key={f}
                      role="tab"
                      aria-selected={filter === f}
                      onClick={() => setFilter(f)}
                      className={cn(
                        "rounded-[4px] px-3 py-1.5 font-medium transition-colors",
                        filter === f
                          ? "bg-ink text-white"
                          : "text-pencil hover:text-ink",
                      )}
                    >
                      {f === "review" ? (
                        <>
                          To check{" "}
                          <span className="tabular opacity-70">{toCheck}</span>
                        </>
                      ) : (
                        "All values"
                      )}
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
            </section>
          )}

          {result && (
            <LineItemsTable
              data={result}
              columns={type?.line_item_fields ?? []}
              threshold={REVIEW_THRESHOLD}
              onCorrect={correct}
              title="Line items"
            />
          )}
        </div>

        <aside className="min-w-0 space-y-6 max-xl:order-first xl:sticky xl:top-8 xl:self-start">
          <div className="sheet rounded-[10px] px-5 pb-5 pt-4">
            <div className="flex items-start gap-3">
              <Bear
                pose={verdict.pose}
                bubble="none"
                glow={false}
                className="-mb-2 -ml-1 w-16 shrink-0"
              />
              <div className="pt-2">
                <p className="text-[14px] font-semibold">{verdict.title}</p>
                <p className="mt-1 text-[13px] leading-snug text-pencil">
                  {verdict.body}
                </p>
              </div>
            </div>
          </div>

          {result && result.warnings.length > 0 && (
            <section>
              <h2 className="text-[13px] font-semibold">
                Check results{" "}
                <span className="font-normal text-pencil">
                  {result.warnings.length} flagged
                </span>
              </h2>
              <ul className="mt-2 divide-y divide-rule rounded-[10px] border border-rule bg-sheet">
                {result.warnings.map((w) => (
                  <li key={w.code + w.message} className="flex gap-3 px-4 py-3">
                    <span
                      className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-highlight ring-2 ring-highlight-wash"
                      aria-hidden
                    />
                    <span className="text-[13px] leading-snug text-ink">
                      {w.message}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <h2 className="text-[13px] font-semibold">File</h2>
            <div className="mt-2 rounded-[10px] border border-rule bg-sheet px-4 py-1">
              <Meta label="Name">{e.file.filename}</Meta>
              <Meta label="Pages">{e.file.page_count}</Meta>
              <Meta label="Size">{formatBytes(e.file.size_bytes)}</Meta>
              {result?.engine && (
                <Meta label="Read by">
                  <span className="font-mono text-[12.5px]">
                    {result.engine}
                  </span>
                </Meta>
              )}
              {result && <Meta label="Revision">{result.revision}</Meta>}
            </div>
          </section>
        </aside>
      </div>
    </>
  );
}
