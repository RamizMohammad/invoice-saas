import {
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type Ref,
} from "react";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { Loader2 } from "lucide-react";

export type PdfPagesHandle = { goTo: (page: number) => void };

/**
 * Draws every page of a PDF with pdf.js, so the viewer can use our own toolbar
 * instead of the browser's. zoom 1 fits the page to the panel's width.
 */
export function PdfPages({
  data,
  zoom,
  turn,
  onPages,
  onPage,
  onError,
  ref,
}: {
  data: Blob;
  zoom: number;
  turn: number;
  onPages: (n: number) => void;
  onPage: (n: number) => void;
  onError: (message: string) => void;
  ref?: Ref<PdfPagesHandle>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [width, setWidth] = useState(0);

  // Load the document. pdf.js is imported here so it never runs on the server.
  useEffect(() => {
    let live = true;
    let task: { destroy: () => Promise<void> } | null = null;
    void (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        const worker = await import("pdfjs-dist/build/pdf.worker.min.mjs?url");
        pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
        const t = pdfjs.getDocument({
          data: new Uint8Array(await data.arrayBuffer()),
        });
        task = t;
        const d = await t.promise;
        if (!live) return void t.destroy();
        setDoc(d);
        onPages(d.numPages);
      } catch (err) {
        if (live)
          onError(err instanceof Error ? err.message : "Unreadable PDF");
      }
    })();
    return () => {
      live = false;
      void task?.destroy();
    };
    // onPages/onError are only reported to; reloading on their identity would refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // Track the panel width so "fit" follows the layout.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      if (e) setWidth(Math.floor(e.contentRect.width));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Report the page that fills most of the view.
  useEffect(() => {
    const el = box.current;
    if (!el || !doc) return;
    const seen = new Map<number, number>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries)
          seen.set(
            Number((e.target as HTMLElement).dataset["page"]),
            e.intersectionRatio,
          );
        let best = 1;
        let ratio = -1;
        for (const [p, r] of seen) if (r > ratio) [best, ratio] = [p, r];
        onPage(best);
      },
      { root: el, threshold: [0, 0.25, 0.5, 0.75, 1] },
    );
    el.querySelectorAll("[data-page]").forEach((n) => io.observe(n));
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc]);

  useImperativeHandle(ref, () => ({
    goTo(page) {
      box.current
        ?.querySelector(`[data-page="${page}"]`)
        ?.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  }));

  return (
    <div ref={box} className="absolute inset-0 overflow-auto px-4 py-4">
      {!doc && (
        <div className="grid h-full place-items-center text-[13px] text-pencil">
          <span className="inline-flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin text-plum" /> Opening the
            invoice
          </span>
        </div>
      )}
      {doc && width > 0 && (
        <div className="flex flex-col items-center gap-4">
          {Array.from({ length: doc.numPages }, (_, i) => (
            <PdfPage
              key={i}
              doc={doc}
              n={i + 1}
              fit={width - 32}
              zoom={zoom}
              turn={turn}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function PdfPage({
  doc,
  n,
  fit,
  zoom,
  turn,
}: {
  doc: PDFDocumentProxy;
  n: number;
  fit: number;
  zoom: number;
  turn: number;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);

  useEffect(() => {
    let task: { cancel: () => void; promise: Promise<void> } | null = null;
    let live = true;
    void (async () => {
      const page = await doc.getPage(n);
      if (!live) return;
      const base = page.getViewport({ scale: 1, rotation: turn });
      const scale = (fit / base.width) * zoom;
      const vp = page.getViewport({ scale, rotation: turn });
      const dpr = window.devicePixelRatio || 1;
      const c = canvas.current;
      if (!c) return;
      c.width = Math.floor(vp.width * dpr);
      c.height = Math.floor(vp.height * dpr);
      setSize({ w: vp.width, h: vp.height });
      task = page.render({
        canvas: c,
        viewport: vp,
        transform: dpr === 1 ? undefined : [dpr, 0, 0, dpr, 0, 0],
      });
      await task.promise.catch(() => undefined);
    })();
    return () => {
      live = false;
      task?.cancel();
    };
  }, [doc, n, fit, zoom, turn]);

  return (
    <div
      data-page={n}
      className="shrink-0 overflow-hidden rounded-[4px] bg-white shadow-sheet ring-1 ring-black/5"
      style={
        size
          ? { width: size.w, height: size.h }
          : { width: fit, aspectRatio: "1 / 1.414" }
      }
    >
      <canvas
        ref={canvas}
        aria-label={`Page ${n}`}
        style={size ? { width: size.w, height: size.h } : undefined}
        className="block"
      />
    </div>
  );
}
