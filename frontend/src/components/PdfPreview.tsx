import {
  AlertTriangle,
  ExternalLink,
  FileText,
  Loader2,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import * as pdfjsLib from 'pdfjs-dist';
import { useEffect, useRef, useState } from 'react';
import {
  extractSafePdfLinks,
  openViaTauriIfAvailable,
} from '../utils/pdfLinks';

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString();

interface PdfPreviewProps {
  pdfUrl: string | null;
  pageCount: number | null;
  pageOverflow: boolean;
  isSinglePageStrategy: boolean;
  compileSuccess: boolean | null;
}

const MIN_ZOOM = 0.6;
const MAX_ZOOM = 2.0;
const ZOOM_STEP = 0.15;

export function PdfPreview({
  pdfUrl,
  pageCount,
  pageOverflow,
  isSinglePageStrategy,
  compileSuccess,
}: PdfPreviewProps) {
  const [zoom, setZoom] = useState(1.0);
  const [renderedPages, setRenderedPages] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const pagesContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const container = pagesContainerRef.current;
    if (!pdfUrl || !container) {
      setRenderedPages(0);
      setRenderError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;
    const abortController = new AbortController();

    async function renderPdf() {
      if (!pdfUrl || !container) {
        return;
      }
      setLoading(true);
      setRenderError(null);
      try {
        const response = await fetch(pdfUrl, { signal: abortController.signal });
        if (!response.ok) {
          throw new Error(`Unable to fetch PDF preview (HTTP ${response.status}).`);
        }
        const bytes = await response.arrayBuffer();
        if (cancelled) {
          return;
        }

        const loadingTask = pdfjsLib.getDocument({ data: new Uint8Array(bytes) });
        const pdfDoc = await loadingTask.promise;
        try {
          if (cancelled) {
            return;
          }

          container.innerHTML = '';
          const dpr = window.devicePixelRatio || 1;

          for (let pageNum = 1; pageNum <= pdfDoc.numPages; pageNum += 1) {
            const page = await pdfDoc.getPage(pageNum);
            if (cancelled) {
              return;
            }
            const viewport = page.getViewport({ scale: zoom * 1.15 });
            const pageWidth = Math.floor(viewport.width);
            const pageHeight = Math.floor(viewport.height);

            const pageWrapper = document.createElement('div');
            pageWrapper.dataset.testid = 'pdf-page-container';
            pageWrapper.className =
              'relative mx-auto rounded-md bg-white shadow-lg ring-1 ring-black/10';
            pageWrapper.style.width = `${pageWidth}px`;
            pageWrapper.style.height = `${pageHeight}px`;

            const canvas = document.createElement('canvas');
            const ctx = canvas.getContext('2d');
            if (!ctx) {
              continue;
            }
            canvas.width = Math.floor(viewport.width * dpr);
            canvas.height = Math.floor(viewport.height * dpr);
            canvas.style.width = `${pageWidth}px`;
            canvas.style.height = `${pageHeight}px`;
            canvas.className = 'block rounded-md';
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            await page.render({ canvasContext: ctx, viewport, canvas }).promise;
            pageWrapper.appendChild(canvas);

            if (typeof page.getAnnotations === 'function') {
              const annotations = await page.getAnnotations({ intent: 'display' });
              const linkOverlays = extractSafePdfLinks(annotations, viewport);
              for (const link of linkOverlays) {
                const anchor = document.createElement('a');
                anchor.dataset.testid = 'pdf-link-overlay';
                anchor.href = link.href;
                if (!link.href.toLowerCase().startsWith('mailto:') && !link.href.toLowerCase().startsWith('tel:')) {
                  anchor.target = '_blank';
                  anchor.rel = 'noopener noreferrer';
                }
                anchor.title = link.href;
                anchor.setAttribute('aria-label', `Open ${link.href}`);
                anchor.style.position = 'absolute';
                anchor.style.left = `${link.left}px`;
                anchor.style.top = `${link.top}px`;
                anchor.style.width = `${link.width}px`;
                anchor.style.height = `${link.height}px`;
                anchor.className =
                  'cursor-pointer rounded-[2px] transition-colors hover:bg-accent/10 hover:ring-1 hover:ring-accent/40';
                anchor.addEventListener('click', (event) => {
                  if (openViaTauriIfAvailable(link.href)) {
                    event.preventDefault();
                  }
                });
                pageWrapper.appendChild(anchor);
              }
            }

            if (!cancelled) {
              container.appendChild(pageWrapper);
            }
          }

          if (!cancelled) {
            setRenderedPages(pdfDoc.numPages);
          }
        } finally {
          await loadingTask.destroy();
        }
      } catch (err) {
        if (!cancelled && (err as Error).name !== 'AbortError') {
          setRenderError(
            err instanceof Error ? err.message : 'PDF preview failed to render.',
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    void renderPdf();

    return () => {
      cancelled = true;
      abortController.abort();
    };
  }, [pdfUrl, zoom]);

  const effectivePages = pageCount ?? (renderedPages > 0 ? renderedPages : null);

  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden rounded-xl border border-border-subtle bg-surface-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle px-3 py-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-text-primary">PDF Preview</span>
          {effectivePages !== null && (
            <span
              data-testid="page-count-badge"
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                pageOverflow
                  ? 'bg-red-500/15 text-red-400 ring-1 ring-red-500/30'
                  : isSinglePageStrategy
                    ? 'bg-emerald-500/15 text-emerald-500 dark:text-emerald-400'
                    : 'bg-surface-elevated text-text-secondary'
              }`}
            >
              {pageOverflow && <AlertTriangle className="h-3 w-3" />}
              {effectivePages} {effectivePages === 1 ? 'page' : 'pages'}
              {isSinglePageStrategy && !pageOverflow ? ' / 1 max' : ''}
              {pageOverflow ? ' • Overflow!' : ''}
            </span>
          )}
          {compileSuccess === false && (
            <span className="rounded-full bg-red-500/15 px-2 py-0.5 text-[11px] font-medium text-red-400">
              Compile errors
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Zoom out PDF"
            title="Zoom out"
            disabled={!pdfUrl || zoom <= MIN_ZOOM}
            onClick={() =>
              setZoom((prev) => Math.max(MIN_ZOOM, Number((prev - ZOOM_STEP).toFixed(2))))
            }
            className="inline-flex h-7 w-7 cursor-zoom-out items-center justify-center rounded-md border border-border-subtle bg-surface-elevated text-text-secondary transition-colors enabled:hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-45"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            aria-label="Reset PDF zoom"
            title="Reset zoom to 100%"
            disabled={!pdfUrl}
            onClick={() => setZoom(1.0)}
            className="cursor-pointer select-none rounded-md border border-border-subtle bg-surface-elevated px-2 py-1 text-[11px] font-medium text-text-secondary transition-colors enabled:hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-45"
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            aria-label="Zoom in PDF"
            title="Zoom in"
            disabled={!pdfUrl || zoom >= MAX_ZOOM}
            onClick={() =>
              setZoom((prev) => Math.min(MAX_ZOOM, Number((prev + ZOOM_STEP).toFixed(2))))
            }
            className="inline-flex h-7 w-7 cursor-zoom-in items-center justify-center rounded-md border border-border-subtle bg-surface-elevated text-text-secondary transition-colors enabled:hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-45"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          {pdfUrl && (
            <a
              href={pdfUrl}
              target="_blank"
              rel="noreferrer"
              aria-label="Open PDF in new tab"
              title="Open PDF in new tab"
              onClick={(event) => {
                if (openViaTauriIfAvailable(pdfUrl)) {
                  event.preventDefault();
                }
              }}
              className="ml-1 inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-md border border-border-subtle bg-surface-elevated text-text-secondary transition-colors hover:text-text-primary"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          )}
        </div>
      </div>

      <div
        className={`relative flex-1 overflow-auto bg-surface-base/70 p-4 ${
          loading ? 'cursor-progress' : 'cursor-default'
        }`}
      >
        {!pdfUrl && (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-text-muted">
            <FileText className="h-10 w-10 opacity-40" />
            <p className="text-xs font-medium text-text-secondary">
              No compiled PDF yet
            </p>
            <p className="max-w-xs text-[11px]">
              Generate a document or click Recompile (Ctrl+Enter) to preview the rendered
              PDF here.
            </p>
          </div>
        )}

        {loading && (
          <div className="mb-3 flex items-center justify-center gap-2 text-xs text-text-secondary">
            <Loader2 className="h-4 w-4 animate-spin text-accent" />
            <span>Rendering PDF preview...</span>
          </div>
        )}

        {renderError && (
          <div
            role="alert"
            className="mx-auto max-w-md rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-400"
          >
            {renderError}
          </div>
        )}

        <div ref={pagesContainerRef} className="space-y-4" />
      </div>
    </div>
  );
}
