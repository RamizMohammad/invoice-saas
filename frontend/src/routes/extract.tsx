import { createFileRoute, Link } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  Copy,
  Download,
  FileText,
  Plus,
  Save,
  UploadCloud,
  X,
} from "lucide-react";
import { toast } from "sonner";
import {
  AppShell,
  ME_KEY,
  selectClass,
  useSession,
} from "@/components/fieldiq/AppShell";
import {
  ConfidencePill,
  EditableValue,
  LineItemsTable,
} from "@/components/fieldiq/Review";
import { TemplateDialog } from "@/components/fieldiq/TemplateDialog";
import {
  GhostButton,
  GlassCard,
  GradientButton,
} from "@/components/fieldiq/ui";
import { FIELD_GROUPS, type FieldDef } from "@/lib/invoice";
import {
  api,
  errorMessage,
  saveBlob,
  slugOf,
  uploadAndExtract,
  type DocTypePath,
  type DocumentInfo,
  type DocumentStatus,
  type ExportFormat,
  type ExtractionFields,
  type FieldValue,
  type LineItemChange,
} from "@/lib/api";
import { coerce, groupFields, humanize, isDocTypePath } from "@/lib/fields";
import { useDocTypes, useTemplates } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { Mascot } from "@/components/fieldiq/Mascot";
import mascotUpload from "@/assets/mascot-upload.png";
import mascotReview from "@/assets/mascot-review.png";
import mascotComplete from "@/assets/mascot-complete.png";
import mascotScanner from "@/assets/mascot-scanner.png";

export const Route = createFileRoute("/extract")({
  validateSearch: (s: Record<string, unknown>): { type?: DocTypePath } =>
    isDocTypePath(s["type"]) ? { type: s["type"] } : {},
  head: () => ({
    meta: [
      { title: "New Extraction — FieldIQ" },
      {
        name: "description",
        content:
          "Upload an invoice, bank statement or payment advice, choose your fields and get structured data in seconds.",
      },
      { property: "og:title", content: "New Extraction — FieldIQ" },
      {
        property: "og:description",
        content: "Upload, select fields, export JSON, CSV or Excel.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: Extract,
});

type FileRun = {
  file: File;
  status: DocumentStatus | "uploading" | "error";
  document?: DocumentInfo;
  fields?: ExtractionFields | null;
  error?: string;
};
const STATUS_TEXT: Record<FileRun["status"], string> = {
  uploading: "Uploading…",
  uploaded: "Uploaded",
  queued: "Queued…",
  processing: "Extracting…",
  extracted: "Done",
  reviewed: "Reviewed",
  failed: "Failed",
  error: "Error",
};
const ACCEPT: Record<DocTypePath, string> = {
  invoices: ".pdf,image/*",
  bankdoc: ".pdf,image/*,.xlsx,.csv",
  "payment-advices": ".pdf,image/*,.xlsx,.csv",
};
const LINE_ITEMS = "__line_items__";

/** A custom field matches a backend path, or its last segment, ignoring case and punctuation. */
function findPath(
  fields: Record<string, FieldValue>,
  all: string[],
  key: string,
): string | undefined {
  const candidates = [...new Set([...all, ...Object.keys(fields)])];
  if (candidates.includes(key)) return key;
  const norm = (x: string) => x.toLowerCase().replace(/[^a-z0-9]/g, "");
  const want = norm(key);
  return candidates.find(
    (p) => norm(p) === want || norm(p.split(".").at(-1) ?? "") === want,
  );
}

function Extract() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const type: DocTypePath = search.type ?? "invoices";
  const docTypes = useDocTypes();
  const spec = docTypes.bySlug(type);
  const templates = useTemplates(spec?.name);
  const queryClient = useQueryClient();
  const { isAdmin } = useSession();

  // Field picker: the curated invoice groups, or the type's own fields grouped by section.
  const groups: [string, FieldDef[]][] = useMemo(() => {
    if (type === "invoices")
      return Object.entries(FIELD_GROUPS).map(([g, fs]) => [
        g,
        fs.map((f) => (f.key === "line_items" ? { ...f, key: LINE_ITEMS } : f)),
      ]);
    if (!spec) return [];
    return [
      ...groupFields(spec.fields).map(([g, ps]): [string, FieldDef[]] => [
        g,
        ps.map((p) => ({ key: p, label: humanize(p), group: g })),
      ]),
      [
        humanize(spec.line_items_key),
        [
          {
            key: LINE_ITEMS,
            label: humanize(spec.line_items_key),
            group: "Rows",
          },
        ],
      ],
    ];
  }, [type, spec]);
  const allDefs = groups.flatMap(([, fs]) => fs);
  const label = (k: string) => allDefs.find((f) => f.key === k)?.label ?? k;

  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [custom, setCustom] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(false);
  const [runs, setRuns] = useState<FileRun[] | null>(null);
  const [current, setCurrent] = useState(0);

  // Reset the picker when the document type changes.
  useEffect(() => {
    setSelected(
      type === "invoices"
        ? [
            "invoice.invoice_number",
            "invoice.invoice_date",
            "supplier.name",
            "invoice.invoice_total",
          ]
        : (spec?.fields.slice(0, 4) ?? []),
    );
    setTemplateId("");
    setRuns(null);
  }, [type, spec]);

  const run0 = runs?.[current];
  const step = runs && !loading ? 3 : files.length ? 2 : 1;
  const toggle = (k: string) =>
    setSelected((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const addCustom = () => {
    const k = custom.trim();
    if (k && !selected.includes(k)) setSelected([...selected, k]);
    setCustom("");
  };
  const patchRun = (i: number, patch: Partial<FileRun>) =>
    setRuns((rs) => rs && rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  const run = async () => {
    if (!files.length) return;
    setLoading(true);
    setCurrent(0);
    const batch = files.map<FileRun>((file) => ({ file, status: "uploading" }));
    setRuns(batch);
    // One file at a time: each run counts against the plan's quota.
    for (const [i, { file }] of batch.entries()) {
      try {
        const { document, fields } = await uploadAndExtract(file, {
          type,
          ...(templateId ? { templateId } : {}),
          onStatus: (status) => patchRun(i, { status }),
        });
        patchRun(i, {
          status: document.status,
          document,
          fields,
          ...(document.error ? { error: document.error.message } : {}),
        });
        if (document.error)
          toast.error(`${file.name}: ${document.error.message}`);
      } catch (e) {
        patchRun(i, { status: "error", error: errorMessage(e) });
        toast.error(`${file.name}: ${errorMessage(e)}`);
      }
    }
    setLoading(false);
    queryClient.invalidateQueries({ queryKey: ME_KEY });
    queryClient.invalidateQueries({ queryKey: ["documents", type] });
  };

  /** Corrections go back as PATCH /fields; a rejected value throws, and the input rolls back. */
  const correct = async (body: {
    fields?: Record<string, unknown>;
    line_items?: LineItemChange[];
  }) => {
    const r = run0;
    if (!r?.document || !r.fields) return;
    const fields = await api
      .documents(type)
      .correct(r.document.id, { ...body, revision: r.fields.revision });
    patchRun(current, { fields });
  };

  const exportAs = async (format: ExportFormat) => {
    if (!run0?.document) return;
    try {
      const { blob } = await api
        .documents(type)
        .export(run0.document.id, format);
      saveBlob(blob, `${run0.file.name.replace(/\.[^.]+$/, "")}.${format}`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const headerFields = selected.filter((k) => k !== LINE_ITEMS);
  const rows = run0?.fields
    ? headerFields.map((key) => {
        const path = findPath(run0.fields!.fields, spec?.fields ?? [], key);
        return {
          key,
          path,
          field: path ? run0.fields!.fields[path] : undefined,
        };
      })
    : null;
  const asJson = () =>
    JSON.stringify(
      Object.fromEntries(
        (rows ?? []).map((r) => [r.path ?? r.key, r.field?.value ?? null]),
      ),
      null,
      2,
    );

  const steps = (
    <ol className="hidden gap-6 text-sm md:flex">
      {["Upload", "Select fields", "Results"].map((s, i) => (
        <li
          key={s}
          className={cn(
            "flex items-center gap-2",
            step >= i + 1 ? "text-foreground" : "text-muted-foreground",
          )}
        >
          <span
            className={cn(
              "grid h-6 w-6 place-items-center rounded-full text-xs",
              step > i + 1
                ? "bg-accent text-accent-foreground"
                : step === i + 1
                  ? "bg-brand text-primary-foreground"
                  : "bg-secondary text-secondary-foreground",
            )}
          >
            {step > i + 1 ? <Check className="h-3 w-3" /> : i + 1}
          </span>
          {s}
        </li>
      ))}
    </ol>
  );

  return (
    <AppShell header={steps}>
      <h1 className="text-3xl font-bold md:text-4xl">New extraction</h1>

      <div
        className="glass mt-6 inline-flex flex-wrap gap-1 rounded-full p-1"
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
              disabled={loading}
              onClick={() => navigate({ search: { type: slug } })}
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

      <div className="mt-6 grid items-center gap-6 md:grid-cols-[1fr_220px]">
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            setFiles([...files, ...Array.from(e.dataTransfer.files)]);
          }}
          className={cn(
            "glass flex min-h-56 cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition",
            drag
              ? "border-accent glow-accent"
              : "border-primary/40 hover:border-primary",
          )}
        >
          <UploadCloud className="h-10 w-10 text-accent" />
          <p className="mt-4 font-semibold">
            Drop {spec ? spec.label.toLowerCase() + "s" : "documents"} here or
            click to browse
          </p>
          <p className="text-sm text-muted-foreground">
            {type === "invoices" ? "PDF or image" : "PDF, image, Excel or CSV"}{" "}
            · up to 30 MB · multiple files supported
          </p>
          <input
            type="file"
            multiple
            accept={ACCEPT[type]}
            className="sr-only"
            onChange={(e) =>
              setFiles([...files, ...Array.from(e.target.files ?? [])])
            }
          />
        </label>
        <div className="order-first hidden h-60 items-end justify-center md:order-last md:flex">
          <Mascot
            src={
              loading
                ? mascotScanner
                : run0?.fields
                  ? mascotComplete
                  : files.length
                    ? mascotReview
                    : mascotUpload
            }
            alt={
              loading
                ? "FieldIQ bear scanning your document"
                : run0?.fields
                  ? "FieldIQ bear celebrating completed results"
                  : files.length
                    ? "FieldIQ bear inspecting fields with a magnifying glass"
                    : "FieldIQ bear holding a stack of documents for upload"
            }
            motion={loading ? "sway" : "bob"}
            glow={false}
            fade={false}
            shadow
            className="w-48"
            imgClassName="h-60 object-contain"
          />
        </div>
      </div>
      {files.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {files.map((f, i) => (
            <span
              key={i}
              className="glass flex items-center gap-2 rounded-full px-3 py-1.5 text-sm"
            >
              <FileText className="h-4 w-4 text-accent" />
              {f.name}
              <button
                aria-label={`Remove ${f.name}`}
                disabled={loading}
                onClick={() => setFiles(files.filter((_, j) => j !== i))}
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </span>
          ))}
        </div>
      )}

      <GlassCard className="mt-8 hover:translate-y-0">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="text-xl font-semibold">
            Choose fields{" "}
            <span className="text-muted-foreground">({selected.length})</span>
          </h2>
          <GhostButton
            className="py-2"
            disabled={!spec || !isAdmin}
            title={
              isAdmin
                ? undefined
                : "Only owners and admins can create templates"
            }
            onClick={() => setSaving(true)}
          >
            <Save className="h-4 w-4" /> Save as template
          </GhostButton>
        </div>
        <div className="mt-6 grid gap-6 md:grid-cols-3">
          {groups.map(([g, fs]) => (
            <div key={g}>
              <p className="mb-2 font-mono text-xs uppercase tracking-widest text-muted-foreground">
                {g}
              </p>
              <div className="flex flex-wrap gap-2">
                {fs.map((f) => {
                  const on = selected.includes(f.key);
                  return (
                    <button
                      key={f.key}
                      aria-pressed={on}
                      onClick={() => toggle(f.key)}
                      className={cn(
                        "rounded-full border px-3 py-1.5 text-sm transition",
                        on
                          ? "border-primary bg-primary text-primary-foreground glow"
                          : "border-border text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {on && <Check className="mr-1 inline h-3 w-3" />}
                      {f.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
          <div>
            <p className="mb-2 font-mono text-xs uppercase tracking-widest text-gold">
              Custom
            </p>
            <div className="flex flex-wrap gap-2">
              {selected
                .filter((k) => !allDefs.some((f) => f.key === k))
                .map((k) => (
                  <button
                    key={k}
                    onClick={() => toggle(k)}
                    className="rounded-full border border-gold/50 bg-gold/10 px-3 py-1.5 text-sm"
                  >
                    {k} <X className="inline h-3 w-3" />
                  </button>
                ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addCustom();
              }}
              className="mt-2 flex gap-2"
            >
              <input
                value={custom}
                onChange={(e) => setCustom(e.target.value)}
                list="field-paths"
                placeholder={
                  type === "invoices" ? "e.g. supplier.pan" : "any field path"
                }
                aria-label="Custom field name"
                className="min-w-0 flex-1 rounded-full border border-input bg-transparent px-4 py-1.5 text-sm outline-none focus:border-ring"
              />
              <button
                aria-label="Add custom field"
                className="grid h-8 w-8 place-items-center rounded-full bg-secondary text-secondary-foreground"
              >
                <Plus className="h-4 w-4" />
              </button>
            </form>
            <datalist id="field-paths">
              {spec?.fields.map((p) => (
                <option key={p} value={p} />
              ))}
            </datalist>
          </div>
        </div>
        <div className="mt-8 flex flex-wrap items-center justify-end gap-4">
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            Template
            <select
              value={templateId}
              onChange={(e) => setTemplateId(e.target.value)}
              aria-label="Template"
              className={selectClass}
            >
              <option value="">
                {templates.data?.items.some((t) => t.is_default)
                  ? "Default template"
                  : "None"}
              </option>
              {templates.data?.items.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                  {t.is_default ? " (default)" : ""}
                </option>
              ))}
            </select>
          </label>
          {!files.length && (
            <span className="text-sm text-muted-foreground">
              Upload a file to start
            </span>
          )}
          <GradientButton
            disabled={loading || !selected.length || !files.length}
            onClick={run}
          >
            {loading ? "Extracting…" : "Extract fields"}
          </GradientButton>
        </div>
      </GlassCard>

      {runs && (
        <section className="mt-10 space-y-6">
          {runs.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {runs.map((r, i) => (
                <button
                  key={i}
                  onClick={() => setCurrent(i)}
                  className={cn(
                    "rounded-full border px-3 py-1.5 text-sm transition",
                    i === current
                      ? "border-transparent bg-secondary text-secondary-foreground"
                      : "border-border text-muted-foreground hover:text-foreground",
                  )}
                >
                  {r.file.name} · {STATUS_TEXT[r.status]}
                </button>
              ))}
            </div>
          )}
          <div className="grid gap-8 lg:grid-cols-2">
            <FilePreview
              file={run0?.file}
              scanning={
                !run0?.fields && !run0?.error && run0?.status !== "failed"
              }
            />
            <div>
              {run0?.error && (
                <p
                  role="alert"
                  className="mb-4 rounded-xl bg-destructive p-4 text-sm text-destructive-foreground"
                >
                  {run0.error}
                </p>
              )}
              {run0?.fields?.warnings.map((w) => (
                <p
                  key={w.code + w.message}
                  className="mb-2 rounded-xl bg-gold px-4 py-2 text-sm text-primary"
                >
                  {w.message}
                </p>
              ))}
              <div className="mb-4 flex flex-wrap gap-2">
                <GhostButton
                  className="py-2"
                  disabled={!rows}
                  onClick={() =>
                    navigator.clipboard.writeText(asJson()).then(
                      () => toast.success("JSON of the selected fields copied"),
                      () => toast.error("Copy failed"),
                    )
                  }
                >
                  <Copy className="h-4 w-4" /> Copy JSON
                </GhostButton>
                <GhostButton
                  className="py-2"
                  disabled={!rows}
                  onClick={() => exportAs("csv")}
                >
                  <Download className="h-4 w-4" /> CSV
                </GhostButton>
                <GhostButton
                  className="py-2"
                  disabled={!rows}
                  onClick={() => exportAs("xlsx")}
                >
                  <Download className="h-4 w-4" /> Excel
                </GhostButton>
                {run0?.document && (
                  <Link
                    to="/documents/$type/$id"
                    params={{ type, id: run0.document.id }}
                  >
                    <GhostButton className="py-2">
                      Full review <ArrowRight className="h-4 w-4" />
                    </GhostButton>
                  </Link>
                )}
              </div>
              {!rows ? (
                run0?.error ? null : (
                  <div className="space-y-3">
                    {run0 && (
                      <p className="text-sm text-muted-foreground">
                        {STATUS_TEXT[run0.status]}
                      </p>
                    )}
                    {headerFields.map((k) => (
                      <div
                        key={k}
                        className="glass h-16 animate-pulse rounded-xl"
                      />
                    ))}
                  </div>
                )
              ) : (
                <div className="space-y-3">
                  {rows.map((r, i) => (
                    <div
                      key={r.key}
                      className="glass animate-rise rounded-xl p-4"
                      style={{ animationDelay: `${i * 0.06}s` }}
                    >
                      <div className="flex items-center justify-between gap-2 text-sm">
                        <span className="text-muted-foreground">
                          {label(r.key)}
                        </span>
                        <ConfidencePill field={r.field} />
                      </div>
                      {r.path ? (
                        <EditableValue
                          value={r.field?.value ?? null}
                          label={label(r.key)}
                          className="mt-1"
                          onSave={(text) =>
                            correct({
                              fields: {
                                [r.path!]: coerce(text, r.field?.value),
                              },
                            })
                          }
                        />
                      ) : (
                        <p className="mt-1 font-mono text-muted-foreground">
                          No such field for{" "}
                          {spec?.label.toLowerCase() ?? "this type"}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
              <p className="mt-3 text-xs text-muted-foreground">
                Edit a value and press Enter to save a correction. Exports
                follow your template; Copy JSON has only the fields picked here.
              </p>
            </div>
          </div>
          {run0?.fields && selected.includes(LINE_ITEMS) && (
            <GlassCard className="hover:translate-y-0">
              <LineItemsTable
                data={run0.fields}
                columns={spec?.line_item_fields ?? []}
                onCorrect={correct}
                title={spec ? humanize(spec.line_items_key) : "Line items"}
              />
            </GlassCard>
          )}
        </section>
      )}
      {saving && spec && (
        <TemplateDialog
          spec={spec}
          template={null}
          initialFields={headerFields.filter((k) => spec.fields.includes(k))}
          onClose={() => setSaving(false)}
          onSaved={(t) => {
            setSaving(false);
            setTemplateId(t.id);
            queryClient.invalidateQueries({ queryKey: ["templates"] });
          }}
        />
      )}
    </AppShell>
  );
}

function FilePreview({
  file,
  scanning,
}: {
  file: File | undefined;
  scanning: boolean;
}) {
  const url = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  const isPdf = file?.type === "application/pdf";
  const isImage = file?.type.startsWith("image/") ?? false;
  return (
    <div className="relative aspect-[3/4] w-full overflow-hidden rounded-xl bg-foreground shadow-2xl">
      {url && isPdf && (
        <iframe title={file?.name} src={url} className="h-full w-full" />
      )}
      {url && isImage && (
        <img
          src={url}
          alt={file?.name}
          className="h-full w-full object-contain"
        />
      )}
      {url && !isPdf && !isImage && (
        <p className="grid h-full place-items-center p-6 text-center font-mono text-sm text-primary">
          {file?.name}
          <br />
          (no preview for this file type)
        </p>
      )}
      {scanning && (
        <div className="pointer-events-none absolute inset-x-0 h-[3px] animate-scan bg-primary glow" />
      )}
    </div>
  );
}
