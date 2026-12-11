import { createFileRoute, Link } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  FileUp,
  Loader2,
  RotateCcw,
  TriangleAlert,
  X,
} from "lucide-react";
import { Bear, type Pose } from "@/components/bear/Bear";
import { AppShell, USAGE_KEY } from "@/components/brand/AppShell";
import { GlassCard, GradientButton, PageHeader } from "@/components/brand/ui";
import {
  errorMessage,
  uploadAndWait,
  type Extraction,
  type ExtractionStatus,
} from "@/lib/api";
import { formatBytes, headline } from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/extract")({
  head: () => ({ meta: [{ title: "New extraction · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Extract />
    </AppShell>
  ),
});

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,.gif,.xlsx,.csv";
const PARALLEL = 2;

type Job = {
  key: string;
  file: File;
  docType: string;
  state: "waiting" | ExtractionStatus | "error";
  extraction?: Extraction | undefined;
  error?: string | undefined;
};

const STATE_LABEL: Record<Job["state"], string> = {
  waiting: "Waiting in line",
  pending: "Uploading",
  queued: "In the queue",
  processing: "Bear is reading",
  completed: "Done",
  failed: "Could not read",
  error: "Upload failed",
};

function Extract() {
  const queryClient = useQueryClient();
  const types = useDocTypes();
  const [docType, setDocType] = useState("invoice");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [dragging, setDragging] = useState(false);
  const [party, setParty] = useState(0);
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
          if (extraction.status === "completed") setParty((p) => p + 1);
        })
        .catch((e) =>
          update(job.key, { state: "error", error: errorMessage(e) }),
        )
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

  let pose: Pose = "upload";
  let say: string | string[] = "Drop files here. I'll catch them.";
  if (dragging) {
    say = "Ooh, paper! Let go!";
  } else if (active) {
    pose = "scan";
    say = [
      "Beep… reading every page",
      "Checking GSTINs…",
      "Adding up the totals…",
    ];
  } else if (failed && !done) {
    pose = "review";
    say = "That one was hard to read. Try a clearer scan?";
  } else if (done) {
    pose = "done";
    say = done === 1 ? "Done! Have a look." : `All ${done} done!`;
  }

  const selected = types.byName(docType);

  return (
    <>
      <PageHeader
        title="New extraction"
        subtitle="Pick what you're uploading, then drop as many files as you like. You can keep working while the bear reads."
      />

      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        {types.items.map((t) => (
          <button
            key={t.name}
            onClick={() => setDocType(t.name)}
            className={cn(
              "rounded-2xl border p-4 text-left transition",
              docType === t.name
                ? "border-gold/50 bg-gold/[0.08] shadow-[0_20px_50px_-30px_oklch(0.86_0.12_85/0.7)]"
                : "border-white/10 bg-white/[0.03] hover:bg-white/[0.06]",
            )}
          >
            <p className="font-semibold">{t.label}</p>
            <p className="mt-1 text-sm text-muted-foreground">
              {t.description}
            </p>
          </button>
        ))}
      </div>

      <div className="grid items-stretch gap-6 lg:grid-cols-[1fr_17rem]">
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
            "group relative flex min-h-[18rem] cursor-pointer flex-col items-center justify-center rounded-[2rem] border-2 border-dashed p-10 text-center transition",
            dragging
              ? "border-gold bg-gold/[0.07] scale-[1.01]"
              : "border-white/15 bg-white/[0.03] hover:border-accent/50 hover:bg-white/[0.05]",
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
          <span className="grid h-16 w-16 place-items-center rounded-3xl bg-brand glow transition group-hover:scale-105">
            <FileUp className="h-7 w-7" />
          </span>
          <p className="mt-5 font-display text-2xl font-semibold">
            {dragging
              ? "Let go, he's got it"
              : `Drop ${selected?.label.toLowerCase() ?? "document"}s here`}
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            or{" "}
            <span className="text-accent underline-offset-4 group-hover:underline">
              browse your files
            </span>{" "}
            · PDF, images{docType !== "invoice" && ", Excel, CSV"} · up to 30 MB
          </p>
        </label>
        <GlassCard className="relative hidden items-end justify-center overflow-visible lg:flex">
          <Bear
            pose={pose}
            say={say}
            bubble="top"
            catching={dragging}
            celebrate={party}
            glow={false}
            className="w-52"
          />
        </GlassCard>
      </div>

      {jobs.length > 0 && (
        <GlassCard className="mt-8 p-0">
          <div className="flex items-center justify-between border-b hairline px-6 py-4">
            <h2 className="font-semibold">
              This session{" "}
              <span className="text-muted-foreground">
                · {done} done{active ? ` · ${active} in progress` : ""}
                {failed ? ` · ${failed} failed` : ""}
              </span>
            </h2>
            {!active && (
              <button
                onClick={() => setJobs([])}
                className="text-sm text-muted-foreground transition hover:text-foreground"
              >
                Clear
              </button>
            )}
          </div>
          <ul className="divide-y divide-white/[0.06]">
            {jobs.map((j) => (
              <li key={j.key} className="flex items-center gap-4 px-6 py-4">
                <span
                  className={cn(
                    "grid h-10 w-10 shrink-0 place-items-center rounded-xl",
                    j.state === "completed"
                      ? "bg-mint/15 text-mint"
                      : j.state === "failed" || j.state === "error"
                        ? "bg-destructive/20 text-[oklch(0.85_0.1_20)]"
                        : "bg-white/[0.06] text-accent",
                  )}
                >
                  {j.state === "completed" ? (
                    <CheckCircle2 className="h-5 w-5" />
                  ) : j.state === "failed" || j.state === "error" ? (
                    <TriangleAlert className="h-5 w-5" />
                  ) : (
                    <Loader2
                      className={cn(
                        "h-5 w-5",
                        j.state !== "waiting" && "animate-spin",
                      )}
                    />
                  )}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">
                    {(j.extraction && headline(j.extraction.result?.fields)) ??
                      j.file.name}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {j.file.name} · {formatBytes(j.file.size)} ·{" "}
                    {STATE_LABEL[j.state]}
                    {j.extraction?.error && ` · ${j.extraction.error.message}`}
                    {j.error && ` · ${j.error}`}
                  </p>
                  {["pending", "queued", "processing"].includes(j.state) && (
                    <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/10">
                      <div
                        className="h-full rounded-full bg-gold-grad transition-[width] duration-700"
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
                  <Link to="/documents/$id" params={{ id: j.extraction.id }}>
                    <GradientButton className="px-4 py-2">
                      Review <ArrowRight className="h-4 w-4" />
                    </GradientButton>
                  </Link>
                )}
                {(j.state === "error" || j.state === "failed") && (
                  <button
                    onClick={() => retry(j)}
                    className="inline-flex items-center gap-1.5 rounded-full border border-white/15 px-3 py-1.5 text-sm font-semibold hover:bg-white/10"
                  >
                    <RotateCcw className="h-3.5 w-3.5" /> Retry
                  </button>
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
                    className="grid h-8 w-8 place-items-center rounded-full text-muted-foreground hover:bg-white/10"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        </GlassCard>
      )}
    </>
  );
}
