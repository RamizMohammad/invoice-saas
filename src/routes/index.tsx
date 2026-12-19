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
import { HeroScene } from "@/components/landing/HeroScene";
import { CountUp, Reveal } from "@/components/landing/Motion";
import { API_URL, isLoggedIn } from "@/lib/api";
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
const GUTTER = "px-5 md:px-10 xl:px-20";

function useLoggedIn() {
  const [loggedIn, setLoggedIn] = useState(false);
  useEffect(() => setLoggedIn(isLoggedIn()), []);
  return loggedIn;
}

// -- nav ------------------------------------------------------------------------------

const NAV_LINKS: [string, string][] = [
  ["How it works", "#how"],
  ["Checks", "#checks"],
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
        "theme-night sticky top-0 z-50 border-b transition-colors duration-200",
        scrolled
          ? "border-rule bg-ledger/85 backdrop-blur-md"
          : "border-transparent bg-transparent",
      )}
    >
      <nav
        className={cn(
          "mx-auto flex h-[76px] max-w-[1280px] items-center justify-between gap-6",
          GUTTER,
        )}
        aria-label="Main"
      >
        <Link to="/" aria-label="Bear Docs home">
          <Logo tone="white" />
        </Link>
        <div className="hidden items-center gap-8 text-[15px] text-[#cdbfd1] md:flex">
          {NAV_LINKS.map(([label, href]) => (
            <a
              key={href}
              href={href}
              className="link-draw pb-0.5 hover:text-white"
            >
              {label}
            </a>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <ThemeToggle />
          {loggedIn ? (
            <Link
              to="/dashboard"
              className={buttonClass(
                "primary",
                "sm",
                "bg-highlight text-[#1c1020] hover:bg-[#f7df73]",
              )}
            >
              Open your panel
            </Link>
          ) : (
            <>
              <Link
                to="/login"
                className={buttonClass(
                  "quiet",
                  "sm",
                  "text-white hover:bg-white/5",
                )}
              >
                Log in
              </Link>
              <Link
                to="/login"
                search={{ mode: "signup" }}
                className={buttonClass(
                  "primary",
                  "sm",
                  "bg-highlight text-[#1c1020] hover:bg-[#f7df73]",
                )}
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

/** Content width and gutters shared by every band. */
const WRAP = "mx-auto max-w-[1280px]";
const PAD = "px-5 md:px-10 xl:px-[72px]";

const YELLOW = "bg-highlight text-[#1c1020] hover:bg-[#f7df73]";

// -- hero ------------------------------------------------------------------------------

function Hero() {
  const loggedIn = useLoggedIn();
  return (
    <section
      className={cn("theme-night overflow-hidden pb-24 text-[#f1e9f2]", PAD)}
    >
      <div
        className={cn(WRAP, "grid items-center gap-14 pt-14 lg:grid-cols-2")}
      >
        <div>
          <h1 className="text-balance text-[52px] leading-[0.94] font-extrabold tracking-[-0.045em] text-white sm:text-[72px] xl:text-[96px]">
            Read the invoice. Prove every number.
          </h1>
          <p className="mt-7 max-w-[34em] text-[19px] leading-[1.55] text-[#cdbfd1]">
            Bear Docs reads GST invoices, e-invoices and e-way bills, then
            checks the totals, tax and GSTINs against each other. Every value it
            hands you shows where it stands: sure, or worth a second look.
          </p>
          <div className="mt-9 flex flex-wrap items-center gap-3.5">
            {loggedIn ? (
              <Link
                to="/extract"
                className={buttonClass(
                  "primary",
                  "lg",
                  cn(YELLOW, "h-[54px] px-[26px] text-[17px]"),
                )}
              >
                Upload invoices
              </Link>
            ) : (
              <Link
                to="/login"
                search={{ mode: "signup" }}
                className={buttonClass(
                  "primary",
                  "lg",
                  cn(YELLOW, "h-[54px] px-[26px] text-[17px]"),
                )}
              >
                Upload 50 invoices free
              </Link>
            )}
            <a
              href="#api"
              className={buttonClass(
                "quiet",
                "lg",
                "h-[54px] border border-[#4a3552] px-6 text-[17px] font-medium text-white hover:bg-white/5",
              )}
            >
              See the API
            </a>
          </div>
          <p className="mt-[18px] text-[14px] text-[#a796ad]">
            No card needed.
          </p>
        </div>

        <HeroScene />
      </div>
    </section>
  );
}

// -- how it works ---------------------------------------------------------------------------

const STEPS = [
  {
    pose: "upload",
    title: "Drop the pile",
    body: "PDFs, scans, phone photos. A whole folder at once, up to 100 pages each.",
  },
  {
    pose: "scan",
    title: "Read in seconds",
    body: "Parties, GSTINs, line items, tax and totals. E-invoice QR codes are read and trusted first.",
  },
  {
    pose: "review",
    title: "Checked against itself",
    body: "Every line, rate and total is worked out again. Anything that disagrees is marked for you.",
  },
  {
    pose: "done",
    title: "Export or sync",
    body: "Excel, CSV or JSON in a click, or straight into your system through the API.",
  },
] as const;

function HowItWorks() {
  return (
    <section id="how" className={cn("scroll-mt-20 pb-10 pt-[120px]", PAD)}>
      <div className={WRAP}>
        <h2 className="max-w-[14em] text-[36px] leading-none font-extrabold tracking-[-0.035em] md:text-[56px]">
          From this month's pile to rows you can post.
        </h2>
        <ol className="mt-14 grid border-t-2 border-ink sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li
              key={s.title}
              className={cn(
                "py-[26px] pb-2.5 sm:px-7",
                i === 0 && "sm:pl-0",
                i === STEPS.length - 1 && "sm:pr-0",
                i < STEPS.length - 1 && "lg:border-r lg:border-rule",
              )}
            >
              <span className="font-display text-[44px] font-extrabold tracking-[-0.04em] text-plum">
                {i + 1}
              </span>
              <Bear
                pose={s.pose}
                glow={false}
                className="mb-1 mt-3.5 w-[94px]"
              />
              <h3 className="mb-2 mt-3.5 text-[20px] font-bold">{s.title}</h3>
              <p className="leading-[1.55] text-pencil">{s.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

// -- checks -------------------------------------------------------------------------------------

const CHECK_LIST = [
  "GSTIN format and check digit",
  "PAN matches the GSTIN",
  "IGST or CGST + SGST fits the states",
  "CGST equals SGST",
  "Quantity × rate = line amount",
  "Lines + charges + GST = total",
  "HSN and SAC codes well formed",
  "Invoice date is plausible",
  "E-way bill matches the invoice",
  "Line amounts fit within the total",
];

function Checks() {
  return (
    <section id="checks" className={cn("scroll-mt-20 py-[100px]", PAD)}>
      <div className={cn(WRAP, "grid items-start gap-16 lg:grid-cols-2")}>
        <div>
          <h2 className="text-[36px] leading-none font-extrabold tracking-[-0.035em] md:text-[56px]">
            What we check before you see it
          </h2>
          <p className="mt-[22px] max-w-[30em] text-[18px] leading-[1.6] text-pencil">
            Reading is half the job. Each invoice goes through the same checks
            your accounts team would run, and the result travels with the data,
            passes included.
          </p>
        </div>
        <ul className="grid gap-x-8 text-[16px] sm:grid-cols-2">
          {CHECK_LIST.map((c) => (
            <li key={c} className="flex gap-3 border-b border-rule py-3.5">
              <span aria-hidden className="font-bold text-tick">
                ✓
              </span>
              {c}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

// -- api ------------------------------------------------------------------------------------------

function Api() {
  const base = API_URL.replace(/\/$/, "");
  return (
    <section id="api" className={cn("scroll-mt-20 pb-[110px]", PAD)}>
      <div
        className={cn(
          WRAP,
          "theme-night grid items-center gap-12 rounded-[20px] p-7 text-[#f1e9f2] md:p-16 lg:grid-cols-2",
        )}
      >
        <div>
          <h2 className="text-[32px] leading-[1.02] font-extrabold tracking-[-0.03em] text-white md:text-[46px]">
            One call from your ERP
          </h2>
          <p className="mt-[18px] max-w-[28em] text-[17px] leading-[1.6] text-[#cdbfd1]">
            Send the file, get back values with a confidence for each and the
            result of every check. Same engine as the panel your team uses.
          </p>
          <Link
            to="/developers"
            className="mt-7 inline-flex h-12 items-center rounded-full bg-[#d7a3c2] px-[22px] font-semibold text-[#1c1020] transition-transform hover:-translate-y-px"
          >
            Read the API guide
          </Link>
        </div>
        <pre className="m-0 overflow-x-auto rounded-xl border border-[#3a2840] bg-[#120a15] p-6 font-mono text-[13.5px] leading-[1.7] text-[#e6dce8]">
          {`curl ${base}/v1/extractions \\
  -H "X-API-Key: $BEAR_DOCS_KEY" \\
  -F file=@SE-1741.pdf

`}
          <span className="text-[#a796ad]">{`→ 202  { "id": "…", "status": "queued" }`}</span>
          {`

`}
          <span className="text-highlight">"invoice.invoice_total"</span>
          {`: { "value": 21299,
  "confidence": 0.97, "source": "qr" }`}
        </pre>
      </div>
    </section>
  );
}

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
        <h2 className="text-[34px] leading-[1.08] font-extrabold tracking-[-0.035em] md:text-[52px]">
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
            <p className="tabular mt-6 text-[52px] leading-none font-semibold tracking-[-0.04em]">
              <CountUp value={Number(p.docs.replace(/,/g, ""))} />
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
        <h2 className="text-[34px] leading-[1.08] font-extrabold tracking-[-0.035em] md:text-[52px]">
          Questions
        </h2>
        <p className="mt-4 max-w-[40ch] text-[17px] leading-relaxed text-pencil">
          The short answers to what accountants ask us most before they sign up.
        </p>
        <Bear
          pose="read"

          className="mt-12 hidden w-40 lg:block"
        />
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

// -- closing ------------------------------------------------------------------------------------------

function Closing() {
  return (
    <section className={cn("bg-plum-fill py-24 text-[#fbf4f8]", PAD)}>
      <div
        className={cn(
          WRAP,
          "flex flex-wrap items-center justify-between gap-8",
        )}
      >
        <h2 className="max-w-[12em] text-[38px] leading-[0.98] font-extrabold tracking-[-0.04em] text-white md:text-[64px]">
          Your first 50 invoices are on us.
        </h2>
        <span className="flex items-center gap-6">
          <Bear pose="done" glow={false} className="-my-10 w-[118px]" />
          <Link
            to="/login"
            search={{ mode: "signup" }}
            className={buttonClass(
              "primary",
              "lg",
              cn(YELLOW, "h-[58px] px-[30px] text-[18px]"),
            )}
          >
            Upload 50 invoices free
          </Link>
        </span>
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
      <Logo tone="white" />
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
    <div className="relative isolate min-h-screen bg-ledger">
      <Nav />
      <main>
        <Hero />
        <Reveal>
          <HowItWorks />
        </Reveal>
        <Reveal>
          <Checks />
        </Reveal>
        <Reveal>
          <Api />
        </Reveal>
        <Reveal>
          <Plans />
        </Reveal>
        <Reveal>
          <Questions />
        </Reveal>
        <Closing />
      </main>
      <Footer />
    </div>
  );
}
