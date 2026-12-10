import type {
  BlueprintResponse,
  CompileLatexRequest,
  CompileResponse,
  ExtractJdImageRequest,
  ExtractJdImageResponse,
  FixLatexRequest,
  GenerateLatexRequest,
  GenerateRequest,
  HealthResponse,
  LatexGenerationResponse,
  ResolveStrategyRequest,
  SaveDocumentRequest,
  SaveDocumentResponse,
  StrategyResolution,
  StreamEvent,
} from './types';

export const DEFAULT_API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000';

export class ApiError extends Error {
  public readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function formatValidationDetail(detail: unknown): string | null {
  if (typeof detail === 'string') {
    return detail;
  }
  if (!Array.isArray(detail)) {
    return detail !== undefined ? JSON.stringify(detail) : null;
  }
  const parts = detail
    .map((item) => {
      if (!item || typeof item !== 'object') {
        return String(item);
      }
      const record = item as { loc?: unknown; msg?: unknown };
      const loc = Array.isArray(record.loc) ? record.loc.join('.') : '';
      const msg = typeof record.msg === 'string' ? record.msg : JSON.stringify(item);
      return loc ? `${loc}: ${msg}` : msg;
    })
    .filter(Boolean);
  return parts.length > 0 ? parts.join(' | ') : null;
}

async function parseJsonResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      const formatted = formatValidationDetail(errBody.detail);
      if (formatted) {
        detail = formatted;
      }
    } catch {
      const text = await response.text().catch(() => '');
      if (text) {
        detail = text;
      }
    }
    const maybeStaleBackend =
      (response.status === 404 &&
        (response.url.includes('/api/jd/extract-image') ||
          response.url.includes('/api/pipeline/latex/stream'))) ||
      (response.status === 422 && detail.includes('body.strategy'));
    if (maybeStaleBackend) {
      detail = `${detail} (Restart the local FastAPI backend / Tauri window to load the latest backend routes.)`;
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

/**
 * Parse complete SSE event frames from an incremental text buffer.
 * Returns parsed events plus any trailing incomplete frame fragment.
 */
export function extractSseFrames(buffer: string): {
  events: StreamEvent[];
  remainder: string;
} {
  const normalized = buffer.replace(/\r\n/g, '\n');
  const blocks = normalized.split('\n\n');
  const remainder = blocks.pop() ?? '';
  const events: StreamEvent[] = [];

  for (const block of blocks) {
    if (!block.trim()) {
      continue;
    }
    let eventName = 'message';
    const dataLines: string[] = [];

    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) {
        eventName = line.slice('event:'.length).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice('data:'.length).trim());
      }
    }

    if (dataLines.length === 0) {
      continue;
    }

    const parsedData: unknown = JSON.parse(dataLines.join('\n'));
    events.push({ event: eventName, data: parsedData } as StreamEvent);
  }

  return { events, remainder };
}

export class StudioApiClient {
  private readonly baseUrl: string;

  constructor(baseUrl: string = DEFAULT_API_BASE_URL) {
    this.baseUrl = baseUrl.replace(/\/+$/, '');
  }

  private async performFetch(
    path: string,
    init: RequestInit,
  ): Promise<Response> {
    const method = (init.method ?? 'GET').toUpperCase();
    const startedAt = Date.now();
    try {
      return await fetch(`${this.baseUrl}${path}`, init);
    } catch (err) {
      if (err instanceof Error && err.name === 'AbortError') {
        throw err;
      }
      const elapsedSec = ((Date.now() - startedAt) / 1000).toFixed(1);
      const rawMessage = err instanceof Error ? err.message : String(err);
      throw new ApiError(
        `Request failed (${method} ${path} after ${elapsedSec}s): ${rawMessage}. ` +
          'The local FastAPI backend may have restarted, timed out, or returned an unhandled error — check System Diagnostics or the terminal log.',
        0,
      );
    }
  }

  private async streamSsePost(
    path: string,
    payload: unknown,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const response = await this.performFetch(path, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!response.ok) {
      await parseJsonResponse<never>(response);
    }

    if (!response.body) {
      const fullText = await response.text();
      const { events } = extractSseFrames(`${fullText}\n\n`);
      for (const evt of events) {
        onEvent(evt);
      }
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });
        const parsed = extractSseFrames(buffer);
        buffer = parsed.remainder;
        for (const evt of parsed.events) {
          onEvent(evt);
        }
      }
      buffer += decoder.decode();
      if (buffer.trim()) {
        const trailing = extractSseFrames(`${buffer}\n\n`);
        for (const evt of trailing.events) {
          onEvent(evt);
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  public getArtifactPdfUrl(artifactId: string): string {
    return `${this.baseUrl}/api/artifacts/${encodeURIComponent(artifactId)}/pdf`;
  }

  public async fetchHealth(
    signal?: AbortSignal,
    probe = true,
  ): Promise<HealthResponse> {
    const query = probe ? '?probe=true' : '';
    const response = await this.performFetch(`/api/health${query}`, {
      method: 'GET',
      signal,
    });
    return parseJsonResponse<HealthResponse>(response);
  }

  public async resolveStrategy(
    payload: ResolveStrategyRequest,
    signal?: AbortSignal,
  ): Promise<StrategyResolution> {
    const response = await this.performFetch('/api/strategy/resolve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<StrategyResolution>(response);
  }

  public async extractJdFromImages(
    payload: ExtractJdImageRequest,
    signal?: AbortSignal,
  ): Promise<ExtractJdImageResponse> {
    const response = await this.performFetch('/api/jd/extract-image', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<ExtractJdImageResponse>(response);
  }

  public async generateBlueprint(
    payload: GenerateRequest,
    signal?: AbortSignal,
  ): Promise<BlueprintResponse> {
    const response = await this.performFetch('/api/pipeline/blueprint', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<BlueprintResponse>(response);
  }

  public async generateLatex(
    payload: GenerateLatexRequest,
    signal?: AbortSignal,
  ): Promise<LatexGenerationResponse> {
    const response = await this.performFetch('/api/pipeline/latex', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<LatexGenerationResponse>(response);
  }

  public async streamGenerateLatex(
    payload: GenerateLatexRequest,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    try {
      await this.streamSsePost(
        '/api/pipeline/latex/stream',
        payload,
        onEvent,
        signal,
      );
    } catch (err) {
      // Graceful fallback when connected to an older FastAPI instance that only
      // exposes synchronous POST /api/pipeline/latex (prevents opaque 404 Not Found).
      if (err instanceof ApiError && err.status === 404) {
        const result = await this.generateLatex(payload, signal);
        onEvent({
          event: 'latex',
          data: {
            document_type: payload.document_type,
            language: payload.language,
            latex_code: result.latex_code,
          },
        });
        if (result.compile_result) {
          onEvent({
            event: 'compiled',
            data: {
              ...result.compile_result,
              document_type: payload.document_type,
              language: payload.language,
            },
          });
        }
        onEvent({
          event: 'done',
          data: {
            success: result.compile_result?.success ?? true,
            document_types: [payload.document_type],
            languages: [payload.language],
          },
        });
        return;
      }
      throw err;
    }
  }

  public async compileLatex(
    payload: CompileLatexRequest,
    signal?: AbortSignal,
  ): Promise<CompileResponse> {
    const response = await this.performFetch('/api/latex/compile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<CompileResponse>(response);
  }

  public async fixLatex(
    payload: FixLatexRequest,
    signal?: AbortSignal,
  ): Promise<LatexGenerationResponse> {
    const response = await this.performFetch('/api/latex/fix', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<LatexGenerationResponse>(response);
  }

  public async saveDocument(
    payload: SaveDocumentRequest,
    signal?: AbortSignal,
  ): Promise<SaveDocumentResponse> {
    const response = await this.performFetch('/api/documents/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    return parseJsonResponse<SaveDocumentResponse>(response);
  }

  public async streamPipeline(
    payload: GenerateRequest,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    return this.streamSsePost('/api/pipeline/stream', payload, onEvent, signal);
  }
}

export const studioApi = new StudioApiClient();
