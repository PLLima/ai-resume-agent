import {
  CheckCircle2,
  Cloud,
  Cpu,
  FileCode2,
  GitBranch,
  RefreshCw,
  WifiOff,
} from 'lucide-react';
import type { HealthResponse } from '../api/types';

interface StudioHeaderProps {
  health: HealthResponse | null;
  healthError: string | null;
  checkingHealth: boolean;
  onRefreshHealth: () => void;
}

function StatusPill({
  ok,
  label,
  icon,
}: {
  ok: boolean;
  label: string;
  icon: React.ReactNode;
}) {
  return (
    <span
      title={label}
      aria-label={label}
      className={`inline-flex cursor-default select-none items-center gap-1.5 rounded-full border px-2 py-1 text-xs font-medium transition-colors xl:px-2.5 ${
        ok
          ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400'
          : 'border-amber-500/25 bg-amber-500/10 text-amber-600 dark:text-amber-400'
      }`}
    >
      {icon}
      <span className="hidden whitespace-nowrap xl:inline">{label}</span>
    </span>
  );
}

export function StudioHeader({
  health,
  healthError,
  checkingHealth,
  onRefreshHealth,
}: StudioHeaderProps) {
  const compactSummary = health
    ? `${health.reasoner_model} (${health.ollama_num_ctx} ctx) • ${health.pdflatex_available ? 'pdflatex OK' : 'pdflatex missing'}`
    : '';

  return (
    <header className="flex h-14 shrink-0 cursor-default select-none items-center justify-between gap-2 border-b border-border-subtle bg-surface-panel px-3 sm:px-4">
      <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent text-sm font-bold text-white shadow-sm">
          AI
        </div>
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold tracking-tight text-text-primary">
            Resume &amp; Cover Letter Architect
          </h1>
          <p className="hidden truncate text-[11px] text-text-muted sm:block">
            Local Dual-Stage Studio • FastAPI + Ollama
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
        {health ? (
          <>
            <div className="hidden items-center gap-1.5 sm:flex xl:gap-2">
              <StatusPill
                ok
                label={`${health.reasoner_model} (${health.ollama_num_ctx} ctx)`}
                icon={<Cpu className="h-3.5 w-3.5 shrink-0" />}
              />
              <StatusPill
                ok={health.pdflatex_available}
                label={health.pdflatex_available ? 'pdflatex' : 'pdflatex missing'}
                icon={<FileCode2 className="h-3.5 w-3.5 shrink-0" />}
              />
              <StatusPill
                ok={health.cloudinary_configured}
                label={health.cloudinary_configured ? 'Cloudinary' : 'Cloudinary off'}
                icon={<Cloud className="h-3.5 w-3.5 shrink-0" />}
              />
              <StatusPill
                ok={health.github_deploy_configured}
                label={
                  health.github_deploy_configured ? 'pllima.com Auto-Deploy' : 'Deploy off'
                }
                icon={<GitBranch className="h-3.5 w-3.5 shrink-0" />}
              />
              <span
                title="Backend connected"
                className="inline-flex items-center gap-1 text-xs text-emerald-500"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
              </span>
            </div>

            <span
              title={compactSummary}
              aria-label={compactSummary}
              className="inline-flex items-center gap-1 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-1 text-xs text-emerald-500 sm:hidden"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
            </span>
          </>
        ) : (
          <span
            role="status"
            className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-red-500/30 bg-red-500/10 px-2 py-1 text-xs font-medium text-red-500 sm:px-2.5"
            title={healthError ?? 'Backend offline'}
          >
            <WifiOff className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">
              {checkingHealth ? 'Connecting...' : 'Backend offline'}
            </span>
          </span>
        )}

        <button
          type="button"
          onClick={onRefreshHealth}
          disabled={checkingHealth}
          aria-label="Refresh backend status"
          title="Refresh backend status"
          className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-border-subtle bg-surface-elevated text-text-secondary transition-colors hover:text-text-primary disabled:cursor-wait disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${checkingHealth ? 'animate-spin' : ''}`} />
        </button>
      </div>
    </header>
  );
}
