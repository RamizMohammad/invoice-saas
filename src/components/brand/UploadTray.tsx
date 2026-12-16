import { Link, useRouterState } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Loader2, TriangleAlert, X } from "lucide-react";
import { needsReview } from "@/lib/fields";
import { useUploads } from "@/lib/uploads";
import { cn } from "@/lib/utils";

/**
 * Upload progress on every page but Upload: "Reading 3 of 8", then what came out.
 * Stays until dismissed once the batch is done.
 */
export function UploadTray() {
  const { jobs, counts } = useUploads();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [dismissed, setDismissed] = useState(false);
  const was = useRef(counts.active);
  useEffect(() => {
    if (counts.active > was.current) setDismissed(false); // a new batch shows again
    was.current = counts.active;
  }, [counts.active]);

  if (pathname === "/extract" || dismissed || !jobs.length) return null;
  const { active, done, failed } = counts;
  const total = jobs.length;
  const toCheck = jobs.filter(
    (j) => j.state === "completed" && j.extraction && needsReview(j.extraction),
  ).length;
  const pctDone = Math.round(((total - active) / total) * 100);

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-4 left-4 z-30 w-[19rem] overflow-hidden rounded-[10px] border border-rule-strong bg-sheet shadow-lift lg:left-64"
    >
      <div className="flex items-center gap-3 px-4 py-3">
        <span
          className={cn(
            "grid h-7 w-7 shrink-0 place-items-center rounded-full",
            active
              ? "bg-plum-wash text-plum"
              : failed && !done
                ? "bg-stamp-wash text-stamp"
                : "bg-tick-wash text-tick",
          )}
        >
          {active ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : failed && !done ? (
            <TriangleAlert className="h-3.5 w-3.5" />
          ) : (
            <Check className="h-3.5 w-3.5" strokeWidth={2.5} />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-semibold text-ink">
            {active
              ? `Reading ${active} invoice${active === 1 ? "" : "s"}`
              : `${done} of ${total} read`}
          </p>
          <p className="truncate text-[12px] text-pencil">
            {active
              ? `${total - active} of ${total} finished · keep working`
              : [
                  toCheck ? `${toCheck} to check` : done ? "all clear" : null,
                  failed ? `${failed} failed` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
          </p>
        </div>
        <Link
          to="/extract"
          className="grid h-7 w-7 place-items-center rounded-md text-pencil hover:bg-ledger hover:text-ink"
          aria-label="Open the upload list"
          title="Open the upload list"
        >
          <ArrowRight className="h-4 w-4" />
        </Link>
        {!active && (
          <button
            onClick={() => setDismissed(true)}
            className="grid h-7 w-7 place-items-center rounded-md text-pencil hover:bg-ledger hover:text-ink"
            aria-label="Dismiss"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>
      <div className="h-0.5 bg-rule">
        <div
          className="h-full bg-plum transition-[width] duration-500"
          style={{ width: `${pctDone}%` }}
        />
      </div>
    </div>
  );
}
