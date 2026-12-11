import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BadgeCheck,
  Building2,
  FileSpreadsheet,
  Fingerprint,
  Landmark,
  Lock,
  QrCode,
  ReceiptIndianRupee,
  ScanText,
  Sparkles,
  Users,
} from "lucide-react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Bear, type Pose } from "@/components/bear/Bear";
import {
  CodeBlock,
  Eyebrow,
  GhostButton,
  GlassCard,
  GradientButton,
  Logo,
  Reveal,
} from "@/components/brand/ui";
import { isLoggedIn } from "@/lib/api";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Bear Docs: invoices in, clean data out" },
      {
        name: "description",
        content:
          "Document extraction for CAs, startups and small finance teams. GST invoices, bank statements and payment advice to JSON, CSV or Excel, from a web panel or a REST API.",
      },
      { property: "og:title", content: "Bear Docs" },
      {
        property: "og:description",
        content: "Invoices in, clean data out. A bear on duty.",
      },
    ],
  }),
  component: Landing,
});

// -- hero demo ------------------------------------------------------------------

const DEMO_FIELDS = [
  {
    label: "Supplier",
    value: "Chennai Poly Pack Pvt Ltd",
    confidence: 0.99,
    row: 0,
  },
  {
    label: "GSTIN",
    value: "27AAPFU0939F1ZV",
    confidence: 0.99,
    row: 1,
    tag: "checksum ok",
  },
  { label: "Invoice no.", value: "SE/25-26/1741", confidence: 0.98, row: 2 },
  { label: "Date", value: "2026-11-05", confidence: 0.97, row: 2 },
  {
    label: "Line items",
    value: "2 rows · HSN 6305, 3923",
    confidence: 0.96,
    row: 4,
  },
  {
    label: "Total",
    value: "₹11,800.00",
    confidence: 0.99,
    row: 6,
    tag: "matches IGST",
  },
];

function useDemoStep(count: number) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setStep(count);
      return;
    }
    const id = window.setInterval(
      () => setStep((s) => (s >= count + 3 ? 0 : s + 1)),
      900,
    );
    return () => window.clearInterval(id);
  }, [count]);
  return Math.min(step, count);
}

function DemoInvoice({ step }: { step: number }) {
  const lit = new Set(DEMO_FIELDS.slice(0, step).map((f) => f.row));
  const row = (i: number, children: React.ReactNode, className?: string) => (
    <div
      className={cn(
        "rounded-md px-2 py-1 transition-all duration-500",
        lit.has(i) && "bg-primary/15 ring-1 ring-primary/60",
        className,
      )}
    >
      {children}
    </div>
  );
  return (
    <div className="relative rotate-[-2deg] rounded-2xl bg-[oklch(0.985_0.005_90)] p-5 text-[11px] leading-tight text-[oklch(0.25_0.03_285)] shadow-2xl">
      <div className="flex items-start justify-between">
        {row(
          0,
          <p className="text-[13px] font-bold">Chennai Poly Pack Pvt Ltd</p>,
        )}
        <p className="font-mono text-[10px] font-bold tracking-widest text-[oklch(0.5_0.03_285)]">
          TAX INVOICE
        </p>
      </div>
      {row(1, <p className="font-mono">GSTIN 27AAPFU0939F1ZV</p>, "mt-1 w-fit")}
      {row(2, <p>Invoice SE/25-26/1741 · 05-11-2026</p>, "mt-1 w-fit")}
      <p className="mt-3 px-2 text-[oklch(0.45_0.03_285)]">
        Bill to: Acme Traders, Bengaluru
      </p>
      {row(
        4,
        <table className="w-full">
          <thead className="text-[oklch(0.5_0.03_285)]">
            <tr>
              <th className="text-left font-medium">Item</th>
              <th className="font-medium">HSN</th>
              <th className="text-right font-medium">Amount</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>PP Woven Bags 50kg</td>
              <td className="text-center">6305</td>
              <td className="text-right">8,000.00</td>
            </tr>
            <tr>
              <td>LDPE Liner</td>
              <td className="text-center">3923</td>
              <td className="text-right">2,000.00</td>
            </tr>
          </tbody>
        </table>,
        "mt-3",
      )}
      <div className="mt-3 ml-auto w-1/2 space-y-0.5 px-2 text-right">
        <p>Taxable 10,000.00</p>
        <p>IGST 18% 1,800.00</p>
      </div>
      {row(
        6,
        <p className="text-[13px] font-bold">Total ₹11,800.00</p>,
        "ml-auto mt-1 w-fit",
      )}
      <div className="absolute bottom-4 left-5 grid h-10 w-10 grid-cols-4 gap-px opacity-70">
        {Array.from({ length: 16 }, (_, i) => (
          <span
            key={i}
            className={cn(
              "bg-[oklch(0.25_0.03_285)]",
              (i * 7) % 3 === 0 && "opacity-0",
            )}
          />
        ))}
      </div>
    </div>
  );
}

function Hero() {
  const step = useDemoStep(DEMO_FIELDS.length);
  const done = step >= DEMO_FIELDS.length;
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => setLoggedIn(isLoggedIn()), []);

  return (
    <section className="relative overflow-hidden pt-32 pb-20 md:pt-40">
      <div aria-hidden className="pointer-events-none absolute inset-0">
        <div className="animate-aurora absolute -top-40 right-[-10%] h-[38rem] w-[38rem] rounded-full bg-primary/30 blur-[120px]" />
        <div className="animate-aurora absolute top-40 left-[-15%] h-[30rem] w-[30rem] rounded-full bg-plum/40 blur-[120px] [animation-delay:-9s]" />
      </div>
      <div className="relative grid w-full items-center gap-14 px-6 lg:px-12 lg:grid-cols-[1.05fr_1fr]">
        <div className="animate-rise">
          <Eyebrow>For CAs, startups and small finance teams</Eyebrow>
          <h1 className="font-display text-5xl font-semibold leading-[1.02] tracking-tight md:text-7xl">
            Invoices in.
            <br />
            <span className="text-gold">Clean data</span> out.
          </h1>
          <p className="mt-6 max-w-xl text-lg text-muted-foreground">
            Bear Docs reads GST invoices, bank statements and payment advice,
            checks every GSTIN and total, and hands you JSON, CSV or Excel. Your
            team uses the web panel. Your systems use the API. No servers to
            run.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            {loggedIn ? (
              <Link to="/extract">
                <GradientButton className="px-7 py-3.5 text-base">
                  Upload a document <ArrowRight className="h-4 w-4" />
                </GradientButton>
              </Link>
            ) : (
              <Link to="/login" search={{ mode: "signup" }}>
                <GradientButton className="px-7 py-3.5 text-base">
                  Start free <ArrowRight className="h-4 w-4" />
                </GradientButton>
              </Link>
            )}
            <a href="#developers">
              <GhostButton className="px-7 py-3.5 text-base">
                See the API
              </GhostButton>
            </a>
          </div>
          <p className="mt-5 text-sm text-muted-foreground">
            50 documents a month free · No card needed
          </p>
        </div>

        <div className="relative mx-auto w-full max-w-xl">
          <div className="relative grid grid-cols-[1fr_1.15fr] items-end gap-3">
            <Bear
              pose={done ? "done" : "scan"}
              parallax
              priority
              bubble="top"
              say={
                done
                  ? "All fields, all checked!"
                  : [
                      "Beep… reading page 1",
                      "GSTIN checksum: valid",
                      "Totals add up",
                    ]
              }
              className="z-10 -mr-6"
            />
            <div className="relative pb-6">
              <DemoInvoice step={step} />
            </div>
          </div>
          <GlassCard className="relative -mt-4 p-4 md:p-5">
            <div className="mb-3 flex items-center justify-between">
              <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">
                result.fields
              </p>
              <span
                className={cn(
                  "rounded-full px-2.5 py-0.5 text-xs font-semibold",
                  done ? "bg-mint/15 text-mint" : "bg-gold/15 text-gold",
                )}
              >
                {done ? "completed" : "processing"}
              </span>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {DEMO_FIELDS.map((f, i) => (
                <div
                  key={f.label}
                  className={cn(
                    "flex items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2 transition-all duration-500",
                    i < step ? "opacity-100" : "translate-y-1 opacity-25",
                  )}
                >
                  <div className="min-w-0">
                    <p className="text-[11px] text-muted-foreground">
                      {f.label}
                      {f.tag && i < step && (
                        <span className="ml-1.5 text-mint">· {f.tag}</span>
                      )}
                    </p>
                    <p className="truncate font-mono text-[13px]">
                      {i < step ? f.value : "…"}
                    </p>
                  </div>
                  <span className="shrink-0 rounded-full bg-mint/15 px-2 py-0.5 font-mono text-[11px] text-mint">
                    {Math.round(f.confidence * 100)}%
                  </span>
                </div>
              ))}
            </div>
          </GlassCard>
        </div>
      </div>
    </section>
  );
}

// -- works-with strip -------------------------------------------------------------

const WORKS_WITH = [
  "Tally Prime",
  "Zoho Books",
  "Microsoft Excel",
  "Google Sheets",
  "ERPNext",
  "Busy",
  "Marg ERP",
  "QuickBooks",
  "Your own software",
];

function WorksWith() {
  return (
    <section aria-label="Works with" className="border-y hairline py-6">
      <p className="mb-4 text-center font-mono text-[11px] uppercase tracking-[0.25em] text-muted-foreground">
        CSV, Excel and JSON that import cleanly into
      </p>
      <div className="relative overflow-hidden [mask-image:linear-gradient(90deg,transparent,black_12%,black_88%,transparent)]">
        <div className="animate-marquee flex w-max gap-12 pr-12 text-sm font-semibold text-muted-foreground">
          {[...WORKS_WITH, ...WORKS_WITH].map((name, i) => (
            <span key={i} className="flex items-center gap-2 whitespace-nowrap">
              <span className="h-1.5 w-1.5 rounded-full bg-gold/70" /> {name}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

// -- a day with the bear (plays on its own loop, independent of scroll) -------------

const STEPS: { pose: Pose; title: string; body: string; say: string }[] = [
  {
    pose: "upload",
    title: "Drop the pile",
    body: "PDFs, phone photos, scans, Excel or CSV. Up to 30 MB and 100 pages each. Upload the same file twice and you get the first result back, not a second bill.",
    say: "Give me the whole stack!",
  },
  {
    pose: "scan",
    title: "The bear reads every page",
    body: "Pages are read by light-ocr on our own servers first, so most documents never leave for an outside vision model. Blurry scans automatically get a second, stronger read.",
    say: "Beep. Reading at 200 DPI.",
  },
  {
    pose: "review",
    title: "He checks his own work",
    body: "GSTIN check digits are verified and repaired, signed e-invoice QR codes override the printed values, bank balances are reconciled row by row. Every field gets a confidence score.",
    say: "That total? Let me double-check.",
  },
  {
    pose: "done",
    title: "You get clean data",
    body: "Review the flagged fields in one screen, then export JSON, CSV or Excel, or have your system fetch the result over the API. Corrections are kept with an audit trail.",
    say: "Paw-some. Ready for Tally!",
  },
];

/** How long each step plays before the bear moves on to the next. */
const STEP_MS = 4200;

/**
 * Plays the four steps on a loop, like a short clip, whatever the scroll does.
 * It runs while the section is on screen, pauses while the pointer rests on the
 * step cards, and a card click jumps to that step.
 */
function DayWithTheBear() {
  const [active, setActive] = useState(0);
  const [onScreen, setOnScreen] = useState(false);
  const [hovering, setHovering] = useState(false);
  const sectionRef = useRef<HTMLElement>(null);
  const playing = onScreen && !hovering;

  useEffect(() => {
    const el = sectionRef.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => setOnScreen(Boolean(e?.isIntersecting)),
      { threshold: 0.25 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!playing) return;
    const id = window.setTimeout(
      () => setActive((i) => (i + 1) % STEPS.length),
      STEP_MS,
    );
    return () => window.clearTimeout(id);
  }, [active, playing]);

  const current = STEPS[active] ?? STEPS[0]!;

  return (
    <section
      ref={sectionRef}
      id="how-it-works"
      className="w-full px-6 lg:px-12 py-28"
    >
      <Reveal className="mx-auto max-w-2xl text-center">
        <Eyebrow>How it works</Eyebrow>
        <h2 className="font-display text-4xl font-semibold md:text-5xl">
          A day with the bear
        </h2>
        <p className="mt-4 text-muted-foreground">
          Four steps. He does three of them.
        </p>
      </Reveal>
      <div className="mt-16 grid items-center gap-10 md:grid-cols-[minmax(0,22rem)_1fr]">
        <div className="hidden md:block">
          <Bear
            morph
            pose={current.pose}
            say={current.say}
            bubble="right"
            className="w-64"
          />
          <div className="mt-6 flex gap-2 pl-6">
            {STEPS.map((s, i) => (
              <button
                key={s.title}
                type="button"
                aria-label={`Step ${i + 1}: ${s.title}`}
                onClick={() => setActive(i)}
                className={cn(
                  "relative h-1.5 overflow-hidden rounded-full bg-white/15 transition-all duration-500",
                  i === active ? "w-10" : "w-4",
                  i < active && "bg-gold/60",
                )}
              >
                {i === active && (
                  <span
                    key={active}
                    aria-hidden
                    className="absolute inset-0 origin-left rounded-full bg-gold"
                    style={{
                      animation: `step-fill ${STEP_MS}ms linear forwards`,
                      animationPlayState: playing ? "running" : "paused",
                    }}
                  />
                )}
              </button>
            ))}
          </div>
        </div>
        <div
          className="space-y-6"
          onPointerEnter={() => setHovering(true)}
          onPointerLeave={() => setHovering(false)}
        >
          {STEPS.map((s, i) => (
            <div
              key={s.title}
              onClick={() => setActive(i)}
              className="cursor-pointer"
            >
              <GlassCard
                className={cn(
                  "w-full transition-all duration-700",
                  i === active
                    ? "md:scale-[1.01] md:opacity-100"
                    : "md:opacity-45 md:hover:opacity-70",
                )}
              >
                <div className="flex items-start gap-5">
                  <span className="font-display text-5xl font-semibold text-gold/80">
                    0{i + 1}
                  </span>
                  <div>
                    <h3 className="font-display text-2xl font-semibold">
                      {s.title}
                    </h3>
                    <p className="mt-3 leading-relaxed text-muted-foreground">
                      {s.body}
                    </p>
                  </div>
                </div>
                <Bear
                  pose={s.pose}
                  bubble="none"
                  glow={false}
                  className="mx-auto mt-6 w-36 md:hidden"
                />
              </GlassCard>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

// -- features ---------------------------------------------------------------------

const FEATURES = [
  {
    icon: ReceiptIndianRupee,
    title: "GST invoices, properly",
    body: "Supplier, buyer, consignee, taxes, transport, line items with HSN. GSTIN and PAN validated, not just copied.",
  },
  {
    icon: QrCode,
    title: "E-invoice QR first",
    body: "When a signed IRN QR is on the page, its GSTIN, number, date and total win over anything printed.",
  },
  {
    icon: Landmark,
    title: "Bank statements that add up",
    body: "Every transaction, with the running balance checked row by row against opening and closing.",
  },
  {
    icon: BadgeCheck,
    title: "Payment advice and TDS",
    body: "Payer, payee, UTR and each settled invoice with TDS and deductions, reconciled to the amount paid.",
  },
  {
    icon: ScanText,
    title: "Local OCR, cheaper runs",
    body: "light-ocr reads the page on our servers, so a run costs a text call, not a vision call. Unclear scans fall back automatically.",
  },
  {
    icon: Fingerprint,
    title: "Confidence on every field",
    body: "Each value says where it came from (model, QR, checksum, you) and how sure we are. Review only what needs it.",
  },
  {
    icon: Lock,
    title: "Private by default",
    body: "Files encrypted at rest with AES-256-GCM, GSTIN, PAN and account numbers masked in logs, originals deleted on schedule.",
  },
  {
    icon: Users,
    title: "Built for a team",
    body: "Owner, admin and member roles. Your whole firm works in one account with one monthly allowance.",
  },
  {
    icon: FileSpreadsheet,
    title: "Exports that open cleanly",
    body: "JSON, CSV or Excel with low-confidence cells highlighted and formula injection escaped.",
  },
];

function Features() {
  return (
    <section id="features" className="w-full px-6 lg:px-12 py-24">
      <Reveal className="max-w-2xl">
        <Eyebrow>What he knows</Eyebrow>
        <h2 className="font-display text-4xl font-semibold md:text-5xl">
          Made for Indian paperwork,{" "}
          <span className="text-gold">not adapted to it.</span>
        </h2>
      </Reveal>
      <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((f, i) => (
          <Reveal key={f.title} delay={(i % 3) * 90}>
            <GlassCard lift className="h-full">
              <span className="grid h-11 w-11 place-items-center rounded-2xl bg-primary/20 text-accent ring-1 ring-primary/30">
                <f.icon className="h-5 w-5" />
              </span>
              <h3 className="mt-5 text-lg font-semibold">{f.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                {f.body}
              </p>
            </GlassCard>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

// -- developers -----------------------------------------------------------------------

const SNIPPETS = {
  curl: `curl $BEAR_DOCS_URL/v1/extractions \\
  -H "X-API-Key: $BEAR_DOCS_KEY" \\
  -F file=@invoice.pdf -F doc_type=invoice

# 202 {"id": "doc_019ac…", "status": "queued", …}

curl $BEAR_DOCS_URL/v1/extractions/doc_019ac… \\
  -H "X-API-Key: $BEAR_DOCS_KEY"`,
  python: `import time, httpx

api = httpx.Client(base_url=f"{BEAR_DOCS_URL}/v1",
                   headers={"X-API-Key": KEY})

doc = api.post("/extractions", data={"doc_type": "invoice"},
               files={"file": open("invoice.pdf", "rb")}).json()

while doc["status"] not in ("completed", "failed"):
    time.sleep(2)
    doc = api.get(f"/extractions/{doc['id']}").json()

print(doc["result"]["fields"]["invoice.invoice_total"])`,
  node: `const form = new FormData();
form.append("file", await fs.openAsBlob("invoice.pdf"), "invoice.pdf");
form.append("doc_type", "invoice");

let doc = await fetch(\`\${BASE}/v1/extractions\`, {
  method: "POST", headers: { "X-API-Key": KEY }, body: form,
}).then((r) => r.json());

while (!["completed", "failed"].includes(doc.status)) {
  await new Promise((r) => setTimeout(r, 2000));
  doc = await fetch(\`\${BASE}/v1/extractions/\${doc.id}\`,
    { headers: { "X-API-Key": KEY } }).then((r) => r.json());
}`,
};

const RESPONSE = `{
  "id": "doc_019ac4e1…",
  "status": "completed",
  "result": {
    "engine": "lightocr",
    "fields": {
      "invoice.invoice_number": { "value": "SE/25-26/1741", "confidence": 0.98, "source": "model" },
      "supplier.gstin":         { "value": "27AAPFU0939F1ZV", "confidence": 0.99, "source": "qr" },
      "invoice.invoice_total":  { "value": 11800.0, "confidence": 0.99, "source": "qr" }
    },
    "line_items": [ … ]
  }
}`;

function Developers() {
  const [tab, setTab] = useState<keyof typeof SNIPPETS>("curl");
  return (
    <section id="developers" className="relative w-full px-6 lg:px-12 py-24">
      <div className="grid items-start gap-12 lg:grid-cols-[1fr_1.2fr]">
        <Reveal>
          <Eyebrow>For developers</Eyebrow>
          <h2 className="font-display text-4xl font-semibold md:text-5xl">
            Two calls. That's the integration.
          </h2>
          <p className="mt-5 max-w-lg text-muted-foreground">
            Upload with an API key, poll until it's done. Same fields and
            confidence as the web panel, same monthly allowance. Send an{" "}
            <code className="font-mono text-accent">Idempotency-Key</code> and
            retries never double-charge.
          </p>
          <ul className="mt-8 space-y-3 text-sm">
            {[
              "REST + multipart, works from any language",
              "OpenAPI document and interactive docs",
              "Per-key rate limits, revocable keys",
              "Corrections and exports over the API too",
            ].map((t) => (
              <li key={t} className="flex items-center gap-3">
                <Sparkles className="h-4 w-4 text-gold" /> {t}
              </li>
            ))}
          </ul>
          <Bear
            pose="review"
            bubble="right"
            say="I read the docs. Twice."
            className="mt-10 hidden w-44 lg:block"
          />
        </Reveal>
        <Reveal delay={120}>
          <div className="glass-strong overflow-hidden rounded-3xl">
            <div className="flex items-center gap-1 border-b hairline px-4 pt-3">
              {(Object.keys(SNIPPETS) as (keyof typeof SNIPPETS)[]).map((k) => (
                <button
                  key={k}
                  onClick={() => setTab(k)}
                  className={cn(
                    "rounded-t-xl px-4 py-2 font-mono text-xs transition",
                    tab === k
                      ? "bg-[oklch(0.14_0.04_285)] text-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {k}
                </button>
              ))}
            </div>
            <CodeBlock code={SNIPPETS[tab]} className="rounded-none border-0" />
          </div>
          <p className="mt-6 mb-2 font-mono text-xs uppercase tracking-[0.2em] text-muted-foreground">
            Response
          </p>
          <CodeBlock code={RESPONSE} />
        </Reveal>
      </div>
    </section>
  );
}

// -- plans ---------------------------------------------------------------------------

const PLANS = [
  {
    name: "Free",
    docs: "50",
    note: "Try it on this month's pile",
    cta: "Start free",
  },
  {
    name: "Starter",
    docs: "1,000",
    note: "A CA practice or a growing startup",
    cta: "Start free, upgrade later",
    featured: true,
  },
  {
    name: "Pro",
    docs: "10,000",
    note: "Finance teams and integrations",
    cta: "Talk to us",
  },
];

function Plans() {
  return (
    <section id="pricing" className="w-full px-6 lg:px-12 py-24">
      <Reveal className="mx-auto max-w-2xl text-center">
        <Eyebrow>Plans</Eyebrow>
        <h2 className="font-display text-4xl font-semibold md:text-5xl">
          Pay for documents, not seats.
        </h2>
        <p className="mt-4 text-muted-foreground">
          Every plan has the full panel, the API and your whole team.
        </p>
      </Reveal>
      <div className="mt-14 grid gap-5 md:grid-cols-3">
        {PLANS.map((p, i) => (
          <Reveal key={p.name} delay={i * 90}>
            <GlassCard
              lift
              className={cn(
                "relative flex h-full flex-col",
                p.featured &&
                  "ring-1 ring-gold/50 shadow-[0_30px_80px_-40px_oklch(0.86_0.12_85/0.6)]",
              )}
            >
              {p.featured && (
                <span className="absolute -top-3 left-6 rounded-full bg-gold-grad px-3 py-1 text-xs font-bold text-[oklch(0.25_0.06_60)]">
                  Bear's pick
                </span>
              )}
              <p className="font-mono text-xs uppercase tracking-[0.2em] text-muted-foreground">
                {p.name}
              </p>
              <p className="mt-4 font-display text-5xl font-semibold">
                {p.docs}
              </p>
              <p className="text-sm text-muted-foreground">documents a month</p>
              <p className="mt-6 text-sm">{p.note}</p>
              <ul className="mt-6 space-y-2 text-sm text-muted-foreground">
                <li>All three document types</li>
                <li>Web panel and REST API</li>
                <li>Unlimited team members</li>
              </ul>
              <Link
                to="/login"
                search={{ mode: "signup" }}
                className="mt-auto pt-8"
              >
                {p.featured ? (
                  <GradientButton className="w-full">{p.cta}</GradientButton>
                ) : (
                  <GhostButton className="w-full">{p.cta}</GhostButton>
                )}
              </Link>
            </GlassCard>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

// -- FAQ --------------------------------------------------------------------------------

const FAQ = [
  {
    q: "Do I need my own servers or an IT team?",
    a: "No. Sign up, invite your team and start uploading. If you want to connect your own software, create an API key; there is nothing to install.",
  },
  {
    q: "Where do my documents go?",
    a: "Pages are read by our own OCR first. Only the text goes to the language model that structures it, and only unclear scans are sent as images. Stored files are encrypted, and you can have originals deleted automatically after a set number of days.",
  },
  {
    q: "How accurate is it?",
    a: "Every field comes with a confidence score and the reason for it. GSTINs are checksum-verified, e-invoice QR values override printed ones, and totals and balances are reconciled. Anything below the threshold is flagged for a one-click review.",
  },
  {
    q: "What if I upload the same invoice twice?",
    a: "You get the existing result back. It does not count against your allowance again.",
  },
  {
    q: "Which documents are supported?",
    a: "GST invoices, bank statements and payment advice (remittances), as PDFs, images, Excel or CSV. More types are on the way.",
  },
  {
    q: "Who is the bear?",
    a: "Our head of document intake. He has a cap, a sweater and strong opinions about blurry scans. Click him.",
  },
];

function Faq() {
  return (
    <section
      id="faq"
      className="grid w-full gap-12 px-6 lg:px-12 py-24 md:grid-cols-[1fr_1.4fr]"
    >
      <Reveal>
        <Eyebrow>Questions</Eyebrow>
        <h2 className="font-display text-4xl font-semibold md:text-5xl">
          Asked before you ask.
        </h2>
        <Bear
          pose="read"
          bubble="right"
          say="Ask me anything. About invoices."
          className="mt-10 w-48"
        />
      </Reveal>
      <Reveal delay={100}>
        <Accordion type="single" collapsible className="space-y-3">
          {FAQ.map((f) => (
            <AccordionItem
              key={f.q}
              value={f.q}
              className="glass-strong rounded-2xl border-0 px-5"
            >
              <AccordionTrigger className="text-left text-base font-semibold hover:no-underline">
                {f.q}
              </AccordionTrigger>
              <AccordionContent className="text-muted-foreground">
                {f.a}
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </Reveal>
    </section>
  );
}

// -- closing --------------------------------------------------------------------------

function Closing() {
  const [party, setParty] = useState(0);
  return (
    <section className="w-full px-6 lg:px-12 pb-24">
      <div
        className="glass-strong relative overflow-hidden rounded-[2.5rem] px-8 py-16 md:px-16"
        onMouseEnter={() => setParty((p) => p + 1)}
      >
        <div
          aria-hidden
          className="absolute -right-20 -top-20 h-80 w-80 rounded-full bg-gold/20 blur-[100px]"
        />
        <div className="relative grid items-center gap-10 md:grid-cols-[1.4fr_1fr]">
          <div>
            <h2 className="font-display text-4xl font-semibold md:text-6xl">
              Hand the bear <span className="text-gold">your pile.</span>
            </h2>
            <p className="mt-5 max-w-lg text-lg text-muted-foreground">
              Fifty documents free every month. Set up in the time it takes to
              find last quarter's invoices.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/login" search={{ mode: "signup" }}>
                <GradientButton className="px-7 py-3.5 text-base">
                  Create your account <ArrowRight className="h-4 w-4" />
                </GradientButton>
              </Link>
              <Link to="/login">
                <GhostButton className="px-7 py-3.5 text-base">
                  Log in
                </GhostButton>
              </Link>
            </div>
          </div>
          <Bear
            pose="done"
            celebrate={party}
            bubble="left"
            say="See you inside!"
            className="mx-auto w-60"
          />
        </div>
      </div>
    </section>
  );
}

function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => {
    setLoggedIn(isLoggedIn());
    const f = () => setScrolled(window.scrollY > 20);
    f();
    window.addEventListener("scroll", f, { passive: true });
    return () => window.removeEventListener("scroll", f);
  }, []);
  return (
    <header
      className={cn(
        "fixed inset-x-0 top-0 z-50 transition-all duration-300",
        scrolled && "border-b hairline bg-background/70 backdrop-blur-xl",
      )}
    >
      <nav className="flex w-full items-center justify-between px-6 lg:px-12 py-4">
        <Link to="/">
          <Logo />
        </Link>
        <div className="hidden items-center gap-7 text-sm text-muted-foreground md:flex">
          {[
            ["How it works", "#how-it-works"],
            ["Features", "#features"],
            ["Developers", "#developers"],
            ["Plans", "#pricing"],
            ["FAQ", "#faq"],
          ].map(([label, href]) => (
            <a
              key={href}
              href={href}
              className="transition hover:text-foreground"
            >
              {label}
            </a>
          ))}
        </div>
        <div className="flex items-center gap-3">
          {loggedIn ? (
            <Link to="/dashboard">
              <GradientButton className="px-5 py-2">Open panel</GradientButton>
            </Link>
          ) : (
            <>
              <Link
                to="/login"
                className="hidden text-sm text-muted-foreground transition hover:text-foreground sm:inline"
              >
                Log in
              </Link>
              <Link to="/login" search={{ mode: "signup" }}>
                <GradientButton className="px-5 py-2">
                  Start free
                </GradientButton>
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

function Footer() {
  return (
    <footer className="border-t hairline">
      <div className="flex w-full flex-wrap items-center justify-between gap-6 px-6 lg:px-12 py-10 text-sm text-muted-foreground">
        <Logo />
        <p className="flex items-center gap-2">
          <Building2 className="h-4 w-4" /> OCR by light-ocr (Apache-2.0)
        </p>
        <p>© {new Date().getFullYear()} Bear Docs</p>
      </div>
    </footer>
  );
}

function Landing() {
  return (
    <div className="grain relative">
      <Nav />
      <main className="relative z-10">
        <Hero />
        <WorksWith />
        <DayWithTheBear />
        <Features />
        <Developers />
        <Plans />
        <Faq />
        <Closing />
      </main>
      <Footer />
    </div>
  );
}
