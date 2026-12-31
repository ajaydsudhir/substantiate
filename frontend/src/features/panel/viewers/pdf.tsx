import { useEffect, useState } from "react";
import { apiFetchBlob } from "../../../api/client";
import type { BoundingBox, Span } from "../../../api/types";
import { Skeleton } from "../../../components/ui/Skeleton";

/**
 * Overlay box for a passage on its PDF page, in CSS pixels. Stored boxes are PDF points
 * with the origin at the top-left, so the scale alone maps them. Null when the span is
 * not a page box on this page.
 */
export function pdfHighlight(
  span: Span | null,
  page: number | null,
  scale: number,
): { left: number; top: number; width: number; height: number } | null {
  if (span === null || span.kind !== "page_bbox" || span.page !== page) return null;
  const box: BoundingBox = span.bbox;
  return {
    left: box.x0 * scale,
    top: box.y0 * scale,
    width: (box.x1 - box.x0) * scale,
    height: (box.y1 - box.y0) * scale,
  };
}

/** Pixels per PDF point. The page fills a 640 px column; the scale never exceeds 2. */
export function fitScale(pageWidthPoints: number, columnPixels = 640): number {
  return Math.min(2, columnPixels / pageWidthPoints);
}

/**
 * One page of the session's own PDF upload, drawn with PDF.js and the passage box over it.
 * PDF.js loads only here, so the initial bundle does not carry it. The document is drawn
 * as pixels and its links are not followed; a password-protected file shows an error.
 */
export function PdfPassage({
  documentUrl,
  sessionId,
  page,
  span,
}: {
  documentUrl: string;
  sessionId: string | null;
  page: number | null;
  span: Span | null;
}) {
  const [state, setState] = useState<
    { status: "loading" } | { status: "ready"; scale: number } | { status: "error" }
  >({ status: "loading" });
  const [canvas, setCanvas] = useState<HTMLCanvasElement | null>(null);

  useEffect(() => {
    if (canvas === null || page === null) return;
    let cancelled = false;
    let destroy: (() => Promise<void>) | null = null;
    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = new URL(
          "pdfjs-dist/build/pdf.worker.min.mjs",
          import.meta.url,
        ).href;
        const bytes = await apiFetchBlob(documentUrl, sessionId ?? undefined);
        const task = pdfjs.getDocument({ data: await bytes.arrayBuffer() });
        destroy = () => task.destroy();
        const pdf = await task.promise;
        if (cancelled) {
          void task.destroy();
          return;
        }
        const pdfPage = await pdf.getPage(page);
        const base = pdfPage.getViewport({ scale: 1 });
        const scale = fitScale(base.width);
        const viewport = pdfPage.getViewport({ scale });
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await pdfPage.render({ canvas, viewport }).promise;
        if (!cancelled) setState({ status: "ready", scale });
      } catch {
        if (!cancelled) setState({ status: "error" });
      }
    })();
    return () => {
      cancelled = true;
      void destroy?.();
    };
  }, [canvas, documentUrl, sessionId, page]);

  if (page === null) {
    return <p className="text-dense text-fg-muted">This passage has no page number.</p>;
  }
  const box = state.status === "ready" ? pdfHighlight(span, page, state.scale) : null;
  return (
    <div className="relative inline-block max-w-full">
      {state.status === "loading" ? (
        <Skeleton className="h-64 w-[640px] max-w-full" />
      ) : null}
      {state.status === "error" ? (
        <p className="text-dense text-fg-muted">This page could not be shown.</p>
      ) : null}
      <canvas
        ref={setCanvas}
        aria-label={`Page ${page} of the uploaded document`}
        className={state.status === "ready" ? "block max-w-full" : "hidden"}
      />
      {box ? (
        <div
          data-testid="pdf-highlight"
          className="pointer-events-none absolute border-2 border-accent bg-accent/15"
          style={box}
        />
      ) : null}
    </div>
  );
}
