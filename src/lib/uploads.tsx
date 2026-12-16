import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  errorMessage,
  isLimitReached,
  uploadAndWait,
  type Extraction,
  type ExtractionStatus,
} from "@/lib/api";

/**
 * The upload queue lives above the routes, so invoices keep uploading and their
 * progress stays visible (the tray in AppShell) when the user leaves the Upload page.
 */

export const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,.gif";
const ACCEPT_SET = new Set(ACCEPT.split(","));
export const MAX_MB = 30;
const PARALLEL = 2;

export type JobState = "waiting" | ExtractionStatus | "error";

export type Job = {
  key: string;
  file: File;
  docType: string;
  state: JobState;
  extraction?: Extraction | undefined;
  error?: string | undefined;
  /** Refused with 402: the plan's monthly document limit is used up. */
  limited?: boolean | undefined;
  /** The account had this exact file already; the existing extraction came back. */
  duplicate?: boolean | undefined;
  /** When the upload started, and when it last changed state (ms). */
  startedAt?: number | undefined;
  finishedAt?: number | undefined;
};

export const isBusy = (s: JobState) =>
  s === "pending" || s === "queued" || s === "processing";
export const isBad = (s: JobState) => s === "failed" || s === "error";

type Uploads = {
  jobs: Job[];
  add: (files: FileList | File[], docType?: string) => void;
  retry: (job: Job) => void;
  remove: (key: string) => void;
  clear: () => void;
  counts: { active: number; done: number; failed: number };
};

const Ctx = createContext<Uploads | null>(null);

/** Why a file can't be sent, checked before it uses an upload. */
function refuse(file: File): string | null {
  const ext = `.${file.name.split(".").at(-1)?.toLowerCase() ?? ""}`;
  if (!ACCEPT_SET.has(ext))
    return "Not a supported file. Use a PDF or an image (JPG, PNG, WebP, TIFF)";
  if (file.size > MAX_MB * 1024 * 1024)
    return `Larger than ${MAX_MB} MB. Split it, or compress the scan`;
  if (file.size === 0) return "The file is empty";
  return null;
}

export function UploadProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [jobs, setJobs] = useState<Job[]>([]);
  const running = useRef(0);
  const queue = useRef<Job[]>([]);

  const update = (key: string, patch: Partial<Job>) =>
    setJobs((js) => js.map((j) => (j.key === key ? { ...j, ...patch } : j)));

  const pump = useCallback(() => {
    while (running.current < PARALLEL && queue.current.length) {
      const job = queue.current.shift()!;
      running.current += 1;
      update(job.key, { state: "pending", startedAt: Date.now() });
      uploadAndWait(job.file, {
        docType: job.docType,
        onUploaded: (extraction, duplicate) =>
          update(job.key, { extraction, duplicate }),
        onStatus: (s) => update(job.key, { state: s }),
      })
        .then((extraction) => {
          update(job.key, {
            state: extraction.status,
            extraction,
            finishedAt: Date.now(),
          });
        })
        .catch((e) => {
          const limited = isLimitReached(e);
          update(job.key, {
            state: "error",
            error: errorMessage(e),
            limited,
            finishedAt: Date.now(),
          });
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
          queryClient.invalidateQueries({ queryKey: ["usage"] });
          queryClient.invalidateQueries({ queryKey: ["extractions"] });
          pump();
        });
    }
  }, [queryClient]);

  const add = useCallback(
    (files: FileList | File[], docType = "invoice") => {
      const next: Job[] = [...files].map((file) => {
        const why = refuse(file);
        return {
          key: `${file.name}-${file.size}-${Math.random().toString(36).slice(2)}`,
          file,
          docType,
          state: why ? "error" : "waiting",
          error: why ?? undefined,
        };
      });
      if (!next.length) return;
      setJobs((js) => [...next, ...js]);
      queue.current.push(...next.filter((j) => j.state === "waiting"));
      pump();
    },
    [pump],
  );

  const retry = useCallback(
    (job: Job) => {
      const again: Job = {
        ...job,
        state: "waiting",
        error: undefined,
        limited: undefined,
        extraction: undefined,
        duplicate: undefined,
        startedAt: undefined,
        finishedAt: undefined,
      };
      update(job.key, again);
      queue.current.push(again);
      pump();
    },
    [pump],
  );

  const remove = useCallback((key: string) => {
    queue.current = queue.current.filter((q) => q.key !== key);
    setJobs((js) => js.filter((x) => x.key !== key));
  }, []);

  const clear = useCallback(
    () =>
      setJobs((js) =>
        js.filter((j) => isBusy(j.state) || j.state === "waiting"),
      ),
    [],
  );

  const counts = useMemo(
    () => ({
      active: jobs.filter((j) => j.state === "waiting" || isBusy(j.state))
        .length,
      done: jobs.filter((j) => j.state === "completed").length,
      failed: jobs.filter((j) => isBad(j.state)).length,
    }),
    [jobs],
  );

  const value = useMemo(
    () => ({ jobs, add, retry, remove, clear, counts }),
    [jobs, add, retry, remove, clear, counts],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useUploads(): Uploads {
  const v = useContext(Ctx);
  if (!v) throw new Error("useUploads must be used inside UploadProvider");
  return v;
}
