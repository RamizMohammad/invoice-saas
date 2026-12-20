import { useState, type ReactNode } from "react";
import {
  Building2,
  Code2,
  FileStack,
  Gauge,
  History,
  KeyRound,
  Lock,
  QrCode,
  ScanText,
  Trash2,
  Users,
  X,
  Check,
  Download,
  FileText,
} from "lucide-react";
import { cn } from "@/lib/utils";
import review from "@/assets/site/review.webp";
import overview from "@/assets/site/overview.webp";

/*
 * The selling sections of the website, between the hero and the plans:
 * facts strip, the product itself, before and after, who it is for, and how
 * documents are kept safe. Every claim here is something the product does today.
 */

const WRAP = "mx-auto max-w-[1280px]";
const PAD = "px-5 md:px-10 xl:px-[72px]";
const H2 =
  "text-[34px] leading-[1.04] font-extrabold tracking-[-0.035em] md:text-[52px]";

// -- facts, right under the hero ---------------------------------------------------------

const FACTS = [
  {
    icon: FileStack,
    title: "100 pages a file",
    body: "PDFs, scans and phone photos, a whole folder at once.",
  },
  {
    icon: Gauge,
    title: "A score on every value",
    body: "You see how sure the read is, and where it came from.",
  },
  {
    icon: QrCode,
    title: "E-invoice QR first",
    body: "Signed QR values win over what is printed on the page.",
  },
  {
    icon: Lock,
    title: "AES-256 at rest",
    body: "Stored files are encrypted. Originals can delete themselves.",
  },
];

export function ProofBar() {
  return (
    <section className={cn("border-b border-rule bg-ledger", PAD)}>
      <ul
        className={cn(
          WRAP,
          "grid gap-x-10 gap-y-7 py-10 sm:grid-cols-2 lg:grid-cols-4",
        )}
      >
        {FACTS.map((f) => (
          <li key={f.title} className="flex gap-4">
            <span className="grid size-11 shrink-0 place-items-center rounded-[12px] bg-[var(--s-soft)] text-[var(--s-accent)]">
              <f.icon className="size-5" strokeWidth={2.2} />
            </span>
            <span>
              <span className="block text-[17px] font-bold">{f.title}</span>
              <span className="mt-1 block text-[14.5px] leading-snug text-pencil">
                {f.body}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// -- the product itself ---------------------------------------------------------------------

const VIEWS = [
  {
    id: "review",
    tab: "Review an invoice",
    src: review,
    alt: "The Bear Docs review screen: the original invoice beside its values, three values highlighted to check, and the list of checks with one failing line.",
    points: [
      [
        "The original, right beside the values",
        "No switching windows. Zoom into the page while you read the numbers.",
      ],
      [
        "Only the doubtful values light up",
        "Anything read below the confidence line, or failing a check, is marked. The rest you can trust.",
      ],
      [
        "Checks that explain themselves",
        "Not just a red flag: “Line 3: 6 × 720 is 4,320, not 4,400.”",
      ],
    ],
  },
  {
    id: "overview",
    tab: "See the month",
    src: overview,
    alt: "The Bear Docs overview: invoices waiting for review, value and GST of the month, checks passed and typing time saved.",
    points: [
      [
        "What's waiting on you, first",
        "Open the next invoice that needs a look in one click.",
      ],
      [
        "The month in numbers",
        "Invoice value, GST, checks passed and the typing your team didn't do.",
      ],
      [
        "Export the month",
        "Excel, CSV or JSON for everything you've reviewed, corrections included.",
      ],
    ],
  },
] as const;

export function Showcase() {
  const [at, setAt] = useState(0);
  const view = VIEWS[at]!;
  return (
    <section id="product" className={cn("scroll-mt-20 py-[110px]", PAD)}>
      <div className={WRAP}>
        <div className="flex flex-wrap items-end justify-between gap-8">
          <h2 className={cn(H2, "max-w-[13em]")}>
            Your team checks three values, not three hundred.
          </h2>
          <div
            role="tablist"
            aria-label="Screens"
            className="inline-flex rounded-full border border-rule bg-sheet p-1"
          >
            {VIEWS.map((v, i) => (
              <button
                key={v.id}
                role="tab"
                type="button"
                aria-selected={i === at}
                onClick={() => setAt(i)}
                className={cn(
                  "h-10 rounded-full px-5 text-[15px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-plum",
                  i === at
                    ? "bg-[var(--s-accent)] text-[var(--s-accent-ink)]"
                    : "text-pencil hover:text-ink",
                )}
              >
                {v.tab}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-12 grid items-center gap-12 lg:grid-cols-[minmax(0,4fr)_minmax(0,9fr)]">
          <ol className="grid gap-7">
            {view.points.map(([title, body], i) => (
              <li key={title} className="flex gap-4">
                <span className="grid size-8 shrink-0 place-items-center rounded-full bg-[var(--s-soft)] text-[14px] font-bold text-[var(--s-accent)]">
                  {i + 1}
                </span>
                <span>
                  <span className="block text-[18px] font-bold leading-snug">
                    {title}
                  </span>
                  <span className="mt-1.5 block leading-[1.55] text-pencil">
                    {body}
                  </span>
                </span>
              </li>
            ))}
          </ol>

          {/* the screen, in a browser window */}
          <figure className="relative">
            <div className="overflow-hidden rounded-[16px] border border-[var(--s-panel-line)] bg-[var(--s-panel)] shadow-[0_2px_4px_rgb(28_16_32/.12),0_40px_80px_-40px_rgb(28_16_32/.6)]">
              <div className="flex items-center gap-2 px-4 py-3">
                <span className="size-3 rounded-full bg-[#ff6159]" />
                <span className="size-3 rounded-full bg-[#ffbd2e]" />
                <span className="size-3 rounded-full bg-[#28c941]" />
                <span className="ml-3 flex-1 truncate text-center text-[12.5px] font-medium text-[var(--s-panel-muted)]">
                  Bear Docs, {view.tab.toLowerCase()}
                </span>
              </div>
              <img
                key={view.id}
                src={view.src}
                alt={view.alt}
                width={2040}
                height={1230}
                loading="lazy"
                className="block aspect-[1360/820] w-full animate-in fade-in duration-300"
              />
            </div>
          </figure>
        </div>
      </div>
    </section>
  );
}

// -- before and after ----------------------------------------------------------------------------

const BY_HAND = [
  "Type every line into Tally or Excel",
  "Add each invoice up again on a calculator",
  "Look up GSTINs one at a time",
  "Find the typo after the return is filed",
];
const WITH_BEAR = [
  "Drop the folder. Values come back in seconds",
  "Totals, tax and GSTINs are checked for you",
  "Open only the invoices that need a look",
  "Export the month to Excel, CSV or JSON",
];

export function BeforeAfter() {
  return (
    <section className={cn("py-[100px]", PAD)}>
      <div className={WRAP}>
        <h2 className={cn(H2, "max-w-[14em]")}>
          Month-end, without the typing.
        </h2>
        <div className="mt-12 grid gap-5 lg:grid-cols-2">
          <div className="rounded-[22px] border border-rule bg-sheet p-8 md:p-10">
            <p className="text-[15px] font-semibold text-pencil">By hand</p>
            <ul className="mt-6 grid gap-4">
              {BY_HAND.map((t) => (
                <li key={t} className="flex gap-3.5 text-[17px] text-pencil">
                  <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-[#f6dcd8] text-[#b42318] dark:bg-[#3a1715] dark:text-[#ff9c8f]">
                    <X className="size-3.5" strokeWidth={3} />
                  </span>
                  {t}
                </li>
              ))}
            </ul>
          </div>
          <div className="relative overflow-hidden rounded-[22px] border border-[var(--s-panel-line)] bg-[var(--s-panel)] text-[var(--s-panel-ink)] p-8 shadow-[0_30px_60px_-32px_rgb(28_16_32/.6)] md:p-10">
            <p className="text-[15px] font-semibold text-[#e0a9c9]">
              With Bear Docs
            </p>
            <ul className="relative z-[1] mt-6 grid gap-4">
              {WITH_BEAR.map((t) => (
                <li key={t} className="flex gap-3.5 text-[17px] font-medium">
                  <span className="gloss-tick mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-white">
                    <Check className="size-3.5" strokeWidth={3} />
                  </span>
                  {t}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}

// -- who it's for ----------------------------------------------------------------------------------

const FOR = [
  {
    icon: Building2,
    who: "CA practices",
    line: "Every client's purchase invoices, read and checked before GST filing.",
    points: [
      "One login for the whole office",
      "Pay per invoice, not per seat",
      "Corrections kept with an audit trail",
    ],
  },
  {
    icon: Users,
    who: "Finance teams",
    line: "Vendor bills into your books without anyone retyping them.",
    points: [
      "A review queue for what needs a look",
      "Mark invoices reviewed as you go",
      "Same invoice twice? You get the first result back",
    ],
  },
  {
    icon: Code2,
    who: "Software teams",
    line: "Add invoice reading to your ERP or app with one call.",
    points: [
      "REST API with an API key",
      "JSON with a confidence score per value",
      "The result of every check, passes included",
    ],
  },
];

export function ForWho() {
  return (
    <section className={cn("py-[100px]", PAD)}>
      <div className={WRAP}>
        <h2 className={cn(H2, "max-w-[14em]")}>
          Built for the people who close the books.
        </h2>
        <div className="mt-12 grid gap-5 md:grid-cols-3">
          {FOR.map((f) => (
            <div
              key={f.who}
              className="flex flex-col rounded-[20px] border border-rule bg-ledger p-7 transition-colors hover:border-rule-strong"
            >
              <span className="grid size-12 place-items-center rounded-[14px] bg-[var(--s-soft)] text-[var(--s-accent)]">
                <f.icon className="size-[22px]" strokeWidth={2.1} />
              </span>
              <h3 className="mt-6 text-[22px] font-extrabold tracking-[-0.02em]">
                {f.who}
              </h3>
              <p className="mt-2 leading-[1.55] text-pencil">{f.line}</p>
              <ul className="mt-6 grid gap-2.5 border-t border-rule pt-5 text-[15px]">
                {f.points.map((p) => (
                  <li key={p} className="flex gap-2.5">
                    <Check
                      className="mt-0.5 size-4 shrink-0 text-tick"
                      strokeWidth={3}
                    />
                    {p}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

// -- how documents are kept ------------------------------------------------------------------------

const SAFE = [
  {
    icon: ScanText,
    title: "Read by our own OCR",
    body: "Only the text goes on to the model that structures it. Images are sent only for scans too unclear to read.",
  },
  {
    icon: Lock,
    title: "Encrypted at rest",
    body: "Stored files are encrypted with AES-256-GCM.",
  },
  {
    icon: Trash2,
    title: "Delete on a timer",
    body: "Set how many days originals are kept, and they are removed after that.",
  },
  {
    icon: History,
    title: "Every change on record",
    body: "Corrections are kept with an audit trail, and every export uses them.",
  },
  {
    icon: KeyRound,
    title: "Keys you control",
    body: "Create and revoke API keys yourself. Each team member has their own login.",
  },
];

export function Trust() {
  return (
    <section className={cn("py-[100px]", PAD)}>
      <div
        className={cn(
          WRAP,
          "grid gap-12 rounded-[28px] border border-rule bg-sheet p-8 md:p-14 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]",
        )}
      >
        <div>
          <h2 className="text-[32px] leading-[1.05] font-extrabold tracking-[-0.03em] md:text-[44px]">
            Your clients' invoices stay yours.
          </h2>
          <p className="mt-5 max-w-[30em] text-[17px] leading-[1.6] text-pencil">
            Invoices carry GSTINs, prices and bank details. Here is exactly what
            happens to them.
          </p>
        </div>
        <ul className="grid gap-x-8 gap-y-7 sm:grid-cols-2">
          {SAFE.map((s) => (
            <li key={s.title} className="flex gap-4">
              <s.icon
                className="mt-0.5 size-6 shrink-0 text-[var(--s-accent)]"
                strokeWidth={2}
              />
              <span>
                <span className="block font-bold">{s.title}</span>
                <span className="mt-1 block text-[15px] leading-[1.5] text-pencil">
                  {s.body}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// -- how it works: the product at each step ---------------------------------------------------

function Snippet({ children }: { children: ReactNode }) {
  return (
    <div className="mt-6 rounded-[14px] border border-rule bg-ledger p-4 text-[13.5px] shadow-[0_1px_2px_rgb(0_0_0/.04)]">
      {children}
    </div>
  );
}

function Pill({
  tone,
  children,
}: {
  tone: "ok" | "wait" | "bad" | "plain";
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "rounded-full px-2 py-0.5 text-[12px] font-semibold whitespace-nowrap",
        tone === "ok" &&
          "bg-[#e3f1ea] text-[#17714f] dark:bg-[#12261d] dark:text-[#5fd39d]",
        tone === "wait" && "bg-highlight/35 text-[#6b5300] dark:text-highlight",
        tone === "bad" &&
          "bg-[#fbe4e1] text-[#b42318] dark:bg-[#3a1715] dark:text-[#ff9c8f]",
        tone === "plain" && "bg-sheet text-pencil",
      )}
    >
      {children}
    </span>
  );
}

const ROW =
  "flex items-center justify-between gap-3 py-2 not-last:border-b border-rule";

function UploadSnippet() {
  return (
    <Snippet>
      <div className="mb-2 rounded-[10px] border border-dashed border-rule-strong py-3 text-center text-pencil">
        Drop a folder or files here
      </div>
      {[
        ["SE-1741 Shree Electricals.pdf", "Read", "ok"],
        ["INV-2231 Bharat Fasteners.jpg", "Reading", "wait"],
        ["BF-0912 scan.pdf", "Queued", "plain"],
      ].map(([f, st, t]) => (
        <div key={f} className={ROW}>
          <span className="flex min-w-0 items-center gap-2">
            <FileText className="size-4 shrink-0 text-pencil" />
            <span className="truncate">{f}</span>
          </span>
          <Pill tone={t as "ok"}>{st}</Pill>
        </div>
      ))}
    </Snippet>
  );
}

function ReadSnippet() {
  return (
    <Snippet>
      {[
        ["Supplier GSTIN", "27AABCS1429B1ZB", "99%", true],
        ["Invoice no.", "SE/25-26/1741", "From QR", false],
        ["Date", "4 Dec 2026", "97%", false],
        ["Total", "₹21,299.00", "98%", false],
      ].map(([k, v, c, mono]) => (
        <div key={k as string} className={ROW}>
          <span className="w-[108px] shrink-0 text-pencil">{k}</span>
          <span
            className={cn(
              "flex-1 truncate font-medium",
              mono && "font-mono text-[12.5px]",
            )}
          >
            {v}
          </span>
          <Pill tone="plain">{c}</Pill>
        </div>
      ))}
    </Snippet>
  );
}

function CheckSnippet() {
  return (
    <Snippet>
      {[
        ["GSTIN format and check digit", true],
        ["IGST fits the two states", true],
        ["Line 3: 6 × 720 is 4,320, not 4,400", false],
        ["Lines + GST = invoice total", true],
      ].map(([k, ok]) => (
        <div key={k as string} className={cn(ROW, "justify-start")}>
          <span
            className={cn(
              "grid size-5 shrink-0 place-items-center rounded-full text-white",
              ok ? "gloss-tick" : "gloss-cross",
            )}
          >
            {ok ? (
              <Check className="size-3" strokeWidth={3.2} />
            ) : (
              <X className="size-3" strokeWidth={3.2} />
            )}
          </span>
          <span
            className={cn(
              !ok && "font-medium text-[#b42318] dark:text-[#ff9c8f]",
            )}
          >
            {k}
          </span>
        </div>
      ))}
    </Snippet>
  );
}

function ExportSnippet() {
  return (
    <Snippet>
      <div className="flex flex-wrap gap-2">
        {["Excel", "CSV", "JSON"].map((f, i) => (
          <span
            key={f}
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[13px] font-semibold",
              i === 0
                ? "bg-[var(--s-accent)] text-[var(--s-accent-ink)]"
                : "border border-rule-strong",
            )}
          >
            <Download className="size-3.5" />
            {f}
          </span>
        ))}
      </div>
      <pre className="mt-3 overflow-hidden rounded-[10px] bg-[var(--s-panel)] p-3 font-mono text-[12px] leading-[1.6] text-[#e9e7ec]">
        {`{ "invoice.invoice_number": "SE/25-26/1741",
  "invoice.invoice_total": 21299 }`}
      </pre>
    </Snippet>
  );
}

const STEP_CARDS = [
  {
    title: "Drop the pile",
    body: "PDFs, scans and phone photos. A whole folder at once, up to 100 pages a file.",
    snippet: UploadSnippet,
  },
  {
    title: "Read in seconds",
    body: "Parties, GSTINs, line items, tax and totals, each with how sure the read is. E-invoice QR values come first.",
    snippet: ReadSnippet,
  },
  {
    title: "Checked against itself",
    body: "Every line, rate and total is worked out again. Anything that disagrees is marked, with the reason.",
    snippet: CheckSnippet,
  },
  {
    title: "Export or sync",
    body: "Excel, CSV or JSON in a click, or straight into your own system through the API.",
    snippet: ExportSnippet,
  },
];

export function Steps() {
  return (
    <ol className="mt-12 grid gap-5 md:grid-cols-2">
      {STEP_CARDS.map((s, i) => (
        <li
          key={s.title}
          className="flex flex-col rounded-[22px] border border-rule bg-sheet p-7 md:p-8"
        >
          <span className="text-[14px] font-semibold text-[var(--s-accent)]">
            Step {i + 1}
          </span>
          <h3 className="mt-2 text-[24px] font-extrabold tracking-[-0.02em]">
            {s.title}
          </h3>
          <p className="mt-2 max-w-[42ch] leading-[1.55] text-pencil">
            {s.body}
          </p>
          <div className="mt-auto">
            <s.snippet />
          </div>
        </li>
      ))}
    </ol>
  );
}
