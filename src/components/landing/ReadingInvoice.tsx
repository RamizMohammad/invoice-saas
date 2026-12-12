import { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { cn } from "@/lib/utils";

/**
 * The landing page's one orchestrated moment: a GST invoice being read the way an
 * accountant would. Each value gets a highlighter pass, the check behind it is pencilled
 * in the margin, and the sheet is stamped once every check has passed. It plays once on
 * load and holds; "Read it again" replays it.
 */

type Check = {
  id: string;
  note: string;
  field: string;
  value: string;
  source: "qr" | "model";
  confidence: number;
};

// Order in which the bear reads the sheet. Each id marks a value on the invoice below.
const CHECKS: Check[] = [
  {
    id: "supplier",
    field: "supplier.name",
    value: "Chennai Poly Pack Pvt Ltd",
    source: "model",
    confidence: 0.99,
    note: "Supplier and buyer read",
  },
  {
    id: "gstin",
    field: "supplier.gstin",
    value: "33AAPFU0939F1Z2",
    source: "qr",
    confidence: 0.99,
    note: "Check character is valid",
  },
  {
    id: "number",
    field: "invoice.date",
    value: "2026-11-05",
    source: "qr",
    confidence: 0.98,
    note: "After July 2017, not in the future",
  },
  {
    id: "items",
    field: "line_items",
    value: "2 lines, HSN 6305, 3923",
    source: "model",
    confidence: 0.96,
    note: "HSN codes have 4 to 8 digits",
  },
  {
    id: "tax",
    field: "tax.igst",
    value: "1800.00",
    source: "model",
    confidence: 0.97,
    note: "IGST, as Tamil Nadu ships to Karnataka",
  },
  {
    id: "total",
    field: "invoice.total",
    value: "11800.00",
    source: "qr",
    confidence: 0.99,
    note: "Lines plus tax give the total",
  },
];

const STEP_MS = 700;
const START_MS = 700;

function useReading() {
  // Number of values read so far; CHECKS.length + 1 means stamped.
  const [read, setRead] = useState(0);
  const [run, setRun] = useState(0);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setRead(CHECKS.length + 1);
      return;
    }
    setRead(0);
    const timers = Array.from({ length: CHECKS.length + 1 }, (_, i) =>
      window.setTimeout(
        () => setRead(i + 1),
        START_MS + i * STEP_MS + (i === CHECKS.length ? 250 : 0),
      ),
    );
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [run]);

  return { read, replay: useCallback(() => setRun((r) => r + 1), []) };
}

export function ReadingInvoice({ className }: { className?: string }) {
  const { read, replay } = useReading();
  const on = (id: string) => CHECKS.findIndex((c) => c.id === id) < read;
  const stamped = read > CHECKS.length;
  // Hovering a margin note points at the value it checked, and the other way round.
  const [focus, setFocus] = useState<string | null>(null);
  const dim = (id: string) => focus !== null && focus !== id && "opacity-35";
  const point = (id: string) =>
    focus === id &&
    "outline-2 outline-offset-2 outline-plum rounded-[2px] outline";
  const hover = (id: string) => ({
    onMouseEnter: () => on(id) && setFocus(id),
    onMouseLeave: () => setFocus(null),
  });
  const mark = (id: string) =>
    cn(
      "marker -mx-0.5 px-0.5 transition-[opacity,outline-color] duration-200",
      on(id) && "is-on",
      dim(id),
      point(id),
    );

  return (
    <figure
      className={cn("relative isolate", className)}
      aria-label="A GST invoice being read and checked"
    >
      {/* desk lamp: a soft pool of light the sheet sits in */}
      <div
        aria-hidden
        className="pointer-events-none absolute -inset-x-16 -inset-y-20 -z-10 bg-[radial-gradient(closest-side,rgb(243_213_78/0.16),transparent)] dark:bg-[radial-gradient(closest-side,rgb(212_138_181/0.14),transparent)] lg:right-24"
      />
      <div className="relative grid grid-cols-[minmax(0,1fr)] items-center gap-10 lg:grid-cols-[minmax(0,1.08fr)_minmax(0,1fr)] lg:gap-14">
        <div className="relative">
          {/* the rest of the pile, under this month's invoice */}
          <div
            aria-hidden
            className="theme-paper absolute inset-y-3 left-3 right-1 rotate-[2.2deg] rounded-[3px] border border-rule bg-sheet shadow-sheet"
          />
          <div
            aria-hidden
            className="theme-paper absolute inset-y-1 -left-2 right-4 -rotate-[1.6deg] rounded-[3px] border border-rule bg-[color-mix(in_oklab,var(--sheet),var(--ledger)_35%)] shadow-sheet"
          />
          {/* the sheet */}
          <div className="theme-paper sheet relative rounded-[3px] px-5 pt-6 pb-7 text-[12px] leading-[1.55] text-ink sm:px-9 sm:pt-9 sm:text-[12.5px]">
            <div className="flex items-start justify-between gap-6 border-b border-ink pb-4">
              <div>
                <p className="text-[17px] font-semibold tracking-tight">
                  <span className={mark("supplier")} {...hover("supplier")}>
                    Chennai Poly Pack Pvt Ltd
                  </span>
                </p>
                <p className="mt-1 hidden text-pencil sm:block">
                  Plot 14, SIDCO Industrial Estate, Ambattur, Chennai 600098
                </p>
                <p className="tabular mt-1 font-mono text-[12px]">
                  GSTIN{" "}
                  <span className={mark("gstin")} {...hover("gstin")}>
                    33AAPFU0939F1Z2
                  </span>
                </p>
              </div>
              <div className="flex items-start gap-4 text-right">
                <div>
                  <p className="text-[11px] font-semibold tracking-[0.08em] whitespace-nowrap text-pencil">
                    TAX INVOICE
                  </p>
                  <p className="mt-1 hidden whitespace-nowrap text-pencil sm:block">
                    Original for recipient
                  </p>
                </div>
                <QrMark />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-6 border-b border-rule py-4">
              <div>
                <p className="text-pencil">Bill to</p>
                <p className="mt-0.5 font-medium">Acme Traders</p>
                <p className="hidden text-pencil sm:block">
                  Peenya, Bengaluru 560058
                </p>
                <p className="tabular font-mono text-[12px]">
                  GSTIN 29AACCA4412K1ZR
                </p>
              </div>
              <div className="text-right">
                <p className="text-pencil">Invoice</p>
                <p className="tabular font-mono text-[12px]">
                  <span
                    className={cn(mark("number"), "whitespace-nowrap")}
                    {...hover("number")}
                  >
                    SE/25-26/1741
                  </span>
                </p>
                <p className="tabular font-mono text-[12px]">
                  <span className={mark("number")} {...hover("number")}>
                    05-11-2026
                  </span>
                </p>
                <p className="mt-1 hidden text-pencil sm:block">
                  Place of supply: Karnataka (29)
                </p>
              </div>
            </div>

            <table className="tabular mt-4 w-full text-left">
              <thead className="text-pencil">
                <tr className="border-b border-rule">
                  <th className="pb-2 font-normal">Description</th>
                  <th className="pb-2 font-normal">HSN</th>
                  <th className="pb-2 text-right font-normal">Qty</th>
                  <th className="pb-2 text-right font-normal">Amount</th>
                </tr>
              </thead>
              <tbody
                className={cn(
                  "font-mono text-[12px] transition-[background-color,opacity] duration-300",
                  on("items") && "bg-highlight-wash",
                  dim("items"),
                  focus === "items" && "outline-2 outline-plum outline",
                )}
                {...hover("items")}
              >
                <tr className="border-b border-rule">
                  <td className="py-2 font-sans text-[12.5px]">
                    PP woven bags, 50 kg
                  </td>
                  <td>6305</td>
                  <td className="text-right">400</td>
                  <td className="text-right">8,000.00</td>
                </tr>
                <tr className="border-b border-rule">
                  <td className="py-2 font-sans text-[12.5px]">LDPE liner</td>
                  <td>3923</td>
                  <td className="text-right">400</td>
                  <td className="text-right">2,000.00</td>
                </tr>
              </tbody>
            </table>

            <div className="mt-4 flex justify-end">
              <dl className="tabular w-56 space-y-1 font-mono text-[12px]">
                <div className="flex justify-between">
                  <dt className="font-sans text-pencil">Taxable value</dt>
                  <dd>10,000.00</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="font-sans text-pencil">IGST 18%</dt>
                  <dd>
                    <span className={mark("tax")} {...hover("tax")}>
                      1,800.00
                    </span>
                  </dd>
                </div>
                <div className="flex justify-between border-t border-ink pt-1.5 text-[14px] font-medium">
                  <dt className="font-sans">Total</dt>
                  <dd>
                    <span className={mark("total")} {...hover("total")}>
                      ₹11,800.00
                    </span>
                  </dd>
                </div>
              </dl>
            </div>

            {/* rubber stamp, once every check has passed */}
            <div
              aria-hidden={!stamped}
              className={cn(
                "pointer-events-none absolute bottom-12 left-[23%] hidden w-max sm:grid rotate-[-8deg] place-items-center rounded-md border-[2.5px] border-tick px-2.5 py-1 text-center text-tick transition-all duration-300 ease-out",
                stamped ? "scale-100 opacity-90" : "scale-125 opacity-0",
              )}
            >
              <span className="text-[12px] font-bold tracking-[0.14em]">
                CHECKED
              </span>
              <span className="tabular font-mono text-[10px]">
                6 of 6 checks
              </span>
            </div>
          </div>
        </div>
        <Output
          read={read}
          stamped={stamped}
          focus={focus}
          setFocus={setFocus}
          replay={replay}
        />
      </div>

      {/* the bear checks the sheet from its lower-left corner */}
      <Bear
        pose="review"

        priority
        className="absolute -bottom-16 -left-8 hidden w-36 sm:block xl:-left-10 xl:w-40"
      />
      <figcaption className="sr-only">
        The invoice is read and checked: parties, GSTIN check character, invoice
        date, HSN codes, IGST for an inter-state sale, and the total. Every
        check passed.
      </figcaption>
    </figure>
  );
}

function Output({
  read,
  stamped,
  focus,
  setFocus,
  replay,
}: {
  read: number;
  stamped: boolean;
  focus: string | null;
  setFocus: (id: string | null) => void;
  replay: () => void;
}) {
  return (
    <div className="theme-night relative overflow-hidden rounded-xl border border-white/[0.06] bg-sheet text-ink shadow-[0_1px_0_rgb(255_255_255/0.04)_inset,0_40px_80px_-32px_rgb(26_18_32/0.55)]">
      <div className="flex items-center justify-between gap-4 border-b border-rule px-5 py-3.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className={cn(
              "h-1.5 w-1.5 shrink-0 rounded-full transition-colors duration-300",
              stamped ? "bg-tick" : "animate-pulse bg-highlight",
            )}
          />
          <p className="truncate font-mono text-[12px] text-pencil">
            GET /v1/extractions/doc_019ac4e1
          </p>
        </div>
        <p
          className={cn(
            "shrink-0 rounded-full px-2 py-0.5 text-[11.5px] font-medium transition-colors duration-300",
            stamped ? "bg-tick-wash text-tick" : "bg-raised text-pencil",
          )}
          aria-live="polite"
        >
          {stamped
            ? "Completed"
            : read === 0
              ? "Queued"
              : `Reading ${Math.min(read, CHECKS.length)} of ${CHECKS.length}`}
        </p>
      </div>

      <ol aria-label="Values read and checked">
        {CHECKS.map((c, i) => {
          const shown = i < read;
          return (
            <li
              key={c.id}
              tabIndex={shown ? 0 : -1}
              onMouseEnter={() => shown && setFocus(c.id)}
              onMouseLeave={() => setFocus(null)}
              onFocus={() => shown && setFocus(c.id)}
              onBlur={() => setFocus(null)}
              className={cn(
                "group relative grid cursor-default grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1 border-b border-rule/70 px-5 py-3 transition-[opacity,background-color] duration-300 outline-none focus-visible:bg-raised",
                shown ? "opacity-100" : "opacity-25",
                focus === c.id && "bg-raised",
                focus !== null && focus !== c.id && shown && "opacity-45",
              )}
            >
              {/* the highlighter edge ties the row to the value on the sheet */}
              <span
                aria-hidden
                className={cn(
                  "absolute inset-y-2 left-0 w-[3px] rounded-r bg-highlight transition-opacity duration-200",
                  focus === c.id ? "opacity-100" : "opacity-0",
                )}
              />
              <p className="truncate font-mono text-[12px] text-pencil">
                {c.field}
              </p>
              <p className="flex items-center gap-2 justify-self-end font-mono text-[11px] text-pencil">
                <span className="rounded border border-rule-strong px-1 py-px leading-none">
                  {c.source}
                </span>
                <span className="tabular">
                  {shown ? c.confidence.toFixed(2) : "0.00"}
                </span>
              </p>
              <p
                className={cn(
                  "truncate font-mono text-[13.5px] text-ink transition-[clip-path] duration-500 ease-out",
                  shown
                    ? "[clip-path:inset(0_0_0_0)]"
                    : "[clip-path:inset(0_100%_0_0)]",
                )}
              >
                {c.value}
              </p>
              <p className="col-span-2 flex items-center gap-1.5 text-[12.5px] text-tick">
                <Tick
                  className={cn(
                    "h-3.5 w-3.5 shrink-0",
                    shown ? "animate-tick-in" : "opacity-0",
                  )}
                />
                <span className={cn(!shown && "opacity-0")}>{c.note}</span>
              </p>
            </li>
          );
        })}
      </ol>

      <div className="flex items-center justify-between gap-4 px-5 py-3.5">
        <div
          className={cn(
            "flex gap-1.5 transition-opacity duration-300",
            stamped ? "opacity-100" : "opacity-30",
          )}
          aria-label="Export formats"
        >
          {["JSON", "CSV", "Excel"].map((f) => (
            <span
              key={f}
              className="rounded-md border border-rule-strong px-2 py-1 font-mono text-[11.5px] text-ink/85"
            >
              {f}
            </span>
          ))}
        </div>
        <button
          type="button"
          onClick={replay}
          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[12.5px] text-pencil transition-colors hover:bg-raised hover:text-ink focus-visible:outline-2 focus-visible:outline-plum"
        >
          <RotateCcw className="h-3.5 w-3.5" /> Read it again
        </button>
      </div>
    </div>
  );
}

function Tick({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      className={cn("h-4 w-4 text-tick", className)}
      aria-hidden
    >
      <path
        d="M3 8.5l3.2 3L13 4.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** A stand-in for the signed e-invoice QR code, drawn from a fixed pattern. */
function QrMark() {
  const cells =
    "1110111010001011101110100101001110101000111011101110110101011101";
  return (
    <div
      className="grid h-14 w-14 grid-cols-8 gap-px rounded-[2px] border border-ink/70 p-1"
      aria-hidden
    >
      {cells.split("").map((c, i) => (
        <span key={i} className={c === "1" ? "bg-ink" : ""} />
      ))}
    </div>
  );
}
