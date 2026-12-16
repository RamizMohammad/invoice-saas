import { Check as Tick, X } from "lucide-react";
import type { Check, ExtractionResult } from "@/lib/api";
import { checkLabel, groupChecks } from "@/lib/fields";
import { cn } from "@/lib/utils";

/**
 * "Does this invoice add up?": every cross-check the backend ran, passes included,
 * so a clean invoice says what was verified instead of saying nothing.
 * Servers without `checks` fall back to the warnings list.
 */
export function ChecksPanel({
  result,
  onShowField,
}: {
  result: ExtractionResult;
  /** Scroll to and focus a field a failed check doubts. */
  onShowField?: (path: string) => void;
}) {
  const checks: Check[] = result.checks ?? [];
  if (!checks.length) {
    if (!result.warnings.length) return null;
    return (
      <section>
        <h2 className="text-[13px] font-semibold">
          Check results{" "}
          <span className="font-normal text-pencil">
            {result.warnings.length} flagged
          </span>
        </h2>
        <ul className="mt-2 divide-y divide-rule rounded-[10px] border border-rule bg-sheet">
          {result.warnings.map((w) => (
            <li key={w.code + w.message} className="flex gap-3 px-4 py-3">
              <span
                className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-highlight ring-2 ring-highlight-wash"
                aria-hidden
              />
              <span className="text-[13px] leading-snug text-ink">
                {w.message}
              </span>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  const groups = groupChecks(checks);
  const failedKinds = groups.filter((g) => g.failed.length).length;
  const passedKinds = groups.length - failedKinds;

  return (
    <section aria-label="Checks">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[13px] font-semibold">Checks</h2>
        <p className="text-[12.5px] text-pencil">
          <span className="tabular">{passedKinds}</span> of{" "}
          <span className="tabular">{groups.length}</span> passed
        </p>
      </div>
      <div
        className="mt-2 flex h-1.5 gap-0.5 overflow-hidden rounded-full"
        aria-hidden
      >
        {groups.map((g) => (
          <span
            key={g.code}
            className={cn("flex-1", g.failed.length ? "bg-stamp" : "bg-tick")}
          />
        ))}
      </div>
      <ul className="mt-3 divide-y divide-rule rounded-[10px] border border-rule bg-sheet">
        {groups.map((g) => {
          const bad = g.failed.length > 0;
          const total = g.passed + g.failed.length;
          return (
            <li key={g.code} className="px-4 py-2.5">
              <div className="flex items-center gap-2.5">
                <span
                  className={cn(
                    "grid h-5 w-5 shrink-0 place-items-center rounded-full",
                    bad ? "bg-stamp-wash text-stamp" : "bg-tick-wash text-tick",
                  )}
                >
                  {bad ? (
                    <X className="h-3 w-3" strokeWidth={2.5} />
                  ) : (
                    <Tick className="h-3 w-3" strokeWidth={2.5} />
                  )}
                </span>
                <span
                  className={cn(
                    "min-w-0 flex-1 text-[13px]",
                    bad ? "font-medium text-ink" : "text-ink/85",
                  )}
                >
                  {checkLabel(g.code)}
                </span>
                {total > 1 && (
                  <span className="tabular shrink-0 font-mono text-[11px] text-pencil">
                    {g.passed}/{total}
                  </span>
                )}
              </div>
              {bad && (
                <ul className="mt-1.5 space-y-1.5 pl-[1.875rem]">
                  {g.failed.map((c) => (
                    <li
                      key={c.message}
                      className="text-[12.5px] leading-snug text-pencil"
                    >
                      {c.message}
                      {onShowField && c.fields[0] && (
                        <>
                          {" "}
                          <button
                            type="button"
                            onClick={() => onShowField(c.fields[0]!)}
                            className="font-medium text-plum underline-offset-4 hover:underline"
                          >
                            Show
                          </button>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
