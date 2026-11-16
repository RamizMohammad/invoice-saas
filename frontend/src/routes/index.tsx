import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { ArrowRight, Braces, Check, FileStack, Globe, Layers, MousePointerClick, PlayCircle, Plus, Gauge, Upload, Webhook, FileSpreadsheet } from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { GeometricBackground, Logo } from "@/components/fieldiq/Geometric";
import { InvoiceDoc } from "@/components/fieldiq/InvoiceDoc";
import { Eyebrow, GhostButton, GlassCard, GradientButton, Reveal } from "@/components/fieldiq/ui";
import { MOCK } from "@/lib/invoice";
import { Mascot } from "@/components/fieldiq/Mascot";
import mascotScanner from "@/assets/mascot-scanner.png";
import mascotReview from "@/assets/mascot-review.png";
import mascotComplete from "@/assets/mascot-complete.png";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "FieldIQ — Extract only the invoice fields you need" },
      { name: "description", content: "Field-level invoice OCR. Pick the fields, get clean JSON, CSV or Excel with 99%+ accuracy." },
      { property: "og:title", content: "FieldIQ — Field-level invoice OCR" },
      { property: "og:description", content: "You choose the fields. We do the rest." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Landing,
});

const SCAN_FIELDS = ["invoice_number", "vendor_name", "invoice_date", "total"];
const SCAN_ORDER = [...SCAN_FIELDS].sort((a, b) => MOCK[a]!.box.y - MOCK[b]!.box.y);
const SCAN_MS = 5200;
const HOLD_MS = 1900;
// stage geometry, as % of the stage box
const INVOICE_TOP = 4;
const INVOICE_H = 92;
const PAGE_EDGE = 50;
const NOZZLE = { x: 34.9, y: 52.2 };

function Nav() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => { const f = () => setScrolled(window.scrollY > 20); f(); window.addEventListener("scroll", f); return () => window.removeEventListener("scroll", f); }, []);
  return (
    <header className={cn("fixed inset-x-0 top-0 z-50 transition-all", scrolled && "bg-background/60 backdrop-blur-xl")}>
      <nav className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
        <Logo />
        <div className="hidden gap-2 text-xs font-semibold md:flex">
          {["Features", "How it Works", "Pricing", "API", "FAQ"].map((l) => <a key={l} href={`#${l.toLowerCase().replace(/ /g, "-")}`} className="pill px-4 py-1.5 transition hover:scale-105">{l}</a>)}
        </div>
        <div className="flex items-center gap-4"><Link to="/login" className="hidden text-sm text-muted-foreground transition hover:text-foreground sm:inline">Log in</Link><Link to="/extract"><GradientButton className="px-5 py-2">Start Free</GradientButton></Link></div>
      </nav>
    </header>
  );
}

function useScanProgress() {
  const [state, setState] = useState({ y: 0, active: true });
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setState({ y: 100, active: false }); return; }
    const total = SCAN_MS + HOLD_MS;
    const start = performance.now();
    let raf = 0;
    let lastY = -1;
    let lastActive = true;
    const tick = () => {
      const e = (performance.now() - start) % total;
      const active = e < SCAN_MS;
      const y = active ? (e / SCAN_MS) * 100 : 100;
      if (Math.abs(y - lastY) > 0.8 || active !== lastActive) {
        lastY = y;
        lastActive = active;
        setState({ y, active });
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return state;
}

function JsonPanel({ shown, iy }: { shown: string[]; iy: number }) {
  return (
    <div className="glass rounded-2xl p-5 font-mono text-xs">
      <p className="mb-3 text-muted-foreground">extraction.json</p>
      <pre className="min-h-[7rem] whitespace-pre-wrap leading-6">{"{\n"}{shown.map((k) => <span key={k} className="animate-rise block">{"  "}<span className="text-gold">"{k}"</span>: <span className="text-foreground">"{MOCK[k]!.value}"</span>,</span>)}{"}"}</pre>
      <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-primary/10"><div className="h-full rounded-full bg-accent" style={{ width: `${iy}%` }} /></div>
      <p className="mt-2 text-[10px] uppercase tracking-[0.2em] text-muted-foreground">{shown.length} / {SCAN_ORDER.length} fields found</p>
    </div>
  );
}

function ScanDemo() {
  const { y: iy, active: sweeping } = useScanProgress();
  const shown = SCAN_ORDER.filter((k) => MOCK[k]!.box.y + MOCK[k]!.box.h <= iy + 1);
  const active = SCAN_ORDER.find((k) => { const b = MOCK[k]!.box; return iy >= b.y && iy <= b.y + b.h + 12; }) ?? null;
  const sy = INVOICE_TOP + (iy / 100) * INVOICE_H;
  const by = Math.min(sy, INVOICE_TOP + INVOICE_H - 2);
  const beamFade = Math.max(0, 1 - Math.max(0, (iy - 62) / 26));
  return (
    <div className="grid items-center gap-8 lg:grid-cols-[1.15fr_0.85fr]">
      <div className="relative aspect-[16/11] w-full overflow-hidden">
        <div aria-hidden className="absolute inset-x-[6%] bottom-0 h-[16%] rounded-[100%] bg-primary/20 blur-2xl" />
        <div className="absolute inset-0 animate-scan-hold">
          <div aria-hidden className="absolute bottom-[1%] right-[7%] h-[3%] w-[40%] rounded-full bg-primary/25 blur-md" />
          <svg aria-hidden viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full" style={{ opacity: sweeping ? beamFade : 0.3 * beamFade }}>
            <defs>
              <linearGradient id="beamGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="var(--color-accent)" stopOpacity="0.25" />
                <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0.95" />
              </linearGradient>
            </defs>
            <line x1={NOZZLE.x} y1={NOZZLE.y} x2={PAGE_EDGE} y2={by} stroke="var(--color-accent)" strokeOpacity="0.4" strokeWidth="7" strokeLinecap="round" vectorEffect="non-scaling-stroke" className="blur-[4px]" />
            <line x1={NOZZLE.x} y1={NOZZLE.y} x2={PAGE_EDGE} y2={by} stroke="url(#beamGrad)" strokeWidth="2.5" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            <circle cx={PAGE_EDGE} cy={by} r="1.6" fill="var(--color-accent)" className="blur-[2px]" />
          </svg>
          <div className="@container absolute right-[2%] top-[4%] h-[92%] w-[48%]">
            <InvoiceDoc boxes={shown.map((k) => ({ key: k, box: MOCK[k]!.box }))} active={active} scanY={iy} className="h-full w-full" />
          </div>
          <div aria-hidden className="absolute h-[9%] w-[5%] -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent blur-[6px]" style={{ left: `${NOZZLE.x}%`, top: `${NOZZLE.y}%`, opacity: sweeping ? 0.95 : 0.45 }} />
          <Mascot src={mascotScanner} motion="still" glow={false} fade={false} shadow alt="FieldIQ bear scanning an invoice with a handheld scanner" className="absolute bottom-[3%] left-[1%] w-[36%]" />
        </div>
      </div>
      <JsonPanel shown={shown} iy={iy} />
    </div>
  );
}

const STEPS = [
  { icon: Upload, t: "Upload", d: "Drop PDFs, JPGs or PNGs — one or a thousand." },
  { icon: MousePointerClick, t: "Select fields", d: "Pick exactly what you need, or type a custom field." },
  { icon: Braces, t: "Get structured data", d: "Clean JSON, CSV or Excel. Nothing extra." },
];
const FEATURES = [
  { icon: MousePointerClick, t: "Field-level selection", d: "Extract 4 fields, not 400 lines of noise.", c: "md:col-span-2 md:row-span-2" },
  { icon: Plus, t: "Custom fields", d: "Type “PO Number” and the AI finds it." },
  { icon: Layers, t: "PDF · JPG · PNG", d: "Scans, photos, native PDFs." },
  { icon: FileStack, t: "Batch processing", d: "Thousands of invoices in one run." },
  { icon: FileSpreadsheet, t: "JSON / CSV / Excel", d: "Export in the format your stack expects.", c: "md:col-span-2" },
  { icon: Webhook, t: "REST API & webhooks", d: "Pipe results straight into your ERP." },
  { icon: Globe, t: "Multi-language", d: "40+ languages and currencies." },
  { icon: Gauge, t: "Confidence scores", d: "Every field rated, so you review only what matters.", c: "md:col-span-2" },
];
const PLANS = [
  { n: "Free", m: 0, d: "50 pages / month", f: ["10 standard fields", "JSON export", "Community support"] },
  { n: "Pro", m: 49, d: "5,000 pages / month", f: ["Unlimited custom fields", "CSV & Excel export", "Templates", "API & webhooks"], hot: true },
  { n: "Enterprise", m: null, d: "Unlimited volume", f: ["SSO & audit logs", "Dedicated region", "99.9% SLA", "Account manager"] },
];

function InteractiveDemo() {
  const keys = Object.keys(MOCK);
  const [active, setActive] = useState("total");
  return (
    <div className="grid items-center gap-10 lg:grid-cols-2">
      <div className="@container">
        <InvoiceDoc boxes={keys.map((k) => ({ key: k, box: MOCK[k]!.box }))} active={active} onSelect={setActive} />
      </div>
      <div className="space-y-2">
        {keys.map((k) => (
          <button key={k} onMouseEnter={() => setActive(k)} onClick={() => setActive(k)} className={cn("glass flex w-full items-center justify-between rounded-xl px-4 py-3 text-left transition", active === k && "gradient-border bg-primary")}>
            <span className="text-sm text-muted-foreground">{k.replace(/_/g, " ")}</span>
            <span className={cn("font-mono text-sm", active === k ? "text-gold" : "text-foreground")}>{MOCK[k]!.value}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Landing() {
  const [yearly, setYearly] = useState(false);
  return (
    <div className="relative overflow-x-hidden">
      <Nav />
      <section className="relative flex min-h-screen items-center overflow-hidden pb-12 pt-24">
        <GeometricBackground />
        <div className="relative mx-auto grid w-full max-w-7xl items-center gap-6 px-6 md:grid-cols-[1.2fr_0.8fr]">
          <div className="order-2 animate-rise text-center md:order-1 md:text-left">
            <Eyebrow>Field-level invoice OCR</Eyebrow>
            <h1 className="text-4xl font-extrabold leading-[1.05] md:text-5xl lg:text-6xl xl:text-7xl">Extract only what you need<br />from any invoice.</h1>
            <p className="mx-auto mt-5 max-w-lg text-lg text-muted-foreground md:mx-0">AI-powered, field-level OCR with 99%+ accuracy. You choose the fields. We do the rest.</p>
            <div className="mt-8 flex flex-wrap justify-center gap-3 md:justify-start">
              <Link to="/extract"><GradientButton>Try Free <ArrowRight className="h-4 w-4" /></GradientButton></Link>
              <a href="#demo"><GhostButton><PlayCircle className="h-4 w-4" /> Watch Demo</GhostButton></a>
            </div>
            <p className="mt-6 font-mono text-xs uppercase tracking-[0.2em] text-muted-foreground">No card · 50 free pages</p>
          </div>
          <div className="order-1 flex justify-center md:order-2">
            <Mascot parallax motion="alive" className="w-[min(58vw,260px)] md:w-[min(30vw,280px)] lg:w-[min(32vw,380px)] xl:w-[460px]" />
          </div>
        </div>
      </section>

      <section id="demo-preview" className="relative mx-auto max-w-6xl px-6 py-24">
        <Reveal><Eyebrow>See it work</Eyebrow><h2 className="mb-10 text-4xl font-bold md:text-5xl">Watch the fields light up.</h2></Reveal>
        <ScanDemo />
      </section>

      <section className="border-y border-border py-10">
        <p className="mb-6 text-center font-mono text-xs uppercase tracking-[0.25em] text-muted-foreground">Trusted by finance teams</p>
        <div className="mx-auto flex max-w-5xl flex-wrap justify-center gap-x-14 gap-y-4 px-6 font-display text-xl font-semibold text-muted-foreground/60">
          {["Ledgerly", "Northstar", "Quanta", "Brightbooks", "Vaultline", "Corvex"].map((l) => <span key={l}>{l}</span>)}
        </div>
      </section>

      <section id="how-it-works" className="mx-auto max-w-7xl px-6 py-28">
        <Reveal><Eyebrow>How it works</Eyebrow><h2 className="text-4xl font-bold md:text-5xl">Three steps. Zero noise.</h2></Reveal>
        <div className="mt-14 grid gap-6 md:grid-cols-3">
          {STEPS.map((s, i) => (
            <Reveal key={s.t}><GlassCard className="h-full"><div className="mb-6 flex items-center justify-between"><span className="grid h-12 w-12 place-items-center rounded-xl bg-brand glow"><s.icon className="h-5 w-5 text-primary-foreground" /></span><span className="font-mono text-4xl font-bold text-muted-foreground/30">0{i + 1}</span></div><h3 className="text-xl font-semibold">{s.t}</h3><p className="mt-2 text-muted-foreground">{s.d}</p></GlassCard></Reveal>
          ))}
        </div>
      </section>

      <section id="features" className="relative mx-auto max-w-7xl px-6 py-20">
        <Reveal><Eyebrow>Features</Eyebrow><h2 className="text-4xl font-bold md:text-5xl">Precision tooling for <span className="text-gradient">finance data</span>.</h2></Reveal>
        <div className="mt-14 grid auto-rows-[180px] gap-5 md:grid-cols-4">
          {FEATURES.map((f) => (
            <GlassCard key={f.t} className={cn("dots flex flex-col justify-end", f.c)}><f.icon className="mb-auto h-7 w-7 text-accent" /><h3 className="text-lg font-semibold">{f.t}</h3><p className="text-sm text-muted-foreground">{f.d}</p></GlassCard>
          ))}
          <GlassCard className="dots relative flex flex-col justify-end overflow-hidden md:col-span-2">
            <div className="max-w-[58%]"><Eyebrow>Meet the bear</Eyebrow><h3 className="mt-2 text-lg font-semibold">Your invoice intern, on duty 24/7.</h3><p className="mt-1 text-sm text-muted-foreground">It finds your fields and flags anything it isn't sure about.</p></div>
            <Mascot src={mascotReview} alt="FieldIQ bear inspecting an invoice with a magnifying glass" motion="sway" glow={false} fade={false} imgClassName="[mask-image:linear-gradient(180deg,black_70%,transparent_95%)]" className="pointer-events-none absolute -bottom-2 right-4 w-24 md:right-8 md:w-28" />
          </GlassCard>
        </div>
      </section>

      <section id="demo" className="mx-auto max-w-7xl px-6 py-28">
        <Reveal className="mb-14"><Eyebrow>Live demo</Eyebrow><h2 className="text-4xl font-bold md:text-5xl">Hover a field. See it extracted.</h2></Reveal>
        <InteractiveDemo />
      </section>

      <section id="api" className="mx-auto max-w-7xl px-6 py-20">
        <GlassCard className="grid gap-8 p-10 md:grid-cols-2">
          <div><Eyebrow>Developer API</Eyebrow><h2 className="text-3xl font-bold">One request. Only the fields you asked for.</h2><p className="mt-4 text-muted-foreground">REST endpoints, webhooks and SDKs for Python and Node.</p></div>
          <pre className="overflow-x-auto rounded-xl bg-background/80 p-5 font-mono text-xs leading-6"><span className="text-accent">curl</span> -X POST api.fieldiq.app/v1/extract \{"\n"}  -F file=@invoice.pdf \{"\n"}  -F fields=<span className="text-gold">"invoice_number,total,po_number"</span></pre>
        </GlassCard>
      </section>

      <section id="pricing" className="mx-auto max-w-7xl px-6 py-28">
        <Reveal className="text-center"><Eyebrow>Pricing</Eyebrow><h2 className="text-4xl font-bold md:text-5xl">Pay for pages, not noise.</h2>
          <div className="glass mx-auto mt-8 inline-flex rounded-full p-1 text-sm">{["Monthly", "Yearly −20%"].map((l, i) => <button key={l} onClick={() => setYearly(i === 1)} className={cn("rounded-full px-5 py-2 transition", yearly === (i === 1) && "bg-brand text-primary-foreground")}>{l}</button>)}</div>
        </Reveal>
        <div className="mt-14 grid gap-6 md:grid-cols-3">
          {PLANS.map((p) => (
            <GlassCard key={p.n} className={cn("flex flex-col p-8", p.hot && "gradient-border glow md:-translate-y-4")}>
              {p.hot && <span className="mb-4 w-fit rounded-full bg-gold/15 px-3 py-1 text-xs font-semibold text-gold">Most popular</span>}
              <h3 className="text-xl font-semibold">{p.n}</h3>
              <p className="mt-4 font-display text-5xl font-bold">{p.m === null ? "Custom" : `$${yearly ? Math.round(p.m * 0.8) : p.m}`}{p.m !== null && <span className="text-base font-normal text-muted-foreground">/mo</span>}</p>
              <p className="mt-2 text-sm text-muted-foreground">{p.d}</p>
              <ul className="my-8 space-y-3 text-sm">{p.f.map((f) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-accent" />{f}</li>)}</ul>
              <Link to="/extract" className="mt-auto">{p.hot ? <GradientButton className="w-full">Start Pro trial</GradientButton> : <GhostButton className="w-full">{p.m === null ? "Contact sales" : "Start free"}</GhostButton>}</Link>
            </GlassCard>
          ))}
        </div>
      </section>

      <section className="mx-auto grid max-w-7xl gap-6 px-6 py-10 md:grid-cols-3">
        {([["We cut invoice entry from 3 days to 40 minutes.", "Priya Nair, AP Lead · Quanta"], ["Finally an OCR that doesn't dump the whole page on us.", "Marcus Lee, Controller · Vaultline"], ["Custom fields found our PO numbers on the first try.", "Elena Ruiz, CFO · Brightbooks"]] as [string, string][]).map(([q, a]) => (
          <GlassCard key={a}><p className="text-lg">“{q}”</p><p className="mt-6 text-sm text-muted-foreground">{a}</p></GlassCard>
        ))}
      </section>

      <section id="faq" className="mx-auto max-w-3xl px-6 py-28">
        <h2 className="mb-10 text-center text-4xl font-bold">Questions</h2>
        <Accordion type="single" collapsible>
          {([["Which file types are supported?", "PDF, JPG and PNG, including scanned and photographed invoices."], ["How accurate is it?", "99%+ on standard fields, with a confidence score on every value."], ["Can I extract fields that aren't in the list?", "Yes. Type any field name and FieldIQ locates it."], ["Is my data secure?", "Encrypted in transit and at rest. Enterprise plans get a dedicated region."]] as [string, string][]).map(([q, a]) => (
            <AccordionItem key={q} value={q}><AccordionTrigger className="text-left text-base">{q}</AccordionTrigger><AccordionContent className="text-muted-foreground">{a}</AccordionContent></AccordionItem>
          ))}
        </Accordion>
      </section>

      <section className="mx-auto max-w-7xl px-6 pb-24">
        <div className="gradient-border relative overflow-hidden rounded-3xl px-8 py-14 md:py-16">
          <GeometricBackground word="FIQ" />
          <div className="relative grid items-center gap-10 md:grid-cols-[1.1fr_0.9fr]">
            <div className="text-center md:text-left">
              <h2 className="text-4xl font-bold md:text-5xl">You choose the fields.<br /><span className="text-gradient">We do the rest.</span></h2>
              <Link to="/extract" className="mt-10 inline-block"><GradientButton>Start extracting free <ArrowRight className="h-4 w-4" /></GradientButton></Link>
            </div>
            <Mascot src={mascotComplete} alt="FieldIQ bear giving a thumbs-up with a completed invoice checklist" motion="bob" glow={false} fade={false} shadow className="mx-auto w-40 md:w-56" />
          </div>
        </div>
      </section>

      <footer className="border-t border-border">
        <div className="mx-auto grid max-w-7xl gap-10 px-6 py-14 md:grid-cols-4">
          <div><Logo /><p className="mt-4 text-sm text-muted-foreground">Field-level invoice OCR for finance teams.</p></div>
          {[["Product", ["Features", "Pricing", "API"]], ["Company", ["About", "Careers", "Contact"]]].map(([h, ls]) => (
            <div key={h as string}><p className="mb-4 font-semibold">{h}</p><ul className="space-y-2 text-sm text-muted-foreground">{(ls as string[]).map((l) => <li key={l}>{l}</li>)}</ul></div>
          ))}
          <form onSubmit={(e) => e.preventDefault()}><p className="mb-4 font-semibold">Newsletter</p><div className="glass flex rounded-full p-1"><input aria-label="Email" placeholder="you@company.com" className="min-w-0 flex-1 bg-transparent px-4 text-sm outline-none" /><GradientButton className="px-4 py-2">Join</GradientButton></div></form>
        </div>
        <p className="pb-8 text-center text-xs text-muted-foreground">© 2026 FieldIQ</p>
      </footer>
    </div>
  );
}
