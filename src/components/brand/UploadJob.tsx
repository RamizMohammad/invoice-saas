import { Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Check,
  Copy,
  RotateCcw,
  TriangleAlert,
  X,
} from "lucide-react";
import { Button, buttonClass } from "@/components/brand/ui";
import {
  formatBytes,
  headline,
  pretty,
  relativeTime,
  seconds,
  supplierOf,
  toCheckCount,
  totalOf,
} from "@/lib/fields";
import { isBad, isBusy, type Job, type JobState } from "@/lib/uploads";
import { cn } from "@/lib/utils";

const STEPS = ["Upload", "In queue", "Read and check", "Ready"] as const;

/** Which step a job is on; failures stop at the step they failed in. */
function stepOf(j: Job): number {
  const map: Partial<Record<JobState, number>> = {
    waiting: -1,
    pending: 0,
    queued: 1,
    processing: 2,
    completed: 4,
  };
  if (j.state === "error") return j.extraction ? 2 : 0;
  if (j.state === "failed") return 2;
  return map[j.state] ?? 0;
}

const NOW_LABEL: Record<JobState, string> = {
  waiting: "Waiting for a free slot",
  pending: "Uploading",
  queued: "In the queue",
  processing: "Reading the pages and checking the values",
  completed: "Ready",
  failed: "Couldn't read",
  error: "Not uploaded",
};

/** Seconds since `from`, ticking while `running`. */
function useElapsed(from: number | undefined, until: number | undefined) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!from || until) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [from, until]);
  if (!from) return null;
  return Math.max(0, ((until ?? now) - from) / 1000);
}

export function Steps({ job, compact }: { job: Job; compact?: boolean }) {
  const at = stepOf(job);
  const bad = isBad(job.state);
  return (
    <ol
      className={cn("flex items-center gap-1.5", compact ? "mt-1.5" : "mt-2.5")}
      aria-label={`Progress: ${NOW_LABEL[job.state]}`}
    >
      {STEPS.map((s, i) => {
        const done = i < at || job.state === "completed";
        const current = i === at && !bad && job.state !== "completed";
        const failed = bad && i === at;
        return (
          <li key={s} className="flex min-w-0 flex-1 flex-col gap-1">
            <span
              className={cn(
                "h-1 overflow-hidden rounded-full bg-rule",
                done && "bg-tick",
                failed && "bg-stamp",
              )}
            >
              {current && (
                <span className="block h-full w-1/2 step-run rounded-full bg-plum" />
              )}
            </span>
            {!compact && (
              <span
                className={cn(
                  "truncate text-[11px]",
                  current ? "font-medium text-ink" : "text-pencil",
                  failed && "text-stamp",
                )}
              >
                {s}
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** One file of an upload: steps and a timer while it runs, what was read once it's done. */
export function UploadJob({
  job: j,
  onRetry,
  onRemove,
}: {
  job: Job;
  onRetry: () => void;
  onRemove: () => void;
}) {
  const bad = isBad(j.state);
  const busy = isBusy(j.state);
  const elapsed = useElapsed(j.startedAt, j.finishedAt);
  const e = j.extraction;
  const done = j.state === "completed" && e;
  const fields = e?.result?.fields;
  const toCheck = e ? toCheckCount(e) : 0;
  const checks = e?.result?.checks ?? [];
  const failedChecks = new Set(
    checks.filter((c) => !c.passed).map((c) => c.code),
  ).size;
  const kinds = new Set(checks.map((c) => c.code)).size;
  const total = totalOf(fields);
  const supplier = supplierOf(fields);
  const date = fields?.["invoice.invoice_date"]?.value;

  return (
    <li className="px-6 py-4">
      <div className="flex items-start gap-4">
        <span
          className={cn(
            "mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full",
            done
              ? "bg-tick-wash text-tick"
              : bad
                ? "bg-stamp-wash text-stamp"
                : "bg-ledger text-pencil",
          )}
        >
          {done ? (
            <Check className="h-4 w-4" strokeWidth={2.25} />
          ) : bad ? (
            <TriangleAlert className="h-4 w-4" />
          ) : (
            <span className="tabular font-mono text-[10.5px]">
              {elapsed !== null ? Math.floor(elapsed) + "s" : "…"}
            </span>
          )}
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <p className="truncate text-[14px] font-medium">
              {(done && headline(fields)) || j.file.name}
            </p>
            {done && total !== null && (
              <span className="tabular ml-auto shrink-0 font-mono text-[13px] text-ink">
                {pretty("invoice.invoice_total", total)}
              </span>
            )}
          </div>

          {done ? (
            <>
              <p className="truncate text-xs text-pencil">
                {[
                  supplier,
                  typeof date === "string"
                    ? pretty("invoice.invoice_date", date)
                    : null,
                  `${e.result?.line_items.length ?? 0} line item${e.result?.line_items.length === 1 ? "" : "s"}`,
                  j.file.name,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px]">
                {toCheck || failedChecks ? (
                  <span className="inline-flex h-5 items-center rounded-sm bg-highlight px-1.5 font-medium text-[#1a1220]">
                    {toCheck
                      ? `${toCheck} value${toCheck === 1 ? "" : "s"} to check`
                      : "Check the flagged values"}
                  </span>
                ) : (
                  <span className="inline-flex h-5 items-center rounded-sm bg-tick-wash px-1.5 font-medium text-tick">
                    All values clear
                  </span>
                )}
                {kinds > 0 && (
                  <span
                    className={cn(
                      "inline-flex h-5 items-center rounded-sm px-1.5 font-medium",
                      failedChecks
                        ? "bg-stamp-wash text-stamp"
                        : "bg-tick-wash text-tick",
                    )}
                  >
                    {kinds - failedChecks} of {kinds} checks passed
                  </span>
                )}
                {j.duplicate && (
                  <span className="inline-flex h-5 items-center gap-1 rounded-sm bg-plum-wash px-1.5 font-medium text-plum-deep">
                    <Copy className="h-3 w-3" /> Uploaded before,{" "}
                    {relativeTime(e.created_at)}
                  </span>
                )}
                {elapsed !== null && !j.duplicate && (
                  <span className="text-pencil">
                    Read in {seconds(elapsed)}
                  </span>
                )}
              </div>
            </>
          ) : (
            <p
              className={cn(
                "truncate text-xs",
                bad ? "text-stamp" : "text-pencil",
              )}
            >
              {NOW_LABEL[j.state]}
              {e?.error && `: ${e.error.message}`}
              {j.error && `: ${j.error}`}
              {!bad && ` · ${formatBytes(j.file.size)}`}
              {busy && elapsed !== null && ` · ${seconds(Math.floor(elapsed))}`}
            </p>
          )}
          {!done && j.state !== "waiting" && <Steps job={j} />}
        </div>

        <div className="flex shrink-0 items-center gap-1 self-center">
          {done && (
            <Link
              to="/documents/$id"
              params={{ id: e.id }}
              className={buttonClass(
                toCheck || failedChecks ? "primary" : "secondary",
                "sm",
              )}
            >
              {toCheck || failedChecks ? "Review" : "Open"} <ArrowRight />
            </Link>
          )}
          {bad && j.limited && (
            <Link to="/billing" className={buttonClass("secondary", "sm")}>
              Upgrade plan <ArrowRight />
            </Link>
          )}
          {bad && !j.limited && !!j.startedAt && (
            <Button variant="secondary" size="sm" onClick={onRetry}>
              <RotateCcw /> Try again
            </Button>
          )}
          {(j.state === "waiting" || (bad && !j.startedAt)) && (
            <button
              aria-label={`Remove ${j.file.name}`}
              onClick={onRemove}
              className="grid h-8 w-8 place-items-center rounded-md text-pencil hover:bg-ledger hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </li>
  );
}
