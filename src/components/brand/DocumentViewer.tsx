import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  Download,
  ExternalLink,
  FileWarning,
  Loader2,
  Minus,
  PanelLeftClose,
  Plus,
  RotateCw,
} from "lucide-react";
import { api, errorMessage, saveBlob, type Extraction } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Types the browser can draw by itself. TIFF, Excel and CSV are offered as a download. */
const viewable = (type: string) =>
  type === "application/pdf" ||
  (type.startsWith("image/") && type !== "image/tiff");

/**
 * The uploaded invoice beside its values: the browser's PDF viewer for PDFs (pages,
 * zoom, search), a zoomable image for photos and scans.
 */
export function DocumentViewer({
  extraction,
  onHide,
  className,
}: {
  extraction: Extraction;
  onHide?: () => void;
  className?: string;
}) {
  const { id, file } = extraction;
  const q = useQuery({
    queryKey: ["extraction-file", id],
    queryFn: () => api.extractions.file(id),
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    retry: 1,
  });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!q.data) return;
    const u = URL.createObjectURL(q.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [q.data]);

  const [zoom, setZoom] = useState(1);
  const [turn, setTurn] = useState(0);
  const pdf = file.content_type === "application/pdf";
  const image = !pdf && viewable(file.content_type);

  return (
    <section
      aria-label="Original invoice"
      className={cn(
        "sheet flex min-h-0 flex-col overflow-hidden rounded-[10px]",
        className,
      )}
    >
      <header className="flex items-center gap-2 border-b border-rule bg-ledger/60 px-3 py-2">
        <div className="min-w-0 flex-1 px-1">
          <p className="truncate text-[13px] font-semibold text-ink">
            Original
          </p>
          <p className="truncate text-[11.5px] text-pencil">
            {file.filename} · {file.page_count} page
            {file.page_count === 1 ? "" : "s"}
          </p>
        </div>
        {image && (
          <div className="flex items-center rounded-md border border-rule-strong bg-sheet">
            <ToolButton
              label="Zoom out"
              onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}
            >
              <Minus />
            </ToolButton>
            <button
              onClick={() => setZoom(1)}
              className="tabular w-12 text-center font-mono text-[11.5px] text-pencil hover:text-ink"
              title="Fit to width"
            >
              {Math.round(zoom * 100)}%
            </button>
            <ToolButton
              label="Zoom in"
              onClick={() => setZoom((z) => Math.min(4, z + 0.25))}
            >
              <Plus />
            </ToolButton>
            <ToolButton
              label="Rotate"
              onClick={() => setTurn((t) => (t + 90) % 360)}
            >
              <RotateCw />
            </ToolButton>
          </div>
        )}
        {url && (
          <a
            href={url}
            target="_blank"
            rel="noreferrer"
            className="grid h-8 w-8 place-items-center rounded-md text-pencil hover:bg-ledger hover:text-ink [&_svg]:size-4"
            aria-label="Open in a new tab"
            title="Open in a new tab"
          >
            <ExternalLink />
          </a>
        )}
        {q.data && (
          <ToolButton
            label="Download the original"
            onClick={() => saveBlob(q.data, file.filename)}
          >
            <Download />
          </ToolButton>
        )}
        {onHide && (
          <ToolButton label="Hide the invoice" onClick={onHide}>
            <PanelLeftClose />
          </ToolButton>
        )}
      </header>

      <div className="relative min-h-0 flex-1 bg-ledger">
        {q.isLoading && (
          <div className="absolute inset-0 grid place-items-center text-[13px] text-pencil">
            <span className="inline-flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin text-plum" /> Opening the
              invoice
            </span>
          </div>
        )}
        {q.error && (
          <Fallback
            title="The original couldn't be opened"
            body={errorMessage(q.error)}
          />
        )}
        {url && !viewable(file.content_type) && (
          <Fallback
            title="No preview for this file type"
            body="Download it to look at the original next to these values."
          />
        )}
        {url && pdf && (
          <iframe
            title={`Original: ${file.filename}`}
            src={`${url}#view=FitH`}
            className="absolute inset-0 h-full w-full border-0"
          />
        )}
        {url && image && (
          <div className="absolute inset-0 overflow-auto p-4">
            <img
              src={url}
              alt={`Original: ${file.filename}`}
              style={{
                width: `${zoom * 100}%`,
                transform: `rotate(${turn}deg)`,
              }}
              className="mx-auto max-w-none origin-center rounded-[3px] bg-sheet shadow-sheet transition-[width,transform] duration-200"
            />
          </div>
        )}
      </div>
    </section>
  );
}

function ToolButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="grid h-8 w-8 place-items-center rounded-md text-pencil transition-colors hover:bg-ledger hover:text-ink [&_svg]:size-4"
    >
      {children}
    </button>
  );
}

function Fallback({ title, body }: { title: string; body: string }) {
  return (
    <div className="absolute inset-0 grid place-items-center px-8 text-center">
      <div>
        <FileWarning className="mx-auto h-6 w-6 text-pencil" />
        <p className="mt-3 text-[14px] font-medium text-ink">{title}</p>
        <p className="mt-1 text-[13px] text-pencil">{body}</p>
      </div>
    </div>
  );
}
