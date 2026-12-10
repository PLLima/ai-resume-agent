import {
  Building2,
  Compass,
  Cpu,
  Database,
  ExternalLink,
  Globe,
  Languages,
} from 'lucide-react';
import type { CompanyType, StrategyResolution, StrategyType } from '../api/types';

interface StrategyBannerProps {
  resolution: StrategyResolution;
}

const STRATEGY_LABELS: Record<StrategyType, string> = {
  targeted_resume: 'Targeted ATS',
  networking_resume: 'Networking Handout',
  generalist_online_resume: 'Generalist Online',
  master_cv: 'Master CV',
};

const COMPANY_TYPE_LABELS: Record<CompanyType, string> = {
  startup: 'Startup',
  scaleup: 'Scale-up',
  midsize: 'Mid-sized',
  multinational: 'Multinational',
  quant_ib: 'Quant / IB',
  consulting: 'Consulting',
  research_lab: 'Research Lab',
  public_institution: 'Public Institution',
  local_corporate: 'Local Corporate',
  unknown: '',
};

function formatSourceHost(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return 'Source';
  }
}

export function StrategyBanner({ resolution }: StrategyBannerProps) {
  const isAnglo = resolution.cultural_standard === 'anglo_saxon';
  const companyTypeLabel = COMPANY_TYPE_LABELS[resolution.company_type];
  const employerBadge = [companyTypeLabel, resolution.origin_country]
    .filter(Boolean)
    .join(' • ');

  return (
    <div
      data-testid="strategy-resolution-banner"
      className="flex cursor-default flex-col gap-1 border-b border-border-subtle bg-surface-elevated/60 px-4 py-2 text-xs"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex select-none items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-0.5 text-[11px] font-semibold text-accent">
          <Compass className="h-3 w-3" />
          {STRATEGY_LABELS[resolution.strategy]}
        </span>
        <span className="inline-flex items-center gap-1 rounded-full border border-border-subtle bg-surface-panel px-2.5 py-0.5 text-[11px] font-semibold text-text-primary">
          <Languages className="h-3 w-3 text-text-muted" />
          {resolution.resolved_language.toUpperCase()}
        </span>
        <span
          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
            isAnglo
              ? 'border-sky-500/30 bg-sky-500/10 text-sky-500 dark:text-sky-400'
              : 'border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400'
          }`}
        >
          <Globe className="h-3 w-3" />
          {isAnglo ? 'Anglo-Saxon (No Photo)' : 'Continental (Photo + Interests)'}
        </span>
        {employerBadge && (
          <span className="inline-flex items-center gap-1 rounded-full border border-border-subtle bg-surface-panel px-2.5 py-0.5 text-[11px] font-medium text-text-secondary">
            <Building2 className="h-3 w-3 text-text-muted" />
            {employerBadge}
          </span>
        )}
        <span className="text-[11px] text-text-secondary">
          {resolution.rationale}
        </span>
      </div>

      {resolution.company_summary && (
        <div className="flex flex-wrap items-baseline gap-2 text-[11px] leading-relaxed text-text-muted">
          <span className="line-clamp-2">{resolution.company_summary}</span>
          {resolution.sources.map((src) => (
            <a
              key={src}
              href={src}
              target="_blank"
              rel="noreferrer"
              className="inline-flex shrink-0 cursor-pointer items-center gap-0.5 font-medium text-accent hover:underline"
            >
              {formatSourceHost(src)}
              <ExternalLink className="h-2.5 w-2.5" />
            </a>
          ))}
        </div>
      )}

      {resolution.engineering_focus && (
        <div className="flex items-start gap-1.5 text-[11px] leading-relaxed text-text-muted">
          <Cpu className="mt-0.5 h-3 w-3 shrink-0 text-accent" />
          <span className="line-clamp-2">{resolution.engineering_focus}</span>
        </div>
      )}

      {resolution.corpus_precedent && (
        <div className="flex items-center gap-1.5 text-[11px] text-text-muted">
          <Database className="h-3 w-3 shrink-0 text-accent" />
          <span>{resolution.corpus_precedent}</span>
        </div>
      )}
    </div>
  );
}
