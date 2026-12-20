import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FileWarning,
  Loader2,
  Minus,
  PanelLeftClose,
  Plus,
  RotateCw,
  Scan,
} from "lucide-react";
import { PdfPages, type PdfPagesHandle } from "@/components/brand/PdfPages";
import { api, errorMessage, saveBlob, type Extraction } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Types the browser can draw by itself. TIFF, Excel and CSV are offered as a download. */
const viewable = (type: string) =>
  type === "application/pdf" ||
  (type.startsWith("image/") && type !== "image/tiff");

/**
 * The uploaded invoice beside its values. PDFs are drawn with pdf.js and images
 * shown as they are, both under one toolbar: pages, zoom, fit, rotate.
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
  const [pages, setPages] = useState(file.page_count || 1);
  const [page, setPage] = useState(1);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const pagesRef = useRef<PdfPagesHandle>(null);
  const goTo = (n: number) => {
    const p = Math.min(pages, Math.max(1, n));
    setPage(p);
    pagesRef.current?.goTo(p);
  };
  const tools = (pdf || image) && !!url && !pdfError;

  return (
    <section
      aria-label="Original invoice"
      className={cn(
        "sheet flex min-h-0 flex-col overflow-hidden rounded-2xl",
        className,
      )}
    >
      <header className="flex items-center gap-2 border-b border-rule px-3 py-2.5">
        <div className="min-w-0 flex-1 px-1">
          <p className="truncate text-[13px] font-semibold text-ink">
            Original
          </p>
          <p className="truncate text-[11.5px] text-pencil">
            {file.filename} · {file.page_count} page
            {file.page_count === 1 ? "" : "s"}
          </p>
        </div>
        {url && (
          <a
            href={url}
            target="_blank"
            rel="noreferrer"
            className="grid h-8 w-8 place-items-center rounded-lg text-pencil transition-colors hover:bg-plum-wash hover:text-plum [&_svg]:size-4"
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

      {tools && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-ledger/70 px-3 py-2">
          {pdf ? (
            <div className="tool-group">
              <ToolButton
                label="Previous page"
                onClick={() => goTo(page - 1)}
                disabled={page <= 1}
              >
                <ChevronLeft />
              </ToolButton>
              <span className="tabular px-1.5 text-[12.5px] text-pencil">
                <span className="font-semibold text-ink">{page}</span> / {pages}
              </span>
              <ToolButton
                label="Next page"
                onClick={() => goTo(page + 1)}
                disabled={page >= pages}
              >
                <ChevronRight />
              </ToolButton>
            </div>
          ) : (
            <span />
          )}
          <div className="flex items-center gap-2">
            <div className="tool-group">
              <ToolButton
                label="Zoom out"
                onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}
                disabled={zoom <= 0.5}
              >
                <Minus />
              </ToolButton>
              <span className="tabular w-11 text-center text-[12.5px] font-semibold text-ink">
                {Math.round(zoom * 100)}%
              </span>
              <ToolButton
                label="Zoom in"
                onClick={() => setZoom((z) => Math.min(4, z + 0.25))}
                disabled={zoom >= 4}
              >
                <Plus />
              </ToolButton>
            </div>
            <div className="tool-group">
              <ToolButton
                label="Fit to width"
                onClick={() => setZoom(1)}
                active={zoom === 1}
              >
                <Scan />
              </ToolButton>
              <ToolButton
                label="Rotate"
                onClick={() => setTurn((t) => (t + 90) % 360)}
              >
                <RotateCw />
              </ToolButton>
            </div>
          </div>
        </div>
      )}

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
        {pdfError && (
          <Fallback
            title="The PDF couldn't be drawn"
            body="Open it in a new tab or download it to look at it."
          />
        )}
        {q.data && pdf && !pdfError && (
          <PdfPages
            ref={pagesRef}
            data={q.data}
            zoom={zoom}
            turn={turn}
            onPages={setPages}
            onPage={setPage}
            onError={setPdfError}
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
  disabled,
  active,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
  disabled?: boolean;
  active?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      disabled={disabled}
      aria-pressed={active}
      className={cn(
        "grid h-8 w-8 place-items-center rounded-lg text-pencil transition-colors hover:bg-plum-wash hover:text-plum disabled:pointer-events-none disabled:opacity-35 [&_svg]:size-4",
        active && "bg-plum-wash text-plum",
      )}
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
