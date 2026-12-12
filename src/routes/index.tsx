import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useState, type ReactNode } from "react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Bear } from "@/components/bear/Bear";
import { Logo, ThemeToggle, buttonClass } from "@/components/brand/ui";
import { ReadingInvoice } from "@/components/landing/ReadingInvoice";
import { isLoggedIn } from "@/lib/api";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Bear Docs: GST invoices in, clean data out" },
      {
        name: "description",
        content:
          "Bear Docs reads GST invoices and e-invoices, runs the checks an accountant would, and gives you JSON, CSV or Excel. A web panel for your team, a REST API for your software.",
      },
      { property: "og:title", content: "Bear Docs" },
      {
        property: "og:description",
        content: "GST invoices and e-invoices, read and checked.",
      },
    ],
  }),
  component: Landing,
});

/** Page gutters, shared by every band so edges line up down the page. */
const GUTTER = "px-6 md:px-10 xl:px-16";

function useLoggedIn() {
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => setLoggedIn(isLoggedIn()), []);
  return loggedIn;
}

// -- nav ------------------------------------------------------------------------------

const NAV_LINKS: [string, string][] = [
  ["How it works", "#how-it-works"],
  ["What it checks", "#checks"],
  ["API", "#api"],
  ["Plans", "#plans"],
  ["Questions", "#questions"],
];

function Nav() {
  const loggedIn = useLoggedIn();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const f = () => setScrolled(window.scrollY > 8);
    f();
    window.addEventListener("scroll", f, { passive: true });
    return () => window.removeEventListener("scroll", f);
  }, []);

  return (
    <header
      className={cn(
        "sticky top-0 z-50 border-b transition-colors duration-200",
        scrolled
          ? "border-rule bg-ledger/85 backdrop-blur-md"
          : "border-transparent bg-ledger",
      )}
    >
      <nav
        className={cn("flex h-16 items-center justify-between gap-6", GUTTER)}
        aria-label="Main"
      >
        <Link to="/" aria-label="Bear Docs home">
          <Logo />
        </Link>
        <div className="hidden items-center gap-8 text-[14px] text-pencil md:flex">
          {NAV_LINKS.map(([label, href]) => (
            <a
              key={href}
              href={href}
              className="transition-colors hover:text-ink"
            >
              {label}
            </a>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <ThemeToggle />
          {loggedIn ? (
            <Link to="/dashboard" className={buttonClass("primary", "sm")}>
              Open your panel
            </Link>
          ) : (
            <>
              <Link to="/login" className={buttonClass("quiet", "sm")}>
                Log in
              </Link>
              <Link
                to="/login"
                search={{ mode: "signup" }}
                className={buttonClass("primary", "sm")}
              >
                Start free
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

// -- hero ---------------------------------------------------------------------------------

function Hero() {
  const loggedIn = useLoggedIn();
  return (
    <section
      className={cn("overflow-x-clip pt-12 pb-24 md:pt-20 lg:pb-32", GUTTER)}
    >
      <h1 className="animate-rise text-[52px] leading-[0.94] font-semibold tracking-[-0.03em] sm:text-[88px] lg:text-[112px] xl:text-[136px]">
        Invoices in.
        <br />
        Clean data out.
      </h1>
      <div className="mt-10 grid gap-x-16 gap-y-8 md:mt-14 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
        <div className="max-w-[38rem]">
          <p className="text-[18px] leading-relaxed text-pencil md:text-[19px]">
            Bear Docs reads GST invoices and e-invoices, runs the checks an
            accountant would, and hands you JSON, CSV or Excel. Your team works
            in the web panel; your software uses the API.
          </p>
        </div>
        <div className="lg:text-right">
          <div className="flex flex-wrap items-center gap-3 lg:justify-end">
            {loggedIn ? (
              <Link to="/extract" className={buttonClass("primary", "lg")}>
                Upload a document
              </Link>
            ) : (
              <Link
                to="/login"
                search={{ mode: "signup" }}
                className={buttonClass("primary", "lg")}
              >
                Start free
              </Link>
            )}
            <a href="#api" className={buttonClass("secondary", "lg")}>
              See the API
            </a>
          </div>
          <p className="mt-4 text-[14px] text-pencil">
            50 invoices a month free. No card needed.
          </p>
        </div>
      </div>
      <ReadingInvoice className="mt-16 md:mt-24" />
    </section>
  );
}

// -- works with -------------------------------------------------------------------------------

const WORKS_WITH = [
  "Tally Prime",
  "Zoho Books",
  "Excel",
  "Google Sheets",
  "ERPNext",
  "Busy",
  "Marg ERP",
  "QuickBooks",
];

function WorksWith() {
  return (
    <section
      aria-label="Works with"
      className={cn(
        "flex flex-wrap items-baseline gap-x-8 gap-y-3 border-y border-rule py-6 text-[14px]",
        GUTTER,
      )}
    >
      <p className="text-pencil">Exports import cleanly into</p>
      <ul className="flex flex-wrap gap-x-7 gap-y-2 font-medium text-ink/85">
        {WORKS_WITH.map((n) => (
          <li key={n}>{n}</li>
        ))}
        <li className="text-pencil">and your own software</li>
      </ul>
    </section>
  );
}

// -- section heading ------------------------------------------------------------------------------

function SectionHead({
  title,
  lead,
  aside,
}: {
  title: ReactNode;
  lead?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-12 gap-y-6">
      <div className="max-w-[40rem]">
        <h2 className="text-[36px] leading-[1.02] font-semibold tracking-[-0.025em] md:text-[52px] xl:text-[60px]">
          {title}
        </h2>
        {lead && (
          <p className="mt-4 max-w-[56ch] text-[17px] leading-relaxed text-pencil">
            {lead}
          </p>
        )}
      </div>
      {aside}
    </div>
  );
}

// -- how it works ---------------------------------------------------------------------------------

const STEPS = [
  {
    title: "Upload",
    body: "PDFs, phone photos and scans, up to 30 MB and 100 pages each. An invoice you've sent before returns its first result, free.",
    detail: ["PDF, JPG, PNG", "Up to 30 MB", "100 pages"],
  },
  {
    title: "Read",
    body: "light-ocr reads every page on our servers. Only text goes on to the language model, and blurry scans get a second, stronger read.",
    detail: ["light-ocr on our servers", "Second read for blurry scans"],
  },
  {
    title: "Check",
    body: "Eleven cross-checks, from GSTIN check characters to whether the total adds up. A value that fails one is flagged, with the reason.",
    detail: ["11 checks", "Every flag gives its reason"],
  },
  {
    title: "Export",
    body: "Fix anything highlighted, then download JSON, CSV or Excel, or fetch the result over the API. Every correction is kept.",
    detail: ["JSON", "CSV", "Excel", "REST API"],
  },
];

// -- the panel --------------------------------------------------------------------------------------------------------

const PANEL_POINTS = [
  [
    "Only the doubtful values are lit",
    "Anything read below 80% confidence is highlighted, with the reason from the checks beside it.",
  ],
  [
    "Fix it where it sits",
    "Click a value, type, move on. The original stays on record, and exports use your correction.",
  ],
  [
    "Out to Excel, CSV or JSON",
    "One click per invoice, or let your software fetch the same data over the API.",
  ],
] as const;

function Panel() {
  return (
    <section
      className={cn(
        "overflow-x-clip border-t border-rule py-24 md:py-32",
        GUTTER,
      )}
    >
      <div className="grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:items-end">
        <h2 className="max-w-[16ch] text-[36px] leading-[1.02] font-semibold tracking-[-0.025em] md:text-[52px] xl:text-[60px]">
          Your team checks the few values that need it.
        </h2>
        <p className="max-w-[54ch] text-[17px] leading-relaxed text-pencil">
          Every invoice opens as a ledger of what was read, with a confidence on
          each value and the result of every check. Most invoices need nothing.
          The rest take seconds.
        </p>
      </div>

      <figure className="relative mt-14">
        <div
          aria-hidden
          className="pointer-events-none absolute -inset-x-10 -bottom-10 top-20 -z-10 rounded-[40px] bg-[radial-gradient(60%_60%_at_50%_40%,rgb(110_35_80/0.10),transparent)] dark:bg-[radial-gradient(60%_60%_at_50%_40%,rgb(212_138_181/0.12),transparent)]"
        />
        <div className="overflow-hidden rounded-xl border border-rule-strong bg-sheet shadow-lift">
          <div className="flex items-center gap-2 border-b border-rule bg-ledger/70 px-4 py-2.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rule-strong" />
            <span className="h-2.5 w-2.5 rounded-full bg-rule-strong" />
            <span className="h-2.5 w-2.5 rounded-full bg-rule-strong" />
            <span className="mx-auto rounded-md border border-rule bg-sheet px-3 py-0.5 font-mono text-[11.5px] text-pencil">
              Bear Docs / Documents / SE/25-26/1743
            </span>
          </div>
          <img
            src="/product/review-light.webp"
            alt="An invoice in the Bear Docs panel: the supplier, buyer, date and total at the top, values to check highlighted in yellow, and two flagged checks with their reasons."
            width={2160}
            height={1290}
            loading="lazy"
            className="block w-full dark:hidden"
          />
          <img
            src="/product/review-dark.webp"
            alt=""
            aria-hidden
            width={2160}
            height={1290}
            loading="lazy"
            className="hidden w-full dark:block"
          />
        </div>
        <figcaption className="mt-10 grid gap-8 md:grid-cols-3">
          {PANEL_POINTS.map(([t, b]) => (
            <div key={t} className="border-t-2 border-plum pt-4">
              <p className="text-[15px] font-semibold">{t}</p>
              <p className="mt-1.5 text-[14px] leading-relaxed text-pencil">
                {b}
              </p>
            </div>
          ))}
        </figcaption>
      </figure>
    </section>
  );
}

function HowItWorks() {
  return (
    <section
      id="how-it-works"
      className={cn(
        "grid scroll-mt-16 gap-x-16 gap-y-12 py-24 md:py-32 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]",
        GUTTER,
      )}
    >
      <div className="lg:sticky lg:top-28 lg:self-start">
        <SectionHead
          title="One invoice, four stops"
          lead="You only look at the values that need you. Everything else is read and checked before you open it."
        />
      </div>
      <ol className="border-t border-ink">
        {STEPS.map((s, i) => (
          <li
            key={s.title}
            className="group grid grid-cols-[3.5rem_minmax(0,1fr)] gap-x-6 border-b border-rule py-8 transition-colors duration-200 hover:border-ink/40 md:grid-cols-[5.5rem_minmax(0,1fr)] md:py-10"
          >
            <span
              aria-hidden
              className="font-display text-[44px] leading-none font-medium tracking-[-0.04em] text-rule-strong transition-colors duration-300 group-hover:text-plum md:text-[64px]"
            >
              {i + 1}
            </span>
            <div>
              <h3 className="text-[24px] leading-tight font-semibold tracking-[-0.015em] md:text-[28px]">
                <span className="sr-only">Step {i + 1}: </span>
                {s.title}
              </h3>
              <p className="mt-3 max-w-[54ch] text-[16px] leading-relaxed text-pencil">
                {s.body}
              </p>
              <ul className="mt-5 flex flex-wrap gap-2">
                {s.detail.map((d) => (
                  <li
                    key={d}
                    className="rounded-md border border-rule-strong px-2 py-1 font-mono text-[12px] text-ink/80"
                  >
                    {d}
                  </li>
                ))}
              </ul>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

// -- what it checks ----------------------------------------------------------------------------------

const READS: [string, string][] = [
  ["Parties", "Supplier, buyer and consignee, with GSTIN, PAN and address."],
  ["Invoice header", "Number, date, PO reference, freight and other charges."],
  [
    "Line items",
    "Description, HSN, quantity, unit, price, discount and tax rates.",
  ],
  ["E-invoice", "The IRN and signed QR, read before anything printed."],
  [
    "Transport",
    "Transporter, vehicle number and the e-way bill, when attached.",
  ],
  ["Signature", "Whether it is signed, stamped or digitally signed."],
];

const CHECKS: { group: string; rows: [string, string][] }[] = [
  {
    group: "Identity",
    rows: [
      [
        "GSTIN is valid",
        "Each GSTIN has the right format and check character.",
      ],
      [
        "PAN matches GSTIN",
        "A party's PAN is characters 3 to 12 of its GSTIN.",
      ],
    ],
  },
  {
    group: "Tax",
    rows: [
      [
        "Tax type matches the states",
        "CGST and SGST within one state, IGST across states.",
      ],
      [
        "CGST equals SGST",
        "The two halves of intra-state tax use the same rate.",
      ],
      [
        "HSN codes are well formed",
        "Every HSN or SAC code has 4, 6 or 8 digits.",
      ],
    ],
  },
  {
    group: "Arithmetic",
    rows: [
      [
        "Each line adds up",
        "Quantity times unit price, less discount, gives the amount.",
      ],
      ["Lines fit the total", "Line amounts never exceed the invoice total."],
      [
        "The total adds up",
        "Lines plus charges plus GST give the invoice total.",
      ],
    ],
  },
  {
    group: "Dates and documents",
    rows: [
      ["Dates can be read", "Every printed date is a real calendar date."],
      [
        "Invoice date is plausible",
        "Not before GST began on 1 July 2017, and not in the future.",
      ],
      [
        "E-way bill matches",
        "The attached e-way bill names this invoice, supplier and amount.",
      ],
    ],
  },
];

function Checks() {
  return (
    <section
      id="checks"
      className={cn(
        "scroll-mt-16 border-y border-rule bg-sheet py-24 md:py-32",
        GUTTER,
      )}
    >
      <SectionHead
        title="Eleven checks on every invoice"
        lead="The checks an accountant runs by hand. When a value fails one, it is highlighted for review with the reason, so you never sign off on a number nobody verified."
      />
      <div className="mt-14 grid gap-x-16 gap-y-14 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <div>
          <h3 className="border-b-2 border-ink pb-3 text-[15px] font-semibold">
            What it reads
          </h3>
          <dl>
            {READS.map(([t, d]) => (
              <div key={t} className="border-b border-rule py-4">
                <dt className="text-[15px] font-medium">{t}</dt>
                <dd className="mt-1 text-[14.5px] leading-relaxed text-pencil">
                  {d}
                </dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h3 className="border-b-2 border-ink pb-3 text-[15px] font-semibold">
            What it checks
          </h3>
          {CHECKS.map((g) => (
            <div
              key={g.group}
              className="grid gap-x-8 border-b border-rule py-4 sm:grid-cols-[9rem_minmax(0,1fr)]"
            >
              <p className="pt-px text-[13px] font-medium text-pencil">
                {g.group}
              </p>
              <ul className="space-y-3">
                {g.rows.map(([t, d]) => (
                  <li
                    key={t}
                    className="grid gap-x-6 sm:grid-cols-[minmax(0,13rem)_minmax(0,1fr)]"
                  >
                    <span className="flex items-start gap-2 text-[15px] font-medium">
                      <svg
                        viewBox="0 0 16 16"
                        className="mt-1 h-3.5 w-3.5 shrink-0 text-tick"
                        aria-hidden
                      >
                        <path
                          d="M3 8.5l3.2 3L13 4.5"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      </svg>
                      {t}
                    </span>
                    <span className="pl-5.5 text-[14.5px] leading-relaxed text-pencil sm:pl-0">
                      {d}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <p className="mt-4 text-[13.5px] text-pencil">
            Rounding is allowed for: ₹1 or 1% on a line, 2% (and at least ₹5) on
            the invoice.
          </p>
        </div>
      </div>
    </section>
  );
}

// -- API ----------------------------------------------------------------------------------------------

const SNIPPETS = {
  curl: `curl $BEAR_DOCS_URL/v1/extractions \\
  -H "X-API-Key: $BEAR_DOCS_KEY" \\
  -F file=@invoice.pdf -F doc_type=invoice

# 202 {"id": "doc_019ac…", "status": "queued"}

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
    "fields": {
      "invoice.invoice_number": {
        "value": "SE/25-26/1741", "confidence": 0.98, "source": "model"
      },
      "supplier.gstin": {
        "value": "33AAPFU0939F1Z2", "confidence": 0.99, "source": "qr"
      },
      "invoice.invoice_total": {
        "value": 11800.0, "confidence": 0.99, "source": "qr"
      }
    },
    "line_items": [ … ]
  }
}`;

function Api() {
  const [tab, setTab] = useState<keyof typeof SNIPPETS>("curl");
  return (
    <section
      id="api"
      className={cn("scroll-mt-16 border-t border-rule py-24 md:py-32", GUTTER)}
    >
      <div className="grid items-start gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="max-w-[34rem]">
          <h2 className="text-[36px] leading-[1.02] font-semibold tracking-[-0.025em] md:text-[52px] xl:text-[60px]">
            Two calls to integrate
          </h2>
          <p className="mt-4 text-[17px] leading-relaxed text-pencil">
            Upload with an API key, then fetch the result. You get the same
            fields and confidence scores as the web panel, from the same monthly
            allowance.
          </p>
          <ul className="mt-8 border-t border-rule text-[15px]">
            {[
              ["Any language", "Plain REST with multipart upload."],
              [
                "No double charges",
                "Sending the same file again returns its first result.",
              ],
              [
                "Your keys",
                "Create one per system; revoke any of them at any time.",
              ],
              [
                "Everything else too",
                "Corrections and exports work over the API.",
              ],
            ].map(([t, d]) => (
              <li key={t} className="flex gap-4 border-b border-rule py-3.5">
                <span className="w-32 shrink-0 font-medium sm:w-40">{t}</span>
                <span className="text-pencil">{d}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="overflow-hidden rounded-lg bg-night text-[#e9e1ec] shadow-lift">
          <div className="flex items-center justify-between border-b border-white/10 px-2">
            <div className="flex" role="tablist" aria-label="Language">
              {(Object.keys(SNIPPETS) as (keyof typeof SNIPPETS)[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  role="tab"
                  aria-selected={tab === k}
                  onClick={() => setTab(k)}
                  className={cn(
                    "relative px-4 py-3 font-mono text-[12.5px] transition-colors",
                    tab === k
                      ? "text-white after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:bg-highlight"
                      : "text-white/55 hover:text-white/85",
                  )}
                >
                  {k}
                </button>
              ))}
            </div>
            <span className="hidden pr-3 font-mono text-[12px] text-white/45 sm:inline">
              POST /v1/extractions
            </span>
          </div>
          <pre className="overflow-x-auto p-6 font-mono text-[12.5px] leading-[1.75]">
            <code>{SNIPPETS[tab]}</code>
          </pre>
          <div className="border-t border-white/10 px-6 pt-4 text-[12.5px] text-white/55">
            Response
          </div>
          <pre className="overflow-x-auto px-6 pt-2 pb-6 font-mono text-[12.5px] leading-[1.75]">
            <code>{RESPONSE}</code>
          </pre>
        </div>
      </div>
    </section>
  );
}

// -- plans ---------------------------------------------------------------------------------------------------

const PLANS = [
  {
    name: "Free",
    docs: "50",
    who: "Try it on this month's pile.",
    cta: "Start free",
  },
  {
    name: "Starter",
    docs: "1,000",
    who: "A CA practice or a growing business.",
    cta: "Start free, upgrade later",
    featured: true,
  },
  {
    name: "Pro",
    docs: "10,000",
    who: "Finance teams and software integrations.",
    cta: "Start free, upgrade later",
  },
];

function Plans() {
  return (
    <section
      id="plans"
      className={cn("scroll-mt-16 border-t border-rule py-24 md:py-32", GUTTER)}
    >
      <SectionHead
        title="Pay for invoices, not seats"
        lead="Every plan includes the full web panel, the API and your whole team."
      />
      <div className="sheet mt-14 grid overflow-hidden rounded-lg md:grid-cols-3">
        {PLANS.map((p) => (
          <div
            key={p.name}
            className={cn(
              "relative flex flex-col border-rule p-8 not-last:border-b md:not-last:border-r md:not-last:border-b-0",
              p.featured && "bg-plum-wash/45",
            )}
          >
            {p.featured && (
              <span
                aria-hidden
                className="absolute inset-x-0 top-0 h-[3px] bg-plum"
              />
            )}
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="text-[17px] font-semibold">{p.name}</h3>
              {p.featured && (
                <span className="text-[13px] font-medium text-plum">
                  Most teams start here
                </span>
              )}
            </div>
            <p className="tabular mt-8 font-display text-[64px] leading-none font-semibold tracking-[-0.045em] md:text-[72px]">
              {p.docs}
            </p>
            <p className="mt-2 text-[14px] text-pencil">invoices a month</p>
            <p className="mt-6 text-[15px]">{p.who}</p>
            <Link
              to="/login"
              search={{ mode: "signup" }}
              className={buttonClass(
                p.featured ? "primary" : "secondary",
                "md",
                "mt-8 w-full",
              )}
            >
              {p.cta}
            </Link>
          </div>
        ))}
      </div>
      <p className="mt-5 text-[14px] text-pencil">
        The web panel, the API, every check and unlimited team members on every
        plan.
      </p>
    </section>
  );
}

// -- questions --------------------------------------------------------------------------------------------------

const FAQ = [
  {
    q: "Do I need my own servers or an IT team?",
    a: "No. Sign up, invite your team and start uploading. To connect your own software, create an API key. There is nothing to install.",
  },
  {
    q: "Where do my documents go?",
    a: "Pages are read by our own OCR first. Only the text goes to the language model that structures it, and only unclear scans are sent as images. Stored files are encrypted with AES-256-GCM, and originals can be deleted automatically after a set number of days.",
  },
  {
    q: "How accurate is it?",
    a: "Every value comes with a confidence score and where it came from. Eleven cross-checks run on each invoice, e-invoice QR values override printed ones, and any value that fails a check is highlighted for you to confirm.",
  },
  {
    q: "What happens if I upload the same invoice twice?",
    a: "You get the existing result back, and it isn't counted against your allowance again.",
  },
  {
    q: "Which documents and formats can I upload?",
    a: "GST tax invoices and e-invoices, with the e-way bill page if it's attached. Send PDFs, phone photos or scans, up to 30 MB and 100 pages per file.",
  },
  {
    q: "Can I fix a value the model got wrong?",
    a: "Yes. Open the document, change the value in the review screen and save. Corrections are kept with an audit trail, and every export uses them.",
  },
];

function Questions() {
  return (
    <section
      id="questions"
      className={cn(
        "grid scroll-mt-16 gap-x-16 gap-y-10 border-t border-rule py-24 md:py-32 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]",
        GUTTER,
      )}
    >
      <div>
        <h2 className="text-[36px] leading-[1.02] font-semibold tracking-[-0.025em] md:text-[52px] xl:text-[60px]">
          Questions
        </h2>
        <p className="mt-4 max-w-[40ch] text-[17px] leading-relaxed text-pencil">
          The short answers to what accountants ask us most before they sign up.
        </p>
      </div>
      <Accordion type="single" collapsible className="border-t border-rule">
        {FAQ.map((f) => (
          <AccordionItem key={f.q} value={f.q}>
            <AccordionTrigger>{f.q}</AccordionTrigger>
            <AccordionContent>{f.a}</AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    </section>
  );
}

// -- closing ----------------------------------------------------------------------------------------------------------

function Closing() {
  return (
    <section className="theme-night ruled [--rule-tint:rgb(255_255_255/4%)]">
      <div
        className={cn(
          "grid items-end gap-10 pt-20 md:grid-cols-[minmax(0,1fr)_auto] md:pt-24",
          GUTTER,
        )}
      >
        <div className="pb-20 md:pb-24">
          <h2 className="max-w-[14ch] text-[44px] leading-[0.98] font-semibold tracking-[-0.03em] md:text-[72px] xl:text-[88px]">
            Hand over this month's pile.
          </h2>
          <p className="mt-5 max-w-[48ch] text-[17px] leading-relaxed text-ink/70">
            Fifty invoices free every month, no card needed. Setting up takes
            less time than finding last quarter's invoices.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <Link
              to="/login"
              search={{ mode: "signup" }}
              className={buttonClass(
                "primary",
                "lg",
                "bg-highlight text-[#1a1220] hover:bg-[#f7df6e] hover:shadow-[0_8px_24px_-8px_rgb(243_213_78/45%)]",
              )}
            >
              Create your account
            </Link>
            <Link to="/login" className={buttonClass("secondary", "lg")}>
              Log in
            </Link>
          </div>
        </div>
        <Bear pose="done" glow={false} className="mx-auto -mb-1 w-48 md:w-60" />
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer
      className={cn(
        "theme-night flex flex-wrap border-t border-rule items-center justify-between gap-x-10 gap-y-6 py-10 text-[14px] text-pencil",
        GUTTER,
      )}
    >
      <Logo />
      <nav className="flex flex-wrap gap-x-7 gap-y-2" aria-label="Footer">
        {NAV_LINKS.map(([label, href]) => (
          <a key={href} href={href} className="hover:text-ink">
            {label}
          </a>
        ))}
        <Link to="/login" className="hover:text-ink">
          Log in
        </Link>
      </nav>
      <p>
        OCR by light-ocr (Apache-2.0). © {new Date().getFullYear()} Bear Docs
      </p>
    </footer>
  );
}

function Landing() {
  return (
    <div className="min-h-screen">
      <Nav />
      <main>
        <Hero />
        <WorksWith />
        <HowItWorks />
        <Panel />
        <Checks />
        <Api />
        <Plans />
        <Questions />
        <Closing />
      </main>
      <Footer />
    </div>
  );
}
