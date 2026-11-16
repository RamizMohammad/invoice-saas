import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import { Check, Copy, Download, FileText, LogOut, Plus, Save, UploadCloud, X } from "lucide-react";
import { toast } from "sonner";
import { Logo } from "@/components/fieldiq/Geometric";
import { GhostButton, GlassCard, GradientButton } from "@/components/fieldiq/ui";
import { FIELD_GROUPS } from "@/lib/invoice";
import {
  api,
  errorMessage,
  isLoggedIn,
  saveBlob,
  setUnauthorizedHandler,
  uploadAndExtract,
  type DocumentInfo,
  type DocumentStatus,
  type ExportFormat,
  type ExtractionFields,
  type FieldValue,
  type Me,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { Mascot } from "@/components/fieldiq/Mascot";
import mascotUpload from "@/assets/mascot-upload.png";
import mascotReview from "@/assets/mascot-review.png";
import mascotComplete from "@/assets/mascot-complete.png";
import mascotScanner from "@/assets/mascot-scanner.png";

export const Route = createFileRoute("/extract")({
  head: () => ({
    meta: [
      { title: "New Extraction — FieldIQ" },
      { name: "description", content: "Upload an invoice, choose your fields and get structured data in seconds." },
      { property: "og:title", content: "New Extraction — FieldIQ" },
      { property: "og:description", content: "Upload, select fields, export JSON, CSV or Excel." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: Extract,
});

type Result = { key: string; value: string; confidence: number; editable: boolean };
type FileRun = { file: File; status: DocumentStatus | "uploading" | "error"; document?: DocumentInfo; fields?: ExtractionFields | null; error?: string };

const ALL_FIELDS = Object.values(FIELD_GROUPS).flat();
const label = (k: string) => ALL_FIELDS.find((f) => f.key === k)?.label ?? k;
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

const show = (v: unknown): string => (v === null || v === undefined || v === "" ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** A field key matches a backend path, or (for custom fields) its last segment, ignoring case and punctuation. */
function findPath(fields: Record<string, FieldValue>, key: string): string | undefined {
  if (key in fields) return key;
  const norm = (x: string) => x.toLowerCase().replace(/[^a-z0-9]/g, "");
  const want = norm(key);
  return Object.keys(fields).find((p) => norm(p) === want || norm(p.split(".").at(-1) ?? "") === want);
}

/** Map the backend's fields (GET /fields) to the rows the UI shows, in the order the user picked. */
function toResults(data: ExtractionFields, keys: string[]): Result[] {
  return keys.map((key) => {
    if (key === "line_items") {
      const rows = data.line_items;
      const cells = rows.flatMap((r) => Object.values(r));
      const confidence = cells.length ? cells.reduce((a, c) => a + c.confidence, 0) / cells.length : 0;
      const names = rows.map((r) => show(r["description"]?.value)).filter(Boolean).slice(0, 3).join(", ");
      const value = rows.length ? `${rows.length} item${rows.length === 1 ? "" : "s"}${names ? " · " + names : ""}` : "";
      return { key, value, confidence, editable: false };
    }
    const path = findPath(data.fields, key);
    const f = path ? data.fields[path] : undefined;
    const value = show(f?.value);
    return { key, value, confidence: value ? (f?.confidence ?? 0) : 0, editable: Boolean(path) };
  });
}

function FilePreview({ file, scanning }: { file: File | undefined; scanning: boolean }) {
  const url = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const isPdf = file?.type === "application/pdf";
  const isImage = file?.type.startsWith("image/") ?? false;
  return (
    <div className="relative aspect-[3/4] w-full overflow-hidden rounded-xl bg-foreground shadow-2xl">
      {url && isPdf && <iframe title={file?.name} src={url} className="h-full w-full" />}
      {url && isImage && <img src={url} alt={file?.name} className="h-full w-full object-contain" />}
      {url && !isPdf && !isImage && <p className="grid h-full place-items-center font-mono text-sm text-primary">{file?.name}</p>}
      {scanning && <div className="pointer-events-none absolute inset-x-0 h-[3px] animate-scan bg-primary glow" />}
    </div>
  );
}

function Extract() {
  const navigate = useNavigate();
  const [me, setMe] = useState<Me | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [selected, setSelected] = useState<string[]>(["invoice.invoice_number", "invoice.invoice_date", "supplier.name", "invoice.invoice_total"]);
  const [custom, setCustom] = useState("");
  const [loading, setLoading] = useState(false);
  const [runs, setRuns] = useState<FileRun[] | null>(null);
  const [current, setCurrent] = useState(0);
  const [active, setActive] = useState<string | null>(null);
  const run0 = runs?.[current];
  const results = useMemo(() => (run0?.fields ? toResults(run0.fields, selected) : null), [run0, selected]);
  const step = runs && !loading ? 3 : files.length ? 2 : 1;

  // The dashboard API needs a user JWT: without a session, log in first.
  useEffect(() => {
    const toLogin = () => navigate({ to: "/login", search: { redirect: "/extract" } });
    if (!isLoggedIn()) {
      toLogin();
      return;
    }
    setUnauthorizedHandler(toLogin);
    api.me().then(setMe).catch((e) => toast.error(errorMessage(e)));
    return () => setUnauthorizedHandler(null);
  }, [navigate]);

  const logout = async () => {
    await api.auth.logout();
    navigate({ to: "/login" });
  };

  const toggle = (k: string) => setSelected((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const addCustom = () => { const k = custom.trim(); if (k && !selected.includes(k)) setSelected([...selected, k]); setCustom(""); };
  const patchRun = (i: number, patch: Partial<FileRun>) => setRuns((rs) => rs && rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  const run = async () => {
    if (!files.length) return;
    setLoading(true);
    setCurrent(0);
    setActive(null);
    const batch = files.map<FileRun>((file) => ({ file, status: "uploading" }));
    setRuns(batch);
    // One file at a time: each run counts against the plan's quota.
    for (const [i, { file }] of batch.entries()) {
      try {
        const { document, fields } = await uploadAndExtract(file, { onStatus: (status) => patchRun(i, { status }) });
        patchRun(i, { status: document.status, document, fields, ...(document.error ? { error: document.error.message } : {}) });
        if (document.error) toast.error(`${file.name}: ${document.error.message}`);
      } catch (e) {
        patchRun(i, { status: "error", error: errorMessage(e) });
        toast.error(`${file.name}: ${errorMessage(e)}`);
      }
    }
    setLoading(false);
    api.me().then(setMe).catch(() => undefined);
  };

  /** An edited value goes back as a correction (PATCH /fields); the backend re-validates it. */
  const correct = async (key: string, value: string) => {
    const r = run0;
    if (!r?.document || !r.fields) return;
    const path = findPath(r.fields.fields, key);
    if (!path || value === show(r.fields.fields[path]?.value)) return;
    try {
      const fields = await api.documents().correct(r.document.id, { fields: { [path]: value === "" ? null : value }, revision: r.fields.revision });
      patchRun(current, { fields });
      toast.success(`${label(key)} saved`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const exportAs = async (format: ExportFormat) => {
    if (!run0?.document) return;
    try {
      const { blob, filename } = await api.documents().export(run0.document.id, format);
      saveBlob(blob, filename);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const saveTemplate = async () => {
    const fields = selected.filter((k) => k !== "line_items" && ALL_FIELDS.some((f) => f.key === k));
    try {
      const t = await api.templates.create({
        name: `My default ${new Date().toISOString().slice(0, 10)}`,
        doc_type: "invoice",
        fields,
        labels: Object.fromEntries(fields.map((k) => [k, label(k)])),
      });
      toast.success(`Saved as template “${t.name}”`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const asJson = () => JSON.stringify(Object.fromEntries((results ?? []).map((r) => [r.key, r.value || null])), null, 2);

  return (
    <div className="min-h-screen grid-lines">
      <header className="border-b border-border bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4"><Link to="/"><Logo /></Link>
          <ol className="hidden gap-6 text-sm md:flex">{["Upload", "Select fields", "Results"].map((s, i) => <li key={s} className={cn("flex items-center gap-2", step >= i + 1 ? "text-foreground" : "text-muted-foreground")}><span className={cn("grid h-6 w-6 place-items-center rounded-full text-xs", step > i + 1 ? "bg-accent text-accent-foreground" : step === i + 1 ? "bg-brand text-primary-foreground" : "bg-secondary")}>{step > i + 1 ? <Check className="h-3 w-3" /> : i + 1}</span>{s}</li>)}</ol>
          <div className="flex items-center gap-3 text-sm">
            {me && <span className="hidden text-muted-foreground sm:inline" title={me.tenant.name}>{me.user.email}{me.usage.requests_remaining !== null && ` · ${me.usage.requests_remaining} left`}</span>}
            <button onClick={logout} aria-label="Log out" className="grid h-8 w-8 place-items-center rounded-full bg-secondary text-secondary-foreground"><LogOut className="h-4 w-4" /></button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-10">
        <h1 className="text-3xl font-bold md:text-4xl">New extraction</h1>

        <div className="mt-8 grid items-center gap-6 md:grid-cols-[1fr_260px]">
        <label onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); setFiles([...files, ...Array.from(e.dataTransfer.files)]); }}
          className={cn("glass flex min-h-64 cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition", drag ? "border-accent glow-accent" : "border-primary/40 hover:border-primary")}>
          <UploadCloud className="h-10 w-10 text-accent" />
          <p className="mt-4 font-semibold">Drop invoices here or click to browse</p>
          <p className="text-sm text-muted-foreground">PDF, JPG, PNG · up to 30 MB · multiple files supported</p>
          <input type="file" multiple accept=".pdf,image/png,image/jpeg" className="sr-only" onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])])} />
        </label>
        <div className="order-first flex h-48 items-end justify-center md:order-last md:h-72">
          <Mascot
            src={loading ? mascotScanner : results ? mascotComplete : files.length ? mascotReview : mascotUpload}
            alt={loading ? "FieldIQ bear scanning your invoice" : results ? "FieldIQ bear celebrating completed results" : files.length ? "FieldIQ bear inspecting invoice fields with a magnifying glass" : "FieldIQ bear holding a stack of invoices for upload"}
            motion={loading ? "sway" : "bob"}
            glow={false}
            fade={false}
            shadow
            className="w-40 md:w-60"
            imgClassName="h-48 object-contain md:h-72"
          />
        </div>
        </div>
        {files.length > 0 && <div className="mt-4 flex flex-wrap gap-2">{files.map((f, i) => <span key={i} className="glass flex items-center gap-2 rounded-full px-3 py-1.5 text-sm"><FileText className="h-4 w-4 text-accent" />{f.name}<button aria-label={`Remove ${f.name}`} disabled={loading} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button></span>)}</div>}

        <GlassCard className="mt-8 hover:translate-y-0">
          <div className="flex flex-wrap items-center justify-between gap-4"><h2 className="text-xl font-semibold">Choose fields <span className="text-muted-foreground">({selected.length})</span></h2>
            <GhostButton className="py-2" onClick={saveTemplate}><Save className="h-4 w-4" /> Save as template</GhostButton></div>
          <div className="mt-6 grid gap-6 md:grid-cols-3">
            {Object.entries(FIELD_GROUPS).map(([g, fs]) => (
              <div key={g}><p className="mb-2 font-mono text-xs uppercase tracking-widest text-muted-foreground">{g}</p>
                <div className="flex flex-wrap gap-2">{fs.map((f) => { const on = selected.includes(f.key); return <button key={f.key} aria-pressed={on} onClick={() => toggle(f.key)} className={cn("rounded-full border px-3 py-1.5 text-sm transition", on ? "border-primary bg-primary text-primary-foreground glow" : "border-border text-muted-foreground hover:text-foreground")}>{on && <Check className="mr-1 inline h-3 w-3" />}{f.label}</button>; })}</div></div>
            ))}
            <div><p className="mb-2 font-mono text-xs uppercase tracking-widest text-gold">Custom</p>
              <div className="flex flex-wrap gap-2">{selected.filter((k) => !ALL_FIELDS.some((f) => f.key === k)).map((k) => <button key={k} onClick={() => toggle(k)} className="rounded-full border border-gold/50 bg-gold/10 px-3 py-1.5 text-sm">{k} <X className="inline h-3 w-3" /></button>)}</div>
              <form onSubmit={(e) => { e.preventDefault(); addCustom(); }} className="mt-2 flex gap-2"><input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="e.g. supplier.pan" aria-label="Custom field name" className="min-w-0 flex-1 rounded-full border border-input bg-transparent px-4 py-1.5 text-sm outline-none focus:border-ring" /><button aria-label="Add custom field" className="grid h-8 w-8 place-items-center rounded-full bg-secondary text-secondary-foreground"><Plus className="h-4 w-4" /></button></form>
            </div>
          </div>
          <div className="mt-8 flex items-center justify-end gap-4">{!files.length && <span className="text-sm text-muted-foreground">Upload an invoice to start</span>}
            <GradientButton disabled={loading || !selected.length || !files.length} onClick={run}>{loading ? "Extracting…" : "Extract fields"}</GradientButton></div>
        </GlassCard>

        {runs && (
          <section className="mt-10 grid gap-8 lg:grid-cols-2">
            <div className="@container">
              <FilePreview file={run0?.file} scanning={!run0?.fields && !run0?.error && run0?.status !== "failed"} />
            </div>
            <div>
              {runs.length > 1 && <div className="mb-4 flex flex-wrap gap-2">{runs.map((r, i) => <button key={i} onClick={() => { setCurrent(i); setActive(null); }} className={cn("rounded-full border px-3 py-1.5 text-sm transition", i === current ? "border-primary bg-primary text-primary-foreground" : "border-border text-muted-foreground hover:text-foreground")}>{r.file.name} · {STATUS_TEXT[r.status]}</button>)}</div>}
              {run0?.error && <p role="alert" className="mb-4 rounded-xl bg-destructive/15 p-4 text-sm text-destructive">{run0.error}</p>}
              {run0?.fields?.warnings.map((w) => <p key={w.code} className="mb-2 rounded-xl bg-gold/15 px-4 py-2 text-sm text-gold">{w.message}</p>)}
              <div className="mb-4 flex flex-wrap gap-2">
                <GhostButton className="py-2" disabled={!results} onClick={() => { navigator.clipboard.writeText(asJson()); toast.success("JSON copied"); }}><Copy className="h-4 w-4" /> Copy JSON</GhostButton>
                <GhostButton className="py-2" disabled={!results} onClick={() => exportAs("csv")}><Download className="h-4 w-4" /> CSV</GhostButton>
                <GhostButton className="py-2" disabled={!results} onClick={() => exportAs("xlsx")}><Download className="h-4 w-4" /> Excel</GhostButton>
              </div>
              {!results ? (run0?.error ? null : <div className="space-y-3">{run0 && <p className="text-sm text-muted-foreground">{STATUS_TEXT[run0.status]}</p>}{selected.map((k) => <div key={k} className="glass h-16 animate-pulse rounded-xl" />)}</div>) :
                <div className="space-y-3">{results.map((r, i) => (
                  <div key={r.key} onClick={() => setActive(r.key)} className={cn("glass animate-rise cursor-pointer rounded-xl p-4 transition", active === r.key && "gradient-border bg-primary")} style={{ animationDelay: `${i * 0.06}s` }}>
                    <div className="flex items-center justify-between text-sm"><span className="text-muted-foreground">{label(r.key)}</span>
                      <span className={cn("rounded-full px-2 py-0.5 font-mono text-xs", r.confidence > 0.95 ? "pill" : r.confidence > 0.8 ? "bg-gold/15 text-gold" : "bg-destructive/15 text-destructive")}>{Math.round(r.confidence * 100)}%</span></div>
                    <input key={`${run0?.fields?.revision}-${r.value}`} defaultValue={r.value} placeholder="Not found" readOnly={!r.editable} aria-label={label(r.key)}
                      onClick={(e) => e.stopPropagation()} onBlur={(e) => r.editable && correct(r.key, e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                      className="mt-1 w-full bg-transparent font-mono outline-none" />
                  </div>))}</div>}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
