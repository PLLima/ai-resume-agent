import {
  CheckCircle2,
  Cloud,
  Cpu,
  FileCode2,
  GitBranch,
  Moon,
  RefreshCw,
  Sun,
  WifiOff,
} from 'lucide-react';
import type { HealthResponse } from '../api/types';

interface StudioHeaderProps {
  health: HealthResponse | null;
  healthError: string | null;
  checkingHealth: boolean;
  isDark: boolean;
  onToggleTheme: () => void;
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
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
        ok
          ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400'
          : 'border-amber-500/25 bg-amber-500/10 text-amber-600 dark:text-amber-400'
      }`}
    >
      {icon}
      <span>{label}</span>
    </span>
  );
}

export function StudioHeader({
  health,
  healthError,
  checkingHealth,
  isDark,
  onToggleTheme,
  onRefreshHealth,
}: StudioHeaderProps) {
  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-border-subtle bg-surface-panel px-4">
      <div className="flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-sm font-bold text-white shadow-sm">
          AI
        </div>
        <div>
          <h1 className="text-sm font-semibold tracking-tight text-text-primary">
            Resume &amp; Cover Letter Architect
          </h1>
          <p className="text-[11px] text-text-muted">
            Local Dual-Stage Studio • FastAPI + Ollama
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {health ? (
          <div className="hidden items-center gap-2 md:flex">
            <StatusPill
              ok
              label={`${health.reasoner_model} (${health.ollama_num_ctx} ctx)`}
              icon={<Cpu className="h-3.5 w-3.5" />}
            />
            <StatusPill
              ok={health.pdflatex_available}
              label={health.pdflatex_available ? 'pdflatex' : 'pdflatex missing'}
              icon={<FileCode2 className="h-3.5 w-3.5" />}
            />
            <StatusPill
              ok={health.cloudinary_configured}
              label={health.cloudinary_configured ? 'Cloudinary' : 'Cloudinary off'}
              icon={<Cloud className="h-3.5 w-3.5" />}
            />
            <StatusPill
              ok={health.github_deploy_configured}
              label={
                health.github_deploy_configured ? 'pllima.com Auto-Deploy' : 'Deploy off'
              }
              icon={<GitBranch className="h-3.5 w-3.5" />}
            />
            <span className="inline-flex items-center gap-1 text-xs text-emerald-500">
              <CheckCircle2 className="h-3.5 w-3.5" />
            </span>
          </div>
        ) : (
          <span
            role="status"
            className="inline-flex items-center gap-1.5 rounded-full border border-red-500/30 bg-red-500/10 px-2.5 py-1 text-xs font-medium text-red-500"
            title={healthError ?? 'Backend offline'}
          >
            <WifiOff className="h-3.5 w-3.5" />
            <span>{checkingHealth ? 'Connecting...' : 'Backend offline'}</span>
          </span>
        )}

        <button
          type="button"
          onClick={onRefreshHealth}
          disabled={checkingHealth}
          aria-label="Refresh backend status"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border-subtle bg-surface-elevated text-text-secondary transition-colors hover:text-text-primary disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${checkingHealth ? 'animate-spin' : ''}`} />
        </button>

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border-subtle bg-surface-elevated text-text-secondary transition-colors hover:text-text-primary"
        >
          {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>
    </header>
  );
}
