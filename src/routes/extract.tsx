import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { ArrowRight } from "lucide-react";
import { Bear, type Pose } from "@/components/bear/Bear";
import { AppShell } from "@/components/brand/AppShell";
import { UploadJob } from "@/components/brand/UploadJob";
import { buttonClass, PageHeader } from "@/components/brand/ui";
import { needsReview } from "@/lib/fields";
import { ACCEPT, MAX_MB, useUploads } from "@/lib/uploads";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/extract")({
  head: () => ({ meta: [{ title: "Upload invoices · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Extract />
    </AppShell>
  ),
});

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
  const { jobs, add, retry, remove, clear, counts } = useUploads();
  const { active, done, failed } = counts;
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const finished = jobs.filter((j) => j.state === "completed" && j.extraction);
  const toReview = finished.filter(
    (j) =>
      needsReview(j.extraction!) ||
      (j.extraction!.result?.checks ?? []).some((c) => !c.passed),
  );
  const clean = finished.length - toReview.length;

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

      <div className="grid grid-cols-1 items-start gap-7 lg:grid-cols-2">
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
              "group relative flex min-h-[420px] cursor-pointer flex-col justify-between gap-7 rounded-[20px] border-2 border-dashed bg-sheet p-9 transition-colors focus-within:border-plum",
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
            <div className="pointer-events-none w-[118px]" aria-hidden>
              <Bear
                pose={pose}
                catching={dragging}
                celebrate={party}
                glow={false}
                className="w-full"
              />
            </div>
            <div>
              <p className="font-display text-[34px] font-extrabold leading-none tracking-[-0.03em] text-ink">
                {dragging ? "Let go to upload" : "Drop the pile here"}
              </p>
              <p className="mt-2.5 text-[15.5px] leading-normal text-pencil">
                or{" "}
                <span className="font-semibold text-plum underline">
                  choose files
                </span>
                . PDF, JPG, PNG, WebP or TIFF, up to {MAX_MB} MB and 100 pages
                each.
              </p>
              <p className="mt-3 text-[13px] text-pencil" aria-live="polite">
                {status}
              </p>
            </div>
            <div className="grid gap-2.5 border-t border-rule pt-[18px] text-[14px] text-pencil">
              {TIPS.map(([t]) => (
                <span key={t}>{t}</span>
              ))}
            </div>
          </label>
        </div>

        <div className="min-w-0">
          {jobs.length === 0 && (
            <section className="sheet flex min-h-[420px] flex-col items-center justify-center rounded-[20px] px-8 text-center">
              <p className="font-display text-[20px] font-bold tracking-[-0.02em]">
                Nothing uploaded yet
              </p>
              <p className="mt-2 max-w-[34ch] text-[14.5px] text-pencil">
                Files you drop show up here as they're read and checked. Sending
                invoices from your own software instead?{" "}
                <Link
                  to="/developers"
                  className="font-medium text-plum underline-offset-4 hover:underline"
                >
                  Use the API
                </Link>
                .
              </p>
            </section>
          )}
          {jobs.length > 0 && (
            <section className="sheet overflow-hidden rounded-[20px]">
              <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-6 py-3.5">
                <div>
                  <h2 className="font-display text-[18px] font-bold tracking-[-0.015em]">
                    This upload
                  </h2>
                  <p className="mt-0.5 flex flex-wrap gap-x-3 text-[12.5px] text-pencil">
                    {active > 0 && (
                      <span>
                        <span className="tabular font-medium text-ink">
                          {active}
                        </span>{" "}
                        in progress
                      </span>
                    )}
                    {clean > 0 && (
                      <span>
                        <span className="tabular font-medium text-tick">
                          {clean}
                        </span>{" "}
                        clear
                      </span>
                    )}
                    {toReview.length > 0 && (
                      <span>
                        <span className="tabular font-medium text-ink">
                          {toReview.length}
                        </span>{" "}
                        to check
                      </span>
                    )}
                    {failed > 0 && (
                      <span>
                        <span className="tabular font-medium text-stamp">
                          {failed}
                        </span>{" "}
                        failed
                      </span>
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {!active && toReview[0]?.extraction && (
                    <Link
                      to="/documents/$id"
                      params={{ id: toReview[0].extraction.id }}
                      className={buttonClass("primary", "sm")}
                    >
                      Review{" "}
                      {toReview.length === 1 ? "it" : `the ${toReview.length}`}{" "}
                      <ArrowRight />
                    </Link>
                  )}
                  {!active && finished.length > 0 && (
                    <Link
                      to="/documents"
                      className={buttonClass("secondary", "sm")}
                    >
                      All documents
                    </Link>
                  )}
                  {!active && (
                    <button
                      onClick={clear}
                      className="px-2 text-[13px] text-pencil transition-colors hover:text-ink"
                    >
                      Clear list
                    </button>
                  )}
                </div>
              </header>
              <ul className="divide-y divide-rule">
                {jobs.map((j) => (
                  <UploadJob
                    key={j.key}
                    job={j}
                    onRetry={() => retry(j)}
                    onRemove={() => remove(j.key)}
                  />
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
