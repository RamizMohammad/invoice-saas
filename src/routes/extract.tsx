import { createFileRoute, Link } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  FileUp,
  Loader2,
  RotateCcw,
  TriangleAlert,
  X,
} from "lucide-react";
import { Bear, type Pose } from "@/components/bear/Bear";
import { AppShell, USAGE_KEY } from "@/components/brand/AppShell";
import { Button, buttonClass, PageHeader } from "@/components/brand/ui";
import {
  errorMessage,
  isLimitReached,
  uploadAndWait,
  type Extraction,
  type ExtractionStatus,
} from "@/lib/api";
import { formatBytes, headline } from "@/lib/fields";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/extract")({
  head: () => ({ meta: [{ title: "Upload invoices · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Extract />
    </AppShell>
  ),
});

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,.gif";
const PARALLEL = 2;

type Job = {
  key: string;
  file: File;
  docType: string;
  state: "waiting" | ExtractionStatus | "error";
  extraction?: Extraction | undefined;
  error?: string | undefined;
  /** Refused with 402: the plan's monthly document limit is used up. */
  limited?: boolean | undefined;
};

const STATE_LABEL: Record<Job["state"], string> = {
  waiting: "Waiting to upload",
  pending: "Uploading",
  queued: "Queued",
  processing: "Reading",
  completed: "Done",
  failed: "Couldn't read",
  error: "Upload failed",
};

const TIPS = [
  [
    "The original PDF reads best.",
    "If you have it, use it instead of a scan or a printout.",
  ],
  [
    "Photos: flat, lit, all four corners.",
    "A phone photo works when the whole page is in frame and in focus.",
  ],
  [
    "One invoice per file.",
    "Multi-page invoices are fine, up to 100 pages and 30 MB.",
  ],
] as const;

function Extract() {
  const queryClient = useQueryClient();
  const docType = "invoice";
  const [jobs, setJobs] = useState<Job[]>([]);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const running = useRef(0);
  const queue = useRef<Job[]>([]);

  const update = (key: string, patch: Partial<Job>) =>
    setJobs((js) => js.map((j) => (j.key === key ? { ...j, ...patch } : j)));

  const pump = useCallback(() => {
    while (running.current < PARALLEL && queue.current.length) {
      const job = queue.current.shift()!;
      running.current += 1;
      update(job.key, { state: "pending" });
      uploadAndWait(job.file, {
        docType: job.docType,
        onStatus: (s) => update(job.key, { state: s }),
      })
        .then((extraction) => {
          update(job.key, { state: extraction.status, extraction });
        })
        .catch((e) => {
          const limited = isLimitReached(e);
          update(job.key, { state: "error", error: errorMessage(e), limited });
          if (limited) {
            // Every other upload would be refused too; stop them here.
            const held = new Set(queue.current.map((q) => q.key));
            queue.current = [];
            setJobs((js) =>
              js.map((j) =>
                held.has(j.key)
                  ? {
                      ...j,
                      state: "error",
                      error: "Not uploaded, the monthly limit is reached",
                      limited: true,
                    }
                  : j,
              ),
            );
          }
        })
        .finally(() => {
          running.current -= 1;
          queryClient.invalidateQueries({ queryKey: USAGE_KEY });
          queryClient.invalidateQueries({ queryKey: ["extractions"] });
          pump();
        });
    }
  }, [queryClient]);

  const add = (files: FileList | File[]) => {
    const next = [...files].map((file) => ({
      key: `${file.name}-${file.size}-${Math.random().toString(36).slice(2)}`,
      file,
      docType,
      state: "waiting" as const,
    }));
    if (!next.length) return;
    setJobs((js) => [...next, ...js]);
    queue.current.push(...next);
    pump();
  };

  const retry = (job: Job) => {
    const again = {
      ...job,
      state: "waiting" as const,
      error: undefined,
      limited: undefined,
      extraction: undefined,
    };
    update(job.key, again);
    queue.current.push(again);
    pump();
  };

  const active = jobs.filter((j) =>
    ["waiting", "pending", "queued", "processing"].includes(j.state),
  ).length;
  const done = jobs.filter((j) => j.state === "completed").length;
  const failed = jobs.filter(
    (j) => j.state === "failed" || j.state === "error",
  ).length;

  // One small burst when a whole batch has finished and at least one invoice read cleanly.
  const [party, setParty] = useState(0);
  const wasActive = useRef(0);
  useEffect(() => {
    if (wasActive.current > 0 && active === 0 && done > 0)
      setParty((p) => p + 1);
    wasActive.current = active;
  }, [active, done]);

  let pose: Pose = "upload";
  let status = "Drop invoices anywhere in this box.";
  if (dragging) {
    status = "Let go to upload.";
  } else if (active) {
    pose = "scan";
    status = `Reading ${active} invoice${active === 1 ? "" : "s"}. You can leave this page; they keep going.`;
  } else if (failed && !done) {
    pose = "review";
    status =
      "That file couldn't be read. A sharper scan or the original PDF usually works.";
  } else if (done) {
    pose = "done";
    status =
      done === 1
        ? "Done. Open it to check the values."
        : `All ${done} done. Open each to check the values.`;
  }

  return (
    <>
      <PageHeader
        title="Upload invoices"
        subtitle="Drop as many as you like. They're read two at a time, and you can keep working while they finish."
      />

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0">
          <label
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              add(e.dataTransfer.files);
            }}
            className={cn(
              "group relative grid min-h-[19rem] cursor-pointer items-center overflow-hidden rounded-[10px] border-[1.5px] border-dashed bg-sheet px-8 py-10 transition-colors focus-within:border-plum sm:grid-cols-[minmax(0,1fr)_12rem] sm:px-12",
              dragging
                ? "border-plum bg-plum-wash"
                : "border-rule-strong hover:border-plum/60",
            )}
          >
            <input
              ref={input}
              type="file"
              multiple
              accept={ACCEPT}
              className="sr-only"
              onChange={(e) => {
                if (e.target.files) add(e.target.files);
                e.target.value = "";
              }}
            />
            <div>
              <span className="grid h-11 w-11 place-items-center rounded-md border border-rule bg-ledger text-plum">
                <FileUp className="h-5 w-5" strokeWidth={1.75} />
              </span>
              <p className="mt-5 text-[22px] font-semibold tracking-[-0.01em] text-ink">
                {dragging ? "Let go to upload" : "Drop invoices here"}
              </p>
              <p className="mt-1.5 text-[14px] text-pencil">
                or{" "}
                <span className="font-medium text-plum underline-offset-4 group-hover:underline">
                  choose files
                </span>
                . PDF, JPG, PNG, WebP or TIFF, up to 30 MB each.
              </p>
              <p className="mt-6 text-[13px] text-pencil" aria-live="polite">
                {status}
              </p>
            </div>
            <div
              className="pointer-events-none hidden self-end sm:block"
              aria-hidden
            >
              <Bear
                pose={pose}
                bubble="none"
                catching={dragging}
                celebrate={party}
                glow={false}
                className="-mb-10 ml-auto w-44"
              />
            </div>
          </label>

          {jobs.length > 0 && (
            <section className="sheet mt-8 overflow-hidden rounded-[10px]">
              <header className="flex items-center justify-between border-b border-rule px-6 py-3.5">
                <h2 className="text-[14px] font-semibold">
                  This upload{" "}
                  <span className="font-normal text-pencil">
                    {done} done{active ? `, ${active} in progress` : ""}
                    {failed ? `, ${failed} failed` : ""}
                  </span>
                </h2>
                {!active && (
                  <button
                    onClick={() => setJobs([])}
                    className="text-[13px] text-pencil transition-colors hover:text-ink"
                  >
                    Clear list
                  </button>
                )}
              </header>
              <ul className="divide-y divide-rule">
                {jobs.map((j) => {
                  const bad = j.state === "failed" || j.state === "error";
                  const busy = ["pending", "queued", "processing"].includes(
                    j.state,
                  );
                  return (
                    <li
                      key={j.key}
                      className="flex items-center gap-4 px-6 py-3.5"
                    >
                      <span
                        className={cn(
                          "grid h-8 w-8 shrink-0 place-items-center rounded-full",
                          j.state === "completed"
                            ? "bg-tick-wash text-tick"
                            : bad
                              ? "bg-stamp-wash text-stamp"
                              : "bg-ledger text-pencil",
                        )}
                      >
                        {j.state === "completed" ? (
                          <Check className="h-4 w-4" strokeWidth={2.25} />
                        ) : bad ? (
                          <TriangleAlert className="h-4 w-4" />
                        ) : (
                          <Loader2
                            className={cn(
                              "h-4 w-4",
                              j.state !== "waiting" && "animate-spin",
                            )}
                          />
                        )}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[14px] font-medium">
                          {(j.extraction &&
                            headline(j.extraction.result?.fields)) ??
                            j.file.name}
                        </p>
                        <p
                          className={cn(
                            "truncate text-xs",
                            bad ? "text-stamp" : "text-pencil",
                          )}
                        >
                          {STATE_LABEL[j.state]}
                          {j.extraction?.error &&
                            `: ${j.extraction.error.message}`}
                          {j.error && `: ${j.error}`}
                          {!bad &&
                            `, ${j.file.name}, ${formatBytes(j.file.size)}`}
                        </p>
                        {busy && (
                          <div className="mt-2 h-0.5 overflow-hidden rounded-full bg-rule">
                            <div
                              className="h-full rounded-full bg-plum transition-[width] duration-700"
                              style={{
                                width:
                                  j.state === "pending"
                                    ? "20%"
                                    : j.state === "queued"
                                      ? "45%"
                                      : "80%",
                              }}
                            />
                          </div>
                        )}
                      </div>
                      {j.state === "completed" && j.extraction && (
                        <Link
                          to="/documents/$id"
                          params={{ id: j.extraction.id }}
                          className={buttonClass("secondary", "sm")}
                        >
                          Check values <ArrowRight />
                        </Link>
                      )}
                      {bad && j.limited && (
                        <Link
                          to="/billing"
                          className={buttonClass("secondary", "sm")}
                        >
                          Upgrade plan <ArrowRight />
                        </Link>
                      )}
                      {bad && !j.limited && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => retry(j)}
                        >
                          <RotateCcw /> Try again
                        </Button>
                      )}
                      {j.state === "waiting" && (
                        <button
                          aria-label={`Remove ${j.file.name}`}
                          onClick={() => {
                            queue.current = queue.current.filter(
                              (q) => q.key !== j.key,
                            );
                            setJobs((js) => js.filter((x) => x.key !== j.key));
                          }}
                          className="grid h-8 w-8 place-items-center rounded-md text-pencil hover:bg-ledger hover:text-ink"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
        </div>

        <aside>
          <h2 className="text-[13px] font-semibold">Getting clean reads</h2>
          <ul className="mt-3 space-y-4">
            {TIPS.map(([t, b]) => (
              <li key={t} className="border-l-2 border-rule pl-4">
                <p className="text-[14px] font-medium text-ink">{t}</p>
                <p className="mt-0.5 text-[13px] leading-snug text-pencil">
                  {b}
                </p>
              </li>
            ))}
          </ul>
          <p className="mt-6 text-[13px] leading-snug text-pencil">
            Sending invoices from your own software instead?{" "}
            <Link
              to="/developers"
              className="font-medium text-plum underline-offset-4 hover:underline"
            >
              Use the API
            </Link>
            .
          </p>
        </aside>
      </div>
    </>
  );
}
