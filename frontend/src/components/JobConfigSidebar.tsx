import { FileUp, Layers, Play, Sparkles, Square } from 'lucide-react';
import { useRef } from 'react';
import type {
  DocumentType,
  LanguageCode,
  ProfilePhotoType,
  StrategyType,
} from '../api/types';

export interface StudioFormState {
  documentType: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role: string;
  company: string;
  country: string;
  profilePhoto: ProfilePhotoType | '';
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

const STRATEGIES: { value: StrategyType; label: string; hint: string }[] = [
  {
    value: 'targeted_resume',
    label: 'Targeted ATS Resume',
    hint: 'Strict 1-page • Continental 1-flagship or Anglo-Saxon budget',
  },
  {
    value: 'networking_resume',
    label: 'Networking Handout',
    hint: 'Strict 1-page • briefDescription only • no achievements',
  },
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

export function JobConfigSidebar({
  form,
  isBusy,
  onChange,
  onRunFullPipeline,
  onDraftBlueprint,
  onCancel,
}: JobConfigSidebarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const selectedStrategy = STRATEGIES.find((s) => s.value === form.strategy);

  const handleJdFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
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
            Document Type
          </span>
          <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-surface-elevated p-1">
            {(
              [
                { value: 'resume', label: 'Resume / CV' },
                { value: 'cover_letter', label: 'Cover Letter' },
              ] as const
            ).map((option) => (
              <button
                key={option.value}
                type="button"
                disabled={isBusy}
                onClick={() => onChange({ documentType: option.value })}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition-all ${
                  form.documentType === option.value
                    ? 'bg-accent text-white shadow-sm'
                    : 'text-text-secondary hover:text-text-primary'
                }`}
              >
                {option.label}
              </button>
            ))}
          </div>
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
                onClick={() => onChange({ language: lang.value })}
                className={`rounded-md px-2 py-1.5 text-xs font-semibold transition-all ${
                  form.language === lang.value
                    ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                    : 'text-text-muted hover:text-text-primary'
                }`}
              >
                {lang.label}
              </button>
            ))}
          </div>
        </div>

        {form.documentType === 'resume' && (
          <div className="space-y-1.5">
            <label
              htmlFor="strategy-select"
              className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
            >
              Strategy Tier
            </label>
            <select
              id="strategy-select"
              value={form.strategy}
              disabled={isBusy}
              onChange={(e) =>
                onChange({ strategy: e.target.value as StrategyType })
              }
              className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-2 text-xs font-medium text-text-primary focus:border-accent focus:outline-none"
            >
              {STRATEGIES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            {selectedStrategy && (
              <p className="text-[11px] leading-relaxed text-text-muted">
                {selectedStrategy.hint}
              </p>
            )}
          </div>
        )}

        <div className="grid grid-cols-2 gap-2.5">
          <div className="col-span-2 space-y-1">
            <label
              htmlFor="role-input"
              className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
            >
              Target Role Slug
            </label>
            <input
              id="role-input"
              type="text"
              disabled={isBusy}
              value={form.role}
              onChange={(e) => onChange({ role: e.target.value })}
              placeholder="e.g. embedded-linux-engineer"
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
              placeholder="e.g. stripe"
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
              placeholder="e.g. france"
              className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="space-y-1">
          <label
            htmlFor="photo-select"
            className="block text-[11px] font-semibold uppercase tracking-wider text-text-muted"
          >
            Profile Photo Asset
          </label>
          <select
            id="photo-select"
            value={form.profilePhoto}
            disabled={isBusy}
            onChange={(e) =>
              onChange({ profilePhoto: e.target.value as ProfilePhotoType | '' })
            }
            className="w-full rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary focus:border-accent focus:outline-none"
          >
            <option value="">Strategy Default (auto)</option>
            <option value="ProfilePhoto_light.jpg">
              ProfilePhoto_light.jpg (EXIF-stripped, web/ATS)
            </option>
            <option value="ProfilePhoto.jpg">
              ProfilePhoto.jpg (High-DPI archival/print)
            </option>
          </select>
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
            rows={9}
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
              Generate Full Document (Stream)
            </button>
            <button
              type="button"
              onClick={onDraftBlueprint}
              className="flex w-full items-center justify-center gap-2 rounded-lg border border-border-subtle bg-surface-elevated px-4 py-2 text-xs font-medium text-text-primary transition-colors hover:border-accent/50"
            >
              <Layers className="h-3.5 w-3.5 text-text-secondary" />
              Stage 1 Only: Draft Blueprint
              <Play className="ml-auto h-3 w-3 text-text-muted" />
            </button>
          </>
        )}
      </div>
    </aside>
  );
}
