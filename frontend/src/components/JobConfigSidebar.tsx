import {
  Briefcase,
  Check,
  FileStack,
  FileUp,
  Layers,
  Loader2,
  Play,
  Sparkles,
  Square,
  Upload,
  Users,
} from 'lucide-react';
import { useRef, useState } from 'react';
import type { LanguageCode } from '../api/types';
import {
  extractLocalImagePathsFromText,
  isImageFile,
} from '../utils/fileEncoding';
import {
  ALL_BASELINE_LANGUAGES,
  type BaselineStrategyType,
  type StudioFormState,
  getMissingRequiredFields,
  isContextOptional,
} from '../utils/formValidation';

interface JobConfigSidebarProps {
  form: StudioFormState;
  isBusy: boolean;
  isImportingImages: boolean;
  className?: string;
  onChange: (patch: Partial<StudioFormState>) => void;
  onImportImages: (files: File[]) => void;
  onImportLocalImagePaths: (paths: string[]) => void;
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
    const langs = form.baselineLanguages.map((l) => l.toUpperCase()).join(', ');
    const isMulti = form.baselineLanguages.length > 1;
    const base =
      form.baselineStrategy === 'master_cv'
        ? isMulti
          ? 'Master CVs'
          : 'Master CV'
        : isMulti
          ? 'Generalist Resumes'
          : 'Generalist Resume';
    return langs ? `Generate ${base} (${langs})` : `Generate ${base}`;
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
  isImportingImages,
  className = '',
  onChange,
  onImportImages,
  onImportLocalImagePaths,
  onRunFullPipeline,
  onDraftBlueprint,
  onCancel,
}: JobConfigSidebarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDraggingFiles, setIsDraggingFiles] = useState(false);

  const selectedBaseline = BASELINE_STRATEGIES.find(
    (s) => s.value === form.baselineStrategy,
  );
  const isBaseline = form.workflowMode === 'baseline';
  const contextOptional = isContextOptional(form);
  const missingFields = getMissingRequiredFields(form);
  const canGenerate = missingFields.length === 0 && !isImportingImages;
  const resumeLocked = form.includeResume && !form.includeCoverLetter;
  const coverLetterLocked = form.includeCoverLetter && !form.includeResume;

  const handleToggleBaselineLanguage = (lang: LanguageCode) => {
    const isSelected = form.baselineLanguages.includes(lang);
    if (isSelected && form.baselineLanguages.length <= 1) {
      return;
    }
    const next = isSelected
      ? form.baselineLanguages.filter((item) => item !== lang)
      : ALL_BASELINE_LANGUAGES.filter(
          (item) => item === lang || form.baselineLanguages.includes(item),
        );
    onChange({ baselineLanguages: next });
  };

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

  const processIncomingFiles = async (files: File[]) => {
    if (files.length === 0) {
      return;
    }
    const imageFiles = files.filter(isImageFile);
    const textFiles = files.filter((file) => !isImageFile(file));

    if (textFiles.length > 0) {
      const contents = await Promise.all(textFiles.map((file) => file.text()));
      const mergedText = contents.join('\n\n').trim();
      if (mergedText) {
        onChange({
          jobDescription: form.jobDescription.trim()
            ? `${form.jobDescription.trim()}\n\n${mergedText}`
            : mergedText,
        });
      }
    }
    if (imageFiles.length > 0) {
      onImportImages(imageFiles);
    }
  };

  const handleJdFileUpload = async (
    event: React.ChangeEvent<HTMLInputElement>,
  ) => {
    const selectedFiles = Array.from(event.target.files ?? []);
    event.target.value = '';
    await processIncomingFiles(selectedFiles);
  };

  const handleJdPaste = (event: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const clipboard = event.clipboardData;
    if (!clipboard) {
      return;
    }

    const directImages: File[] = [];
    for (const file of Array.from(clipboard.files ?? [])) {
      if (isImageFile(file)) {
        directImages.push(file);
      }
    }
    if (directImages.length === 0) {
      for (const item of Array.from(clipboard.items ?? [])) {
        if (item.kind === 'file' && item.type.startsWith('image/')) {
          const file = item.getAsFile();
          if (file) {
            directImages.push(file);
          }
        }
      }
    }
    if (directImages.length > 0) {
      event.preventDefault();
      onImportImages(directImages);
      return;
    }

    const uriList = clipboard.getData('text/uri-list');
    const plainText = clipboard.getData('text/plain');
    const localPaths = extractLocalImagePathsFromText(uriList || plainText);
    if (localPaths.length > 0) {
      event.preventDefault();
      onImportLocalImagePaths(localPaths);
    }
  };

  const handleDragOver = (event: React.DragEvent<HTMLElement>) => {
    if (isBaseline || isBusy || isImportingImages) {
      return;
    }
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    if (!isDraggingFiles) {
      setIsDraggingFiles(true);
    }
  };

  const handleDragLeave = (event: React.DragEvent<HTMLElement>) => {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) {
      return;
    }
    setIsDraggingFiles(false);
  };

  const handleDrop = async (event: React.DragEvent<HTMLElement>) => {
    if (isBaseline || isBusy || isImportingImages) {
      return;
    }
    event.preventDefault();
    setIsDraggingFiles(false);

    const droppedFiles = Array.from(event.dataTransfer.files ?? []);
    if (droppedFiles.length > 0) {
      await processIncomingFiles(droppedFiles);
      return;
    }

    const uriList = event.dataTransfer.getData('text/uri-list');
    const plainText = event.dataTransfer.getData('text/plain');
    const localPaths = extractLocalImagePathsFromText(uriList || plainText);
    if (localPaths.length > 0) {
      onImportLocalImagePaths(localPaths);
    }
  };

  return (
    <aside
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={(e) => void handleDrop(e)}
      className={`relative min-h-0 w-full shrink-0 flex-col bg-surface-panel lg:w-[340px] lg:border-r lg:border-border-subtle xl:w-[370px] ${
        isDraggingFiles ? 'cursor-copy' : 'cursor-default'
      } ${className}`}
    >
      {isDraggingFiles && !isBaseline && (
        <div
          data-testid="sidebar-drop-overlay"
          className="pointer-events-none absolute inset-2 z-20 flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-accent bg-surface-panel/95 p-6 text-center backdrop-blur-xs"
        >
          <Upload className="h-7 w-7 text-accent" />
          <p className="text-xs font-semibold text-text-primary">
            Drop files or screenshots here
          </p>
          <p className="text-[11px] text-text-muted">
            Job postings, company pages, recruiter notes (.png, .jpg, .webp, .txt, .md)
          </p>
        </div>
      )}

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        <div className="space-y-1.5">
          <span className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            Workflow
          </span>
          <div className="grid grid-cols-2 gap-1.5 rounded-lg bg-surface-elevated p-1">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onChange({ workflowMode: 'application' })}
              className={`inline-flex cursor-pointer select-none items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-all disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
                !isBaseline
                  ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                  : 'text-text-muted enabled:hover:text-text-primary'
              }`}
            >
              <Briefcase className="h-3.5 w-3.5" />
              Job Application
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onChange({ workflowMode: 'baseline' })}
              className={`inline-flex cursor-pointer select-none items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-all disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
                isBaseline
                  ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                  : 'text-text-muted enabled:hover:text-text-primary'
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
              <span
                id="baseline-strategy-label"
                className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted"
              >
                Baseline Document
              </span>
              <select
                id="baseline-strategy-select"
                aria-labelledby="baseline-strategy-label"
                value={form.baselineStrategy}
                disabled={isBusy}
                onChange={(e) =>
                  onChange({
                    baselineStrategy: e.target.value as BaselineStrategyType,
                  })
                }
                className="w-full cursor-pointer rounded-lg border border-border-subtle bg-surface-elevated px-3 py-2 text-xs font-medium text-text-primary focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-45"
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
              <span className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                Target Languages
              </span>
              <div
                role="group"
                aria-label="Target languages"
                className="grid grid-cols-3 gap-2"
              >
                {LANGUAGES.map((lang) => {
                  const selected = form.baselineLanguages.includes(lang.value);
                  const locked = selected && form.baselineLanguages.length <= 1;
                  return (
                    <button
                      key={lang.value}
                      type="button"
                      disabled={isBusy}
                      aria-pressed={selected}
                      title={
                        locked
                          ? 'At least one target language must remain selected'
                          : undefined
                      }
                      onClick={() => handleToggleBaselineLanguage(lang.value)}
                      className={`inline-flex select-none items-center justify-center gap-1 rounded-lg border px-2 py-2 text-xs font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
                        locked ? 'cursor-default' : 'cursor-pointer'
                      } ${
                        selected
                          ? 'border-accent bg-accent text-white shadow-sm'
                          : 'border-border-subtle bg-surface-elevated text-text-secondary enabled:hover:border-accent/50 enabled:hover:text-text-primary'
                      }`}
                    >
                      {selected && <Check className="h-3 w-3" />}
                      {lang.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </>
        ) : (
          <>
            <div className="space-y-2">
              <span className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted">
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
                  title={
                    resumeLocked
                      ? 'At least one output document must remain selected'
                      : undefined
                  }
                  onClick={() => handleToggleOutput('resume')}
                  className={`inline-flex select-none items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
                    resumeLocked ? 'cursor-default' : 'cursor-pointer'
                  } ${
                    form.includeResume
                      ? 'border-accent bg-accent text-white shadow-sm'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary enabled:hover:border-accent/50 enabled:hover:text-text-primary'
                  }`}
                >
                  {form.includeResume && <Check className="h-3.5 w-3.5" />}
                  Resume
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  aria-pressed={form.includeCoverLetter}
                  title={
                    coverLetterLocked
                      ? 'At least one output document must remain selected'
                      : undefined
                  }
                  onClick={() => handleToggleOutput('cover_letter')}
                  className={`inline-flex select-none items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none ${
                    coverLetterLocked ? 'cursor-default' : 'cursor-pointer'
                  } ${
                    form.includeCoverLetter
                      ? 'border-accent bg-accent text-white shadow-sm'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary enabled:hover:border-accent/50 enabled:hover:text-text-primary'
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
                  className={`flex w-full cursor-pointer select-none items-center justify-between rounded-lg border px-3 py-1.5 text-xs font-medium transition-all disabled:cursor-not-allowed disabled:opacity-45 ${
                    form.networkingHandout
                      ? 'border-accent/50 bg-accent/10 text-accent'
                      : 'border-border-subtle bg-surface-elevated text-text-secondary enabled:hover:text-text-primary'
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

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div className="space-y-1 sm:col-span-2">
                <span
                  id="role-input-label"
                  className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Job Title <span className="text-accent">*</span>
                </span>
                <input
                  id="role-input"
                  aria-labelledby="role-input-label"
                  type="text"
                  required
                  disabled={isBusy}
                  value={form.role}
                  onChange={(e) => onChange({ role: e.target.value })}
                  placeholder="e.g. Embedded Linux Engineer"
                  className="w-full cursor-text rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
                />
              </div>

              <div className="space-y-1">
                <span
                  id="company-input-label"
                  className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Company <span className="text-accent">*</span>
                </span>
                <input
                  id="company-input"
                  aria-labelledby="company-input-label"
                  type="text"
                  required
                  disabled={isBusy}
                  value={form.company}
                  onChange={(e) => onChange({ company: e.target.value })}
                  placeholder="e.g. Stripe or Thales"
                  className="w-full cursor-text rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
                />
              </div>

              <div className="space-y-1">
                <span
                  id="country-input-label"
                  className="block cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  Country <span className="text-accent">*</span>
                </span>
                <input
                  id="country-input"
                  aria-labelledby="country-input-label"
                  type="text"
                  required
                  disabled={isBusy}
                  value={form.country}
                  onChange={(e) => onChange({ country: e.target.value })}
                  placeholder="e.g. France"
                  className="w-full cursor-text rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <span
                  id="jd-textarea-label"
                  className="cursor-text select-text text-[11px] font-semibold uppercase tracking-wider text-text-muted"
                >
                  {contextOptional ? (
                    'Focus / Event Notes (Optional)'
                  ) : (
                    <>
                      Job Description &amp; Context{' '}
                      <span className="text-accent">*</span>
                    </>
                  )}
                </span>
                <button
                  type="button"
                  disabled={isBusy || isImportingImages}
                  onClick={() => fileInputRef.current?.click()}
                  className={`inline-flex cursor-pointer select-none items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-text-secondary transition-colors enabled:hover:bg-surface-elevated enabled:hover:text-text-primary disabled:opacity-45 ${
                    isImportingImages
                      ? 'disabled:cursor-progress'
                      : 'disabled:cursor-not-allowed'
                  }`}
                >
                  {isImportingImages ? (
                    <Loader2 className="h-3 w-3 animate-spin text-accent" />
                  ) : (
                    <FileUp className="h-3 w-3" />
                  )}
                  {isImportingImages ? 'Extracting...' : 'Import file / image'}
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".txt,.md,text/plain,text/markdown,image/png,image/jpeg,image/webp"
                  onChange={handleJdFileUpload}
                  className="hidden"
                  aria-label="Import job description file or screenshot"
                />
              </div>
              <textarea
                id="jd-textarea"
                aria-labelledby="jd-textarea-label"
                rows={8}
                disabled={isBusy || isImportingImages}
                value={form.jobDescription}
                onChange={(e) => onChange({ jobDescription: e.target.value })}
                onPaste={handleJdPaste}
                placeholder="Paste text, Ctrl+V a screenshot or image file, drag & drop files here, or use Import..."
                className={`min-h-[140px] w-full resize-y rounded-lg border border-border-subtle bg-surface-elevated p-2.5 font-sans text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none disabled:opacity-50 ${
                  isImportingImages
                    ? 'cursor-progress'
                    : 'cursor-text disabled:cursor-not-allowed'
                }`}
              />
              <div className="flex items-center justify-between text-[11px] text-text-muted">
                <span>{form.jobDescription.trim().length} chars</span>
                {form.jobDescription.length > 0 && !isBusy && (
                  <button
                    type="button"
                    onClick={() => onChange({ jobDescription: '' })}
                    className="cursor-pointer select-none hover:text-text-primary"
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
            className="flex w-full cursor-pointer select-none items-center justify-center gap-2 rounded-lg border border-red-500/40 bg-red-500/15 px-4 py-2.5 text-xs font-semibold text-red-400 transition-colors hover:bg-red-500/25"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
            Stop Active Run
          </button>
        ) : (
          <>
            {missingFields.length > 0 && (
              <p
                data-testid="missing-fields-hint"
                className="text-[11px] leading-snug text-text-muted"
              >
                Fill required fields: {missingFields.join(', ')}.
              </p>
            )}
            <button
              type="button"
              disabled={!canGenerate}
              onClick={onRunFullPipeline}
              className="flex w-full cursor-pointer select-none items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors enabled:hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {getGenerateButtonLabel(form)}
            </button>
            <button
              type="button"
              disabled={!canGenerate}
              onClick={onDraftBlueprint}
              className="flex w-full cursor-pointer select-none items-center justify-center gap-2 rounded-lg border border-border-subtle bg-surface-elevated px-4 py-2 text-xs font-medium text-text-primary transition-colors enabled:hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Layers className="h-3.5 w-3.5 text-text-secondary" />
              {(isBaseline
                ? form.baselineLanguages.length > 1
                : form.includeResume && form.includeCoverLetter)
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
