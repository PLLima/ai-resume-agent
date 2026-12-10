import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  MinusCircle,
  RefreshCw,
  Sparkles,
  WifiOff,
  X,
  XCircle,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type {
  ComponentHealth,
  HealthResponse,
  LLMProvider,
} from '../api/types';

interface StudioHeaderProps {
  health: HealthResponse | null;
  healthError: string | null;
  checkingHealth: boolean;
  provider: LLMProvider;
  onProviderChange: (provider: LLMProvider) => void;
  providerDisabled?: boolean;
  onRefreshHealth: () => void;
}

/**
 * Filter live backend component probes down to actionable failures for the
 * currently selected provider so unrelated optional tools do not raise noise.
 */
function getActiveHealthIssues(
  health: HealthResponse | null,
  provider: LLMProvider,
): ComponentHealth[] {
  if (!health) {
    return [];
  }
  const components = health.components ?? [];
  if (components.length === 0) {
    const fallbackIssues: ComponentHealth[] = [];
    if (!health.pdflatex_available) {
      fallbackIssues.push({
        id: 'pdflatex',
        name: 'pdflatex',
        status: 'error',
        detail: 'pdflatex compiler not found on PATH.',
        required: true,
      });
    }
    if (provider === 'gemini' && health.gemini_configured === false) {
      fallbackIssues.push({
        id: 'gemini',
        name: 'Gemini API',
        status: 'error',
        detail: 'GEMINI_API_KEY is not configured in .env.',
        required: true,
      });
    }
    return fallbackIssues;
  }

  return components.filter((comp) => {
    if (comp.status === 'ok') {
      return false;
    }
    if (comp.id === 'gemini') {
      return provider === 'gemini';
    }
    if (comp.id === 'ollama' || comp.id === 'tesseract') {
      return provider === 'ollama';
    }
    // Optional integrations (Cloudinary / GitHub) only flag an issue if configured
    // and actively failing, never when intentionally left unconfigured.
    if (comp.status === 'unconfigured') {
      return false;
    }
    return true;
  });
}

function ComponentStatusIcon({ status }: { status: ComponentHealth['status'] }) {
  if (status === 'ok') {
    return <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" />;
  }
  if (status === 'degraded') {
    return <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />;
  }
  if (status === 'error') {
    return <XCircle className="h-3.5 w-3.5 shrink-0 text-red-500" />;
  }
  return <MinusCircle className="h-3.5 w-3.5 shrink-0 text-text-muted" />;
}

export function StudioHeader({
  health,
  healthError,
  checkingHealth,
  provider,
  onProviderChange,
  providerDisabled = false,
  onRefreshHealth,
}: StudioHeaderProps) {
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement | null>(null);

  const geminiConfigured = health?.gemini_configured ?? false;
  const activeIssues = getActiveHealthIssues(health, provider);
  const isOffline = health === null && !checkingHealth;
  const hasProblem = isOffline || activeIssues.length > 0;
  const hasHardError =
    isOffline || activeIssues.some((item) => item.status === 'error');

  useEffect(() => {
    if (!hasProblem) {
      setDiagnosticsOpen(false);
    }
  }, [hasProblem]);

  useEffect(() => {
    if (!diagnosticsOpen) {
      return undefined;
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (
        popoverRef.current &&
        !popoverRef.current.contains(event.target as Node)
      ) {
        setDiagnosticsOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setDiagnosticsOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [diagnosticsOpen]);

  const geminiBtnDisabled =
    providerDisabled || (health !== null && !geminiConfigured);
  const geminiTitle =
    health !== null && !geminiConfigured
      ? 'Set GEMINI_API_KEY in .env to enable Cloud Gemini'
      : `Use Cloud Gemini (${health?.gemini_model ?? 'gemini-4-hydrogen'}) with reversible local PII Shield and Google Search grounding`;
  const localTitle = `Use offline Local Ollama (${health?.ollama_model ?? 'qwen3.5:4b'}, ${health?.ollama_num_ctx ?? 4096} ctx) + Tesseract OCR`;

  const issueLabel = isOffline
    ? 'Backend offline'
    : activeIssues.length === 1
      ? `1 issue: ${activeIssues[0].name}`
      : `${activeIssues.length} system issues`;

  const componentsToDisplay: ComponentHealth[] = health?.components?.length
    ? health.components
    : activeIssues;

  return (
    <header className="relative flex h-14 shrink-0 cursor-default select-none items-center justify-between gap-2 border-b border-border-subtle bg-surface-panel px-3 sm:px-4">
      <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent text-sm font-bold text-white shadow-sm">
          AI
        </div>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold tracking-tight text-text-primary">
            Resume &amp; Cover Letter Architect
          </h1>
          <p className="hidden truncate text-[11px] text-text-muted sm:block">
            {provider === 'gemini'
              ? `Hybrid Studio • ${health?.gemini_model ?? 'gemini-4-hydrogen'} + PII Shield`
              : `Local Studio • ${health?.ollama_model ?? 'qwen3.5:4b'} + Tesseract OCR`}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2" ref={popoverRef}>
        <div
          role="group"
          aria-label="LLM provider"
          className="inline-flex items-center rounded-lg border border-border-subtle bg-surface-elevated p-0.5"
        >
          <button
            type="button"
            disabled={geminiBtnDisabled}
            aria-pressed={provider === 'gemini'}
            title={geminiTitle}
            onClick={() => onProviderChange('gemini')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${
              provider === 'gemini'
                ? 'cursor-default bg-accent text-white shadow-xs'
                : 'cursor-pointer text-text-secondary hover:text-text-primary'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">Gemini</span>
          </button>
          <button
            type="button"
            disabled={providerDisabled}
            aria-pressed={provider === 'ollama'}
            title={localTitle}
            onClick={() => onProviderChange('ollama')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${
              provider === 'ollama'
                ? 'cursor-default bg-accent text-white shadow-xs'
                : 'cursor-pointer text-text-secondary hover:text-text-primary'
            }`}
          >
            <Cpu className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">Local 4B</span>
          </button>
        </div>

        {hasProblem && (
          <>
            <button
              type="button"
              data-testid="system-diagnostics-trigger"
              aria-expanded={diagnosticsOpen}
              aria-label={`Inspect system diagnostics: ${issueLabel}`}
              title={
                isOffline
                  ? healthError ?? 'Backend offline — click to inspect'
                  : 'Click to inspect failing backend components'
              }
              onClick={() => setDiagnosticsOpen((prev) => !prev)}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                hasHardError
                  ? 'border-red-500/35 bg-red-500/10 text-red-500 hover:bg-red-500/15'
                  : 'border-amber-500/35 bg-amber-500/10 text-amber-600 hover:bg-amber-500/15 dark:text-amber-400'
              }`}
            >
              {isOffline ? (
                <WifiOff className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              )}
              <span className="hidden whitespace-nowrap sm:inline">
                {issueLabel}
              </span>
            </button>

            <button
              type="button"
              onClick={onRefreshHealth}
              disabled={checkingHealth}
              aria-label="Recheck backend diagnostics"
              title="Run live probes across MongoDB, LLM provider, pdflatex, Cloudinary, and GitHub"
              className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-border-subtle bg-surface-elevated text-text-secondary transition-colors hover:text-text-primary disabled:cursor-wait disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${checkingHealth ? 'animate-spin' : ''}`}
              />
            </button>
          </>
        )}

        {diagnosticsOpen && hasProblem && (
          <div
            role="dialog"
            aria-label="System Diagnostics"
            data-testid="system-diagnostics-popover"
            className="absolute top-14 right-3 z-40 w-[min(24rem,calc(100vw-1.5rem))] cursor-default rounded-xl border border-border-subtle bg-surface-panel p-3 shadow-xl sm:right-4"
          >
            <div className="mb-2 flex items-center justify-between gap-2 border-b border-border-subtle pb-2">
              <div>
                <h2 className="text-xs font-semibold text-text-primary">
                  System Diagnostics
                </h2>
                <p className="text-[11px] text-text-muted">
                  Live probe results for active backend dependencies
                </p>
              </div>
              <button
                type="button"
                aria-label="Close diagnostics"
                onClick={() => setDiagnosticsOpen(false)}
                className="inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-md text-text-muted hover:bg-surface-elevated hover:text-text-primary"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            {isOffline ? (
              <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-2.5 text-xs text-red-500">
                <p className="font-semibold">FastAPI backend unreachable</p>
                <p className="mt-1 select-text text-[11px] opacity-90">
                  {healthError ?? 'Unable to connect to http://127.0.0.1:8000/api/health.'}
                </p>
              </div>
            ) : (
              <ul className="space-y-1.5">
                {componentsToDisplay.map((comp) => (
                  <li
                    key={comp.id}
                    className="flex items-start gap-2 rounded-lg border border-border-subtle/70 bg-surface-elevated/60 px-2.5 py-2 text-xs"
                  >
                    <ComponentStatusIcon status={comp.status} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-text-primary">
                          {comp.name}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            comp.status === 'ok'
                              ? 'bg-emerald-500/15 text-emerald-500'
                              : comp.status === 'degraded'
                                ? 'bg-amber-500/15 text-amber-600 dark:text-amber-400'
                                : comp.status === 'error'
                                  ? 'bg-red-500/15 text-red-500'
                                  : 'bg-surface-panel text-text-muted'
                          }`}
                        >
                          {comp.status}
                        </span>
                      </div>
                      <p className="mt-0.5 select-text text-[11px] leading-snug text-text-muted">
                        {comp.detail}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div className="mt-2.5 flex justify-end border-t border-border-subtle pt-2">
              <button
                type="button"
                disabled={checkingHealth}
                onClick={onRefreshHealth}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-2.5 py-1 text-xs font-medium text-text-primary hover:border-accent/50 disabled:cursor-wait disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3 w-3 ${checkingHealth ? 'animate-spin' : ''}`}
                />
                {checkingHealth ? 'Probing...' : 'Re-run Live Checks'}
              </button>
            </div>
          </div>
        )}
      </div>
    </header>
  );
}
