import {
  Briefcase,
  Check,
  FileStack,
  FileUp,
  Layers,
  Play,
  Sparkles,
  Square,
  Users,
} from 'lucide-react';
import { useRef } from 'react';
import type { LanguageCode } from '../api/types';

export type WorkflowMode = 'application' | 'baseline';
export type BaselineStrategyType = 'generalist_online_resume' | 'master_cv';

export interface StudioFormState {
  workflowMode: WorkflowMode;
  includeResume: boolean;
  includeCoverLetter: boolean;
  networkingHandout: boolean;
  baselineStrategy: BaselineStrategyType;
  baselineLanguage: LanguageCode;
  role: string;
  company: string;
  country: string;
  jobDescription: string;
}

interface JobConfigSidebarProps {
  form: StudioFormState;
  isBusy: boolean;
  onChange: (patch: Partial<StudioFormState>) => void;
  onRunFullPipeline: () => void;
  onDraftBlueprint: () => void;
  onCancel: () => void;
}

const BASELINE_STRATEGIES: {
  value: BaselineStrategyType;
  label: string;
  hint: string;
}[] = [
  {
    value: 'generalist_online_resume',
    label: 'Generalist Online Resume',
    hint: 'Strict 1-page • privacy-hardened • singleton • auto-deploys pllima.com',
  },
  {
    value: 'master_cv',
    label: 'Master Reference CV',
    hint: 'Multi-page archival record • all entries & skills • singleton',
  },
];

const LANGUAGES: { value: LanguageCode; label: string }[] = [
  { value: 'en', label: 'EN' },
  { value: 'fr', label: 'FR' },
  { value: 'pt-br', label: 'PT-BR' },
];

function getGenerateButtonLabel(form: StudioFormState): string {
  if (form.workflowMode === 'baseline') {
    return form.baselineStrategy === 'master_cv'
      ? 'Generate Master CV'
      : 'Generate Generalist Resume';
  }
  const resumeLabel = form.networkingHandout ? 'Networking Handout' : 'Resume';
  if (form.includeResume && form.includeCoverLetter) {
    return `Generate ${resumeLabel} + Cover Letter`;
  }
  if (form.includeCoverLetter) {
    return 'Generate Cover Letter';
  }
  return `Generate ${resumeLabel}`;
}

export function JobConfigSidebar({
  form,
  isBusy,
  onChange,
  onRunFullPipeline,
  onDraftBlueprint,
  onCancel,
}: JobConfigSidebarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const selectedBaseline = BASELINE_STRATEGIES.find(
    (s) => s.value === form.baselineStrategy,
  );
  const isBaseline = form.workflowMode === 'baseline';

  const handleToggleOutput = (target: 'resume' | 'cover_letter') => {
    if (target === 'resume') {
      if (form.includeResume && !form.includeCoverLetter) {
        return;
      }
      const nextResume = !form.includeResume;
      onChange({
        includeResume: nextResume,
        networkingHandout: nextResume ? form.networkingHandout : false,
      });
      return;
    }
    if (form.includeCoverLetter && !form.includeResume) {
      return;
    }
    onChange({ includeCoverLetter: !form.includeCoverLetter });
  };

  const handleJdFileUpload = async (
    event: React.ChangeEvent<HTMLInputElement>,
  ) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    const text = await file.text();
    onChange({ jobDescription: text });
    event.target.value = '';
  };

  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-border-subtle bg-surface-panel lg:w-[370px] lg:border-r lg:border-b-0">
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        <div className="space-y-1.5">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            Workflow
          </span>
          <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-surface-elevated p-1">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onChange({ workflowMode: 'application' })}
              className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-all ${
                !isBaseline
                  ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                  : 'text-text-muted hover:text-text-primary'
              }`}
            >
              <Briefcase className="h-3.5 w-3.5" />
              Job Application
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onChange({ workflowMode: 'baseline' })}
              className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-all ${
                isBaseline
                  ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                  : 'text-text-muted hover:text-text-primary'
              }`}
            >
              <FileStack className="h-3.5 w-3.5" />
              Baseline CVs
            </button>
          </div>
        </div>

        {isBaseline ? (
          <>
            <div className="space-y-1.5">
              <label
                htmlFor="baseline-strategy-select"
                className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
              >
                Baseline Document
              </label>
              <select
                id="baseline-strategy-select"
                value={form.baselineStrategy}
                disabled={isBusy}
                onChange={(e) =>
                  onChange({
                    baselineStrategy: e.target.value as BaselineStrategyType,
                  })
                }
                className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-2 text-xs font-medium text-text-primary focus:border-accent focus:outline-none"
              >
                {BASELINE_STRATEGIES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
              {selectedBaseline && (
                <p className="text-[11px] leading-relaxed text-text-muted">
                  {selectedBaseline.hint}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                Target Language
              </span>
              <div className="grid grid-cols-3 gap-1.5 rounded-lg bg-surface-elevated p-1">
                {LANGUAGES.map((lang) => (
                  <button
                    key={lang.value}
                    type="button"
                    disabled={isBusy}
                    onClick={() => onChange({ baselineLanguage: lang.value })}
                    className={`rounded-md px-2 py-1.5 text-xs font-semibold transition-all ${
                      form.baselineLanguage === lang.value
                        ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                        : 'text-text-muted hover:text-text-primary'
                    }`}
                  >
                    {lang.label}
                  </button>
                ))}
              </div>
            </div>
          </>
        ) : (
          <>
            <div className="space-y-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                Output Documents
              </span>
              <div
                role="group"
                aria-label="Output documents"
                className="grid grid-cols-2 gap-2"
              >
                <button
                  type="button"
                  disabled={isBusy}
                  aria-pressed={form.includeResume}
                  onClick={() => handleToggleOutput('resume')}
                  className={`inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-all ${
                    form.includeResume
                      ? 'border-accent bg-accent text-white shadow-sm'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary hover:border-accent/50 hover:text-text-primary'
                  }`}
                >
                  {form.includeResume && <Check className="h-3.5 w-3.5" />}
                  Resume
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  aria-pressed={form.includeCoverLetter}
                  onClick={() => handleToggleOutput('cover_letter')}
                  className={`inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-all ${
                    form.includeCoverLetter
                      ? 'border-accent bg-accent text-white shadow-sm'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary hover:border-accent/50 hover:text-text-primary'
                  }`}
                >
                  {form.includeCoverLetter && <Check className="h-3.5 w-3.5" />}
                  Cover Letter
                </button>
              </div>

              {form.includeResume && (
                <button
                  type="button"
                  disabled={isBusy}
                  aria-pressed={form.networkingHandout}
                  onClick={() =>
                    onChange({ networkingHandout: !form.networkingHandout })
                  }
                  className={`flex w-full items-center justify-between rounded-lg border px-3 py-1.5 text-xs font-medium transition-all ${
                    form.networkingHandout
                      ? 'border-accent/50 bg-accent/10 text-accent'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary hover:text-text-primary'
                  }`}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <Users className="h-3.5 w-3.5" />
                    Networking Handout (In-Person)
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                      form.networkingHandout
                        ? 'bg-accent text-white'
                        : 'bg-surface-panel text-text-muted'
                    }`}
                  >
                    {form.networkingHandout ? 'On' : 'Off'}
                  </span>
                </button>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div className="col-span-2 space-y-1">
                <label
                  htmlFor="role-input"
                  className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Job Title
                </label>
                <input
                  id="role-input"
                  type="text"
                  disabled={isBusy}
                  value={form.role}
                  onChange={(e) => onChange({ role: e.target.value })}
                  placeholder="e.g. Embedded Linux Engineer"
                  className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
                />
              </div>

              <div className="space-y-1">
                <label
                  htmlFor="company-input"
                  className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Company
                </label>
                <input
                  id="company-input"
                  type="text"
                  disabled={isBusy}
                  value={form.company}
                  onChange={(e) => onChange({ company: e.target.value })}
                  placeholder="e.g. Stripe or Thales"
                  className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
                />
              </div>

              <div className="space-y-1">
                <label
                  htmlFor="country-input"
                  className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Country
                </label>
                <input
                  id="country-input"
                  type="text"
                  disabled={isBusy}
                  value={form.country}
                  onChange={(e) => onChange({ country: e.target.value })}
                  placeholder="e.g. France"
                  className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="jd-textarea"
                  className="text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Job Description
                </label>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-text-secondary transition-colors hover:bg-surface-elevated hover:text-text-primary disabled:opacity-50"
                >
                  <FileUp className="h-3 w-3" />
                  Import .txt / .md
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".txt,.md,text/plain,text/markdown"
                  onChange={handleJdFileUpload}
                  className="hidden"
                  aria-label="Import job description file"
                />
              </div>
              <textarea
                id="jd-textarea"
                rows={11}
                disabled={isBusy}
                value={form.jobDescription}
                onChange={(e) => onChange({ jobDescription: e.target.value })}
                placeholder="Paste the full job posting here (responsibilities, stack, qualifications, language, duration)..."
                className="w-full resize-y rounded-lg border border-border-subtle bg-surface-elevated p-2.5 font-sans text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
              />
              <div className="flex items-center justify-between text-[11px] text-text-muted">
                <span>{form.jobDescription.trim().length} chars</span>
                {form.jobDescription.length > 0 && !isBusy && (
                  <button
                    type="button"
                    onClick={() => onChange({ jobDescription: '' })}
                    className="hover:text-text-primary"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
          </>
        )}
      </div>

      <div className="space-y-2 border-t border-border-subtle bg-surface-panel p-4">
        {isBusy ? (
          <button
            type="button"
            onClick={onCancel}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-red-500/40 bg-red-500/15 px-4 py-2.5 text-xs font-semibold text-red-400 transition-colors hover:bg-red-500/25"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
            Stop Active Run
          </button>
        ) : (
          <>
            <button
              type="button"
              onClick={onRunFullPipeline}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-accent-hover"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {getGenerateButtonLabel(form)}
            </button>
            <button
              type="button"
              onClick={onDraftBlueprint}
              className="flex w-full items-center justify-center gap-2 rounded-lg border border-border-subtle bg-surface-elevated px-4 py-2 text-xs font-medium text-text-primary transition-colors hover:border-accent/50"
            >
              <Layers className="h-3.5 w-3.5 text-text-secondary" />
              {!isBaseline && form.includeResume && form.includeCoverLetter
                ? 'Stage 1 Only: Draft Blueprints'
                : 'Stage 1 Only: Draft Blueprint'}
              <Play className="ml-auto h-3 w-3 text-text-muted" />
            </button>
          </>
        )}
      </div>
    </aside>
  );
}
