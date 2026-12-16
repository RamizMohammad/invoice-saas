import { useMemo, useState } from "react";
import type { Extraction } from "@/lib/api";
import { needsReview } from "@/lib/fields";
import { cn } from "@/lib/utils";

const DAYS = 14;

function dayKey(d: Date) {
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
}

/**
 * Invoices added per day over the last two weeks, from the most recent 100.
 * One series, so one hue and no legend; hover a bar for its day and count, and a
 * table carries the same numbers for screen readers.
 */
export function ActivityChart({
  items,
  capped,
}: {
  items: Extraction[];
  /** True when the list was cut at the request limit, so older days may be short. */
  capped: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);

  const days = useMemo(() => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const out = Array.from({ length: DAYS }, (_, i) => {
      const d = new Date(today);
      d.setDate(today.getDate() - (DAYS - 1 - i));
      return { date: d, count: 0, failed: 0, look: 0 };
    });
    const byKey = new Map(out.map((o) => [dayKey(o.date), o]));
    for (const e of items) {
      const o = byKey.get(dayKey(new Date(e.created_at)));
      if (o) {
        o.count += 1;
        if (e.status === "failed") o.failed += 1;
        if (e.status === "failed" || needsReview(e)) o.look += 1;
      }
    }
    return out;
  }, [items]);

  const max = Math.max(4, ...days.map((d) => d.count));
  const total = days.reduce((n, d) => n + d.count, 0);
  const label = (d: Date) =>
    d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  const shown = hover !== null ? days[hover] : null;

  return (
    <figure className="sheet rounded-2xl px-6 pb-4 pt-5">
      <figcaption className="flex items-baseline justify-between gap-4">
        <span>
          <span className="block font-display text-[19px] font-bold tracking-[-0.02em]">
            Invoices read each day
          </span>
          <span className="block text-[13px] text-pencil">
            {total.toLocaleString("en-IN")} invoice{total === 1 ? "" : "s"}{" "}
            added
            {capped ? " (the latest 100)" : ""}
          </span>
        </span>
        <span
          className="tabular text-right text-[13px] text-pencil"
          aria-live="polite"
        >
          {shown ? (
            <>
              <span className="font-medium text-ink">{label(shown.date)}</span>{" "}
              {shown.count} invoice{shown.count === 1 ? "" : "s"}
              {shown.look ? `, ${shown.look} needed a look` : ""}
            </>
          ) : (
            "Hover a day"
          )}
        </span>
      </figcaption>

      <div
        className="relative mt-5 h-40"
        aria-hidden
        onMouseLeave={() => setHover(null)}
      >
        {/* a single recessive gridline at the top value */}
        <div className="absolute inset-x-0 top-0 border-t border-dashed border-rule" />
        <span className="tabular absolute -top-2 right-0 bg-sheet pl-1 text-[10.5px] text-pencil">
          {max}
        </span>
        <div className="absolute inset-0 flex items-end gap-[2px] border-b border-rule-strong">
          {days.map((d, i) => (
            <div
              key={i}
              className="flex h-full flex-1 items-end"
              onMouseEnter={() => setHover(i)}
            >
              <div
                className={cn(
                  "flex w-full flex-col overflow-hidden rounded-t-[5px] transition-[opacity,height] duration-300",
                  d.count === 0 && "h-[2px] bg-rule-strong",
                  hover !== null && hover !== i && "opacity-60",
                )}
                style={
                  d.count ? { height: `${(d.count / max) * 100}%` } : undefined
                }
              >
                {d.count > 0 && (
                  <>
                    <div className="w-full flex-1 bg-plum-fill" />
                    {d.look > 0 && (
                      <div
                        className="w-full bg-highlight"
                        style={{ height: `${(d.look / d.count) * 100}%` }}
                      />
                    )}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div
        className="mt-2 flex justify-between text-[11px] text-pencil"
        aria-hidden
      >
        <span>{label(days[0]!.date)}</span>
        <span>Today</span>
      </div>
      <div className="mt-3 flex gap-4 text-[12px] text-pencil" aria-hidden>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-plum-fill" /> Clear
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-highlight" /> Needed a look
        </span>
      </div>

      <table className="sr-only">
        <caption>Invoices added per day, last 14 days</caption>
        <tbody>
          {days.map((d, i) => (
            <tr key={i}>
              <th scope="row">{label(d.date)}</th>
              <td>{d.count}</td>
              <td>{d.look} needed a look</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
