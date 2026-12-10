export interface PdfLinkOverlay {
  href: string;
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface PdfViewportLike {
  width: number;
  height: number;
  convertToViewportRectangle?: (rect: number[]) => number[];
}

interface RawPdfAnnotation {
  subtype?: unknown;
  url?: unknown;
  unsafeUrl?: unknown;
  rect?: unknown;
}

interface TauriInternalsLike {
  invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
}

const ALLOWED_SCHEMES = ['https://', 'http://', 'mailto:', 'tel:'] as const;

export function isSafePdfLinkUrl(raw: unknown): raw is string {
  if (typeof raw !== 'string') {
    return false;
  }
  const trimmed = raw.trim();
  if (!trimmed || /[\r\n\0]/.test(trimmed)) {
    return false;
  }
  const lower = trimmed.toLowerCase();
  return ALLOWED_SCHEMES.some((scheme) => lower.startsWith(scheme));
}

function toViewportBox(
  rect: readonly number[],
  viewport: PdfViewportLike,
): [number, number, number, number] {
  if (typeof viewport.convertToViewportRectangle === 'function') {
    const projected = viewport.convertToViewportRectangle([...rect]);
    if (Array.isArray(projected) && projected.length === 4) {
      return [projected[0], projected[1], projected[2], projected[3]];
    }
  }
  // Fallback PDF bottom-left -> CSS top-left transform for lightweight mocks
  const [x1, y1, x2, y2] = rect;
  return [x1, viewport.height - y1, x2, viewport.height - y2];
}

export function extractSafePdfLinks(
  annotations: readonly unknown[],
  viewport: PdfViewportLike,
): PdfLinkOverlay[] {
  const overlays: PdfLinkOverlay[] = [];

  for (const item of annotations) {
    if (!item || typeof item !== 'object') {
      continue;
    }
    const annot = item as RawPdfAnnotation;
    if (annot.subtype !== 'Link') {
      continue;
    }
    const candidateUrl = isSafePdfLinkUrl(annot.url)
      ? annot.url.trim()
      : isSafePdfLinkUrl(annot.unsafeUrl)
        ? annot.unsafeUrl.trim()
        : null;
    if (!candidateUrl) {
      continue;
    }
    if (
      !Array.isArray(annot.rect) ||
      annot.rect.length !== 4 ||
      !annot.rect.every((n) => typeof n === 'number' && Number.isFinite(n))
    ) {
      continue;
    }

    const [vx1, vy1, vx2, vy2] = toViewportBox(annot.rect, viewport);
    const left = Math.min(vx1, vx2);
    const top = Math.min(vy1, vy2);
    const width = Math.abs(vx2 - vx1);
    const height = Math.abs(vy2 - vy1);
    if (width < 1 || height < 1) {
      continue;
    }

    overlays.push({ href: candidateUrl, left, top, width, height });
  }

  return overlays;
}

/**
 * Open a validated external URL via the native Tauri host command when running
 * inside the desktop WebView (returning `true` so callers can prevent default
 * WebKitGTK link handling), or return `false` in a regular browser tab.
 */
export function openViaTauriIfAvailable(url: string): boolean {
  if (!isSafePdfLinkUrl(url)) {
    return false;
  }
  const tauriInternals = (
    window as unknown as { __TAURI_INTERNALS__?: TauriInternalsLike }
  ).__TAURI_INTERNALS__;
  if (typeof tauriInternals?.invoke === 'function') {
    void tauriInternals.invoke('open_external_url', { url }).catch(() => {
      window.open(url, '_blank', 'noopener,noreferrer');
    });
    return true;
  }
  return false;
}
