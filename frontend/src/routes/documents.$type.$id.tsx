import {
  createFileRoute,
  Link,
  notFound,
  useNavigate,
} from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowLeft, Download, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AppShell,
  ErrorNote,
  PageHeader,
  selectClass,
} from "@/components/fieldiq/AppShell";
import { FieldsEditor, LineItemsTable } from "@/components/fieldiq/Review";
import { GhostButton, GlassCard } from "@/components/fieldiq/ui";
import {
  api,
  errorMessage,
  saveBlob,
  type DocTypePath,
  type ExportFormat,
  type LineItemChange,
} from "@/lib/api";
import {
  STATUS_LABEL,
  display,
  formatBytes,
  formatDate,
  humanize,
  isDocTypePath,
  statusClass,
} from "@/lib/fields";
import { useDocTypes, useTemplates } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/documents/$type/$id")({
  params: {
    parse: (p) => {
      if (!isDocTypePath(p.type)) throw notFound();
      return { type: p.type as DocTypePath, id: p.id };
    },
    stringify: (p) => ({ type: p.type, id: p.id }),
  },
  head: () => ({
    meta: [
      { title: "Document — FieldIQ" },
      { name: "description", content: "Review and correct extracted fields." },
    ],
  }),
  component: DocumentDetail,
});

const RUNNING = ["queued", "processing"];

function DocumentDetail() {
  const { type, id } = Route.useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const docs = api.documents(type);
  const docTypes = useDocTypes();
  const spec = docTypes.bySlug(type);
  const [filter, setFilter] = useState<"all" | "review">("all");
  const [templateId, setTemplateId] = useState("");
  const [busy, setBusy] = useState(false);

  const doc = useQuery({
    queryKey: ["document", type, id],
    queryFn: () => docs.get(id),
    refetchInterval: (q) =>
      q.state.data && RUNNING.includes(q.state.data.status) ? 2000 : false,
  });
  const extracted =
    doc.data?.status === "extracted" || doc.data?.status === "reviewed";
  const fields = useQuery({
    queryKey: ["fields", type, id, doc.data?.latest_extraction_id],
    queryFn: () => docs.fields(id),
    enabled: extracted,
  });
  const templates = useTemplates(spec?.name);
  const template =
    templates.data?.items.find((t) => t.id === doc.data?.template_id) ??
    templates.data?.items.find((t) => t.is_default);
  const threshold = template?.review_threshold ?? 0.8;
  const labels = template?.labels ?? {};

  const onCorrect = async (body: {
    fields?: Record<string, unknown>;
    line_items?: LineItemChange[];
  }) => {
    if (!fields.data) return;
    const next = await docs.correct(id, {
      ...body,
      revision: fields.data.revision,
    });
    queryClient.setQueryData(
      ["fields", type, id, doc.data?.latest_extraction_id],
      next,
    );
    queryClient.invalidateQueries({ queryKey: ["document", type, id] });
  };

  const reextract = async () => {
    setBusy(true);
    try {
      const r = await docs.extract(id, templateId || undefined);
      toast.success(r.already_queued ? "Already queued" : "Extraction queued");
      await queryClient.invalidateQueries({ queryKey: ["document", type, id] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (
      !doc.data ||
      !window.confirm(
        `Delete “${doc.data.filename}” and its extraction results?`,
      )
    )
      return;
    try {
      await docs.remove(id);
      toast.success("Document deleted");
      navigate({ to: "/documents", search: { type } });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const exportAs = async (format: ExportFormat) => {
    try {
      const { blob, filename } = await docs.export(id, format);
      const base = doc.data?.filename.replace(/\.[^.]+$/, "") ?? filename;
      saveBlob(blob, `${base}.${format}`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const d = doc.data;
  const f = fields.data;
  return (
    <AppShell>
      <Link
        to="/documents"
        search={{ type }}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" /> Documents
      </Link>
      <ErrorNote error={doc.error} />
      {d && (
        <>
          <PageHeader
            title={d.filename}
            description={
              <>
                {spec?.label ?? humanize(d.doc_type)} · {d.page_count} page
                {d.page_count === 1 ? "" : "s"} · {formatBytes(d.size_bytes)} ·
                uploaded {formatDate(d.created_at)} via {d.source}
              </>
            }
            actions={
              <>
                {(["csv", "xlsx", "json"] as const).map((fmt) => (
                  <GhostButton
                    key={fmt}
                    className="py-2"
                    disabled={!f}
                    onClick={() => exportAs(fmt)}
                  >
                    <Download className="h-4 w-4" />{" "}
                    {fmt === "xlsx" ? "Excel" : fmt.toUpperCase()}
                  </GhostButton>
                ))}
                <GhostButton
                  className="py-2"
                  onClick={remove}
                  aria-label="Delete document"
                >
                  <Trash2 className="h-4 w-4" />
                </GhostButton>
              </>
            }
          />

          <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
            <div className="min-w-0 space-y-6 lg:order-first">
              {d.status === "failed" && d.error && (
                <p
                  role="alert"
                  className="rounded-xl bg-destructive px-4 py-3 text-sm text-destructive-foreground"
                >
                  {d.error.message}{" "}
                  <span className="opacity-80">({d.error.code})</span>
                </p>
              )}
              {RUNNING.includes(d.status) && (
                <GlassCard className="hover:translate-y-0">
                  <p className="flex items-center gap-2">
                    <RefreshCw className="h-4 w-4 animate-spin" />{" "}
                    {STATUS_LABEL[d.status]}… this page updates on its own.
                  </p>
                </GlassCard>
              )}
              {d.status === "uploaded" && (
                <GlassCard className="hover:translate-y-0">
                  <p>Not extracted yet. Start an extraction from the panel.</p>
                </GlassCard>
              )}
              <ErrorNote error={fields.error} />
              {f && (
                <>
                  {f.warnings.map((w) => (
                    <p
                      key={w.code + w.message}
                      className="rounded-xl bg-gold px-4 py-2 text-sm text-primary"
                    >
                      {w.message}
                    </p>
                  ))}
                  <GlassCard className="hover:translate-y-0">
                    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
                      <h2 className="text-xl font-semibold">Fields</h2>
                      <div className="flex gap-1 rounded-full bg-foreground/10 p-1 text-sm">
                        {(["all", "review"] as const).map((v) => (
                          <button
                            key={v}
                            aria-pressed={filter === v}
                            onClick={() => setFilter(v)}
                            className={cn(
                              "rounded-full px-3 py-1",
                              filter === v
                                ? "bg-secondary font-semibold text-secondary-foreground"
                                : "text-muted-foreground",
                            )}
                          >
                            {v === "all" ? "All fields" : "Needs review"}
                          </button>
                        ))}
                      </div>
                    </div>
                    <FieldsEditor
                      data={f}
                      paths={spec?.fields ?? Object.keys(f.fields)}
                      labels={labels}
                      threshold={threshold}
                      onCorrect={onCorrect}
                      filter={filter}
                    />
                  </GlassCard>
                  <GlassCard className="hover:translate-y-0">
                    <LineItemsTable
                      data={f}
                      columns={spec?.line_item_fields ?? []}
                      labels={labels}
                      threshold={threshold}
                      onCorrect={onCorrect}
                      title={
                        spec ? humanize(spec.line_items_key) : "Line items"
                      }
                    />
                  </GlassCard>
                </>
              )}
            </div>

            <aside className="space-y-4">
              <GlassCard className="hover:translate-y-0">
                <p className="mb-3 font-semibold">Status</p>
                <span
                  className={cn(
                    "rounded-full px-2.5 py-0.5 text-xs font-semibold",
                    statusClass(d.status),
                  )}
                >
                  {STATUS_LABEL[d.status]}
                </span>
                {f && (
                  <dl className="mt-4 space-y-2 text-sm">
                    <Row k="Result" v={humanize(f.status.toLowerCase())} />
                    <Row
                      k="Engine"
                      v={
                        [f.engine, f.model_version]
                          .filter(Boolean)
                          .join(" · ") || "—"
                      }
                    />
                    <Row k="Extracted" v={formatDate(f.extracted_at)} />
                    <Row k="Revision" v={String(f.revision)} />
                    {template && <Row k="Template" v={template.name} />}
                  </dl>
                )}
              </GlassCard>
              <GlassCard className="hover:translate-y-0">
                <p className="mb-3 font-semibold">
                  {d.status === "uploaded" ? "Extract" : "Re-extract"}
                </p>
                <select
                  aria-label="Template"
                  value={templateId}
                  onChange={(e) => setTemplateId(e.target.value)}
                  className={cn(selectClass, "w-full")}
                >
                  <option value="">Default template</option>
                  {templates.data?.items.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                      {t.is_default ? " (default)" : ""}
                    </option>
                  ))}
                </select>
                <GhostButton
                  className="mt-3 w-full py-2"
                  disabled={busy || RUNNING.includes(d.status)}
                  onClick={reextract}
                >
                  <RefreshCw className="h-4 w-4" />{" "}
                  {d.status === "uploaded" ? "Extract" : "Run again"}
                </GhostButton>
                <p className="mt-2 text-xs text-muted-foreground">
                  A new run counts as one request against your plan.
                </p>
              </GlassCard>
              {f && f.corrections.length > 0 && (
                <GlassCard className="hover:translate-y-0">
                  <p className="mb-3 font-semibold">Corrections</p>
                  <ol className="max-h-96 space-y-3 overflow-y-auto text-xs">
                    {[...f.corrections].reverse().map((c, i) => (
                      <li key={i}>
                        <p className="text-muted-foreground">
                          {formatDate(c.at)}
                        </p>
                        {c.changes.map((ch, j) => (
                          <p key={j} className="break-all font-mono">
                            {String(ch["path"])}: {display(ch["old"]) || "∅"} →{" "}
                            {display(ch["new"]) || "∅"}
                          </p>
                        ))}
                      </li>
                    ))}
                  </ol>
                </GlassCard>
              )}
              <p className="px-2 text-xs text-muted-foreground">
                The original file can't be previewed here: the API has no
                download route for stored files.
              </p>
            </aside>
          </div>
        </>
      )}
      {doc.isPending && (
        <div className="glass h-40 animate-pulse rounded-2xl" />
      )}
    </AppShell>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{k}</dt>
      <dd className="text-right">{v}</dd>
    </div>
  );
}
