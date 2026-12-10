import {
  AlertTriangle,
  CheckCircle2,
  Cloud,
  Cpu,
  MinusCircle,
  RefreshCw,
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

function StudioBrandIcon() {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      data-testid="studio-brand-icon"
      className="h-8 w-8 shrink-0 drop-shadow-xs"
    >
      <rect width="32" height="32" rx="7" fill="#a52834" />
      <rect x="7.5" y="5" width="17" height="22" rx="2.5" fill="#ffffff" />
      <rect x="10" y="8.4" width="7.8" height="2.2" rx="1" fill="#a52834" />
      <circle cx="20.6" cy="9.5" r="2.1" fill="#a52834" />
      <rect x="10" y="13.2" width="12" height="1.5" rx="0.75" fill="#2b3445" />
      <rect x="10" y="16" width="12" height="1.5" rx="0.75" fill="#2b3445" />
      <rect x="10" y="18.8" width="12" height="1.5" rx="0.75" fill="#2b3445" />
      <rect x="10" y="21.6" width="7.8" height="1.5" rx="0.75" fill="#2b3445" />
    </svg>
  );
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

  const cloudBtnDisabled =
    providerDisabled || (health !== null && !geminiConfigured);
  const cloudTitle =
    health !== null && !geminiConfigured
      ? 'Configure Cloud API credentials in .env to enable Cloud mode'
      : `Cloud AI mode (${health?.gemini_model ?? 'default cloud model'}) with local PII Shield and web grounding`;
  const localTitle = `Offline Local mode (${health?.ollama_model ?? 'local model'}, ${health?.ollama_num_ctx ?? 4096} ctx)`;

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
        <StudioBrandIcon />
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold tracking-tight text-text-primary">
            Resume &amp; Cover Letter Architect
          </h1>
          <p className="hidden truncate text-[11px] text-text-muted sm:block">
            {provider === 'gemini'
              ? 'Career Document Studio • Cloud Mode'
              : 'Career Document Studio • Local Mode'}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2" ref={popoverRef}>
        <div
          role="group"
          aria-label="Execution mode"
          className="inline-flex items-center rounded-lg border border-border-subtle bg-surface-elevated p-0.5"
        >
          <button
            type="button"
            disabled={cloudBtnDisabled}
            aria-pressed={provider === 'gemini'}
            title={cloudTitle}
            onClick={() => onProviderChange('gemini')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
              provider === 'gemini'
                ? 'cursor-default bg-accent text-white shadow-xs'
                : 'cursor-pointer text-text-secondary enabled:hover:text-text-primary'
            }`}
          >
            <Cloud className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">Cloud</span>
          </button>
          <button
            type="button"
            disabled={providerDisabled}
            aria-pressed={provider === 'ollama'}
            title={localTitle}
            onClick={() => onProviderChange('ollama')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
              provider === 'ollama'
                ? 'cursor-default bg-accent text-white shadow-xs'
                : 'cursor-pointer text-text-secondary enabled:hover:text-text-primary'
            }`}
          >
            <Cpu className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">Local</span>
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
              className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-border-subtle bg-surface-elevated text-text-secondary transition-colors enabled:hover:text-text-primary disabled:cursor-wait disabled:opacity-45"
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
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-2.5 py-1 text-xs font-medium text-text-primary enabled:hover:border-accent/50 disabled:cursor-wait disabled:opacity-45"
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
