import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { Check, Copy, Download, FileText, Plus, Save, UploadCloud, X } from "lucide-react";
import { toast } from "sonner";
import { Logo } from "@/components/fieldiq/Geometric";
import { InvoiceDoc } from "@/components/fieldiq/InvoiceDoc";
import { GhostButton, GlassCard, GradientButton } from "@/components/fieldiq/ui";
import { extractFields, FIELD_GROUPS, type Box } from "@/lib/invoice";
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

type Result = { key: string; value: string; confidence: number; box: Box | null };
const label = (k: string) => Object.values(FIELD_GROUPS).flat().find((f) => f.key === k)?.label ?? k;
const download = (name: string, data: string, type: string) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data], { type })); a.download = name; a.click(); };

function Extract() {
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [selected, setSelected] = useState<string[]>(["invoice_number", "invoice_date", "vendor_name", "total"]);
  const [custom, setCustom] = useState("");
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<Result[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const step = results ? 3 : files.length ? 2 : 1;

  const toggle = (k: string) => setSelected((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const addCustom = () => { const k = custom.trim(); if (k && !selected.includes(k)) setSelected([...selected, k]); setCustom(""); };
  const run = async () => { setLoading(true); setResults(null); setResults(await extractFields(selected)); setLoading(false); };
  const asJson = () => JSON.stringify(Object.fromEntries((results ?? []).map((r) => [r.key, r.value])), null, 2);
  const asCsv = (sep = ",") => "field" + sep + "value" + sep + "confidence\n" + (results ?? []).map((r) => [label(r.key), `"${r.value}"`, r.confidence].join(sep)).join("\n");

  return (
    <div className="min-h-screen grid-lines">
      <header className="border-b border-border bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4"><Link to="/"><Logo /></Link>
          <ol className="hidden gap-6 text-sm md:flex">{["Upload", "Select fields", "Results"].map((s, i) => <li key={s} className={cn("flex items-center gap-2", step >= i + 1 ? "text-foreground" : "text-muted-foreground")}><span className={cn("grid h-6 w-6 place-items-center rounded-full text-xs", step > i + 1 ? "bg-accent text-accent-foreground" : step === i + 1 ? "bg-brand text-primary-foreground" : "bg-secondary")}>{step > i + 1 ? <Check className="h-3 w-3" /> : i + 1}</span>{s}</li>)}</ol>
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
          <p className="text-sm text-muted-foreground">PDF, JPG, PNG · multiple files supported</p>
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
        {files.length > 0 && <div className="mt-4 flex flex-wrap gap-2">{files.map((f, i) => <span key={i} className="glass flex items-center gap-2 rounded-full px-3 py-1.5 text-sm"><FileText className="h-4 w-4 text-accent" />{f.name}<button aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button></span>)}</div>}

        <GlassCard className="mt-8 hover:translate-y-0">
          <div className="flex flex-wrap items-center justify-between gap-4"><h2 className="text-xl font-semibold">Choose fields <span className="text-muted-foreground">({selected.length})</span></h2>
            <GhostButton className="py-2" onClick={() => toast.success("Saved as template “My default”")}><Save className="h-4 w-4" /> Save as template</GhostButton></div>
          <div className="mt-6 grid gap-6 md:grid-cols-3">
            {Object.entries(FIELD_GROUPS).map(([g, fs]) => (
              <div key={g}><p className="mb-2 font-mono text-xs uppercase tracking-widest text-muted-foreground">{g}</p>
                <div className="flex flex-wrap gap-2">{fs.map((f) => { const on = selected.includes(f.key); return <button key={f.key} aria-pressed={on} onClick={() => toggle(f.key)} className={cn("rounded-full border px-3 py-1.5 text-sm transition", on ? "border-primary bg-primary text-primary-foreground glow" : "border-border text-muted-foreground hover:text-foreground")}>{on && <Check className="mr-1 inline h-3 w-3" />}{f.label}</button>; })}</div></div>
            ))}
            <div><p className="mb-2 font-mono text-xs uppercase tracking-widest text-gold">Custom</p>
              <div className="flex flex-wrap gap-2">{selected.filter((k) => !Object.values(FIELD_GROUPS).flat().some((f) => f.key === k)).map((k) => <button key={k} onClick={() => toggle(k)} className="rounded-full border border-gold/50 bg-gold/10 px-3 py-1.5 text-sm">{k} <X className="inline h-3 w-3" /></button>)}</div>
              <form onSubmit={(e) => { e.preventDefault(); addCustom(); }} className="mt-2 flex gap-2"><input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="e.g. PO Number" aria-label="Custom field name" className="min-w-0 flex-1 rounded-full border border-input bg-transparent px-4 py-1.5 text-sm outline-none focus:border-ring" /><button aria-label="Add custom field" className="grid h-8 w-8 place-items-center rounded-full bg-secondary text-secondary-foreground"><Plus className="h-4 w-4" /></button></form>
            </div>
          </div>
          <div className="mt-8 flex items-center justify-end gap-4">{!files.length && <span className="text-sm text-muted-foreground">Upload a file — or try with our sample invoice</span>}
            <GradientButton disabled={loading || !selected.length} onClick={run}>{loading ? "Extracting…" : "Extract fields"}</GradientButton></div>
        </GlassCard>

        {(loading || results) && (
          <section className="mt-10 grid gap-8 lg:grid-cols-2">
            <div className="@container">
              <InvoiceDoc scanning={loading} boxes={(results ?? []).map((r) => ({ key: r.key, box: r.box }))} active={active} onSelect={setActive} />
            </div>
            <div>
              <div className="mb-4 flex flex-wrap gap-2">
                <GhostButton className="py-2" disabled={!results} onClick={() => { navigator.clipboard.writeText(asJson()); toast.success("JSON copied"); }}><Copy className="h-4 w-4" /> Copy JSON</GhostButton>
                <GhostButton className="py-2" disabled={!results} onClick={() => download("extraction.csv", asCsv(), "text/csv")}><Download className="h-4 w-4" /> CSV</GhostButton>
                <GhostButton className="py-2" disabled={!results} onClick={() => download("extraction.xls", asCsv("\t"), "application/vnd.ms-excel")}><Download className="h-4 w-4" /> Excel</GhostButton>
              </div>
              {loading ? <div className="space-y-3">{selected.map((k) => <div key={k} className="glass h-16 animate-pulse rounded-xl" />)}</div> :
                <div className="space-y-3">{(results ?? []).map((r, i) => (
                  <div key={r.key} onClick={() => setActive(r.key)} className={cn("glass animate-rise cursor-pointer rounded-xl p-4 transition", active === r.key && "gradient-border bg-primary")} style={{ animationDelay: `${i * 0.06}s` }}>
                    <div className="flex items-center justify-between text-sm"><span className="text-muted-foreground">{label(r.key)}</span>
                      <span className={cn("rounded-full px-2 py-0.5 font-mono text-xs", r.confidence > 0.95 ? "pill" : r.confidence > 0.8 ? "bg-gold/15 text-gold" : "bg-destructive/15 text-destructive")}>{Math.round(r.confidence * 100)}%</span></div>
                    <input defaultValue={r.value} aria-label={label(r.key)} onClick={(e) => e.stopPropagation()} className="mt-1 w-full bg-transparent font-mono outline-none" />
                  </div>))}</div>}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
