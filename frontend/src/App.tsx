import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Code2,
  FileText,
  Hammer,
  Loader2,
  Save,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { StudioApiClient, studioApi } from './api/client';
import type {
  CompileResponse,
  GenerateRequest,
  HealthResponse,
  SaveDocumentResponse,
  StreamEvent,
} from './api/types';
import {
  JobConfigSidebar,
  type StudioFormState,
} from './components/JobConfigSidebar';
import { StudioHeader } from './components/StudioHeader';

type WorkspaceTab = 'blueprint' | 'latex';

interface AppProps {
  api?: StudioApiClient;
}

const INITIAL_FORM: StudioFormState = {
  documentType: 'resume',
  language: 'en',
  strategy: 'targeted_resume',
  role: '',
  company: '',
  country: '',
  profilePhoto: '',
  jobDescription: '',
};

export function App({ api = studioApi }: AppProps) {
  const [isDark, setIsDark] = useState(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);

  const [form, setForm] = useState<StudioFormState>(INITIAL_FORM);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('blueprint');
  const [isBusy, setIsBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [professionalId, setProfessionalId] = useState<string | null>(null);
  const [resolvedRole, setResolvedRole] = useState<string>('role');
  const [blueprint, setBlueprint] = useState<string>('');
  const [latexCode, setLatexCode] = useState<string>('');
  const [compileResult, setCompileResult] = useState<CompileResponse | null>(null);
  const [saveResult, setSaveResult] = useState<SaveDocumentResponse | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', isDark);
  }, [isDark]);

  const loadHealth = useCallback(async () => {
    setCheckingHealth(true);
    try {
      const result = await api.fetchHealth();
      setHealth(result);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : 'Unable to reach FastAPI');
    } finally {
      setCheckingHealth(false);
    }
  }, [api]);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const buildGenerateRequest = (): GenerateRequest => ({
    document_type: form.documentType,
    language: form.language,
    strategy: form.strategy,
    role: form.role.trim() || null,
    company: form.company.trim() || 'unknown-company',
    country: form.country.trim() || 'unknown-country',
    profile_photo: form.profilePhoto || null,
    job_description: form.jobDescription,
  });

  const startOperation = (): AbortController => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setIsBusy(true);
    setErrorBanner(null);
    setSaveResult(null);
    return controller;
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsBusy(false);
    setStatusMessage('Operation cancelled.');
  };

  const handleStreamEvent = (evt: StreamEvent) => {
    if (evt.event === 'status') {
      setStatusMessage(evt.data.message);
    } else if (evt.event === 'blueprint') {
      setProfessionalId(evt.data.professional_id);
      setResolvedRole(evt.data.resolved_role);
      setBlueprint(evt.data.blueprint);
    } else if (evt.event === 'latex') {
      setLatexCode(evt.data.latex_code);
      setActiveTab('latex');
    } else if (evt.event === 'compiled') {
      setCompileResult(evt.data);
      setLatexCode(evt.data.sanitized_latex);
      setActiveTab('latex');
    } else if (evt.event === 'done') {
      setStatusMessage(
        evt.data.success
          ? 'Pipeline completed and compiled to PDF.'
          : 'Pipeline completed with LaTeX compilation errors.',
      );
    } else if (evt.event === 'error') {
      setErrorBanner(evt.data.message);
    }
  };

  const handleRunFullPipeline = async () => {
    const controller = startOperation();
    setStatusMessage('Starting full two-stage pipeline...');
    try {
      await api.streamPipeline(
        buildGenerateRequest(),
        handleStreamEvent,
        controller.signal,
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Pipeline failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleDraftBlueprint = async () => {
    const controller = startOperation();
    setStatusMessage('Running Stage 1 (Reasoner with thinking ON)...');
    setActiveTab('blueprint');
    try {
      const res = await api.generateBlueprint(
        buildGenerateRequest(),
        controller.signal,
      );
      setProfessionalId(res.professional_id);
      setResolvedRole(res.resolved_role);
      setBlueprint(res.blueprint);
      setStatusMessage('Stage 1 blueprint ready. Review or edit, then run Stage 2.');
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Blueprint draft failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleGenerateLatexFromBlueprint = async () => {
    if (!blueprint.trim()) {
      return;
    }
    const controller = startOperation();
    setStatusMessage('Running Stage 2 (Coder) and compiling PDF...');
    setActiveTab('latex');
    try {
      const res = await api.generateLatex(
        {
          blueprint,
          document_type: form.documentType,
          language: form.language,
          strategy: form.strategy,
          role: form.role.trim() || resolvedRole,
          company: form.company.trim() || 'unknown-company',
          country: form.country.trim() || 'unknown-country',
          profile_photo: form.profilePhoto || null,
          compile_pdf: true,
        },
        controller.signal,
      );
      setLatexCode(res.latex_code);
      setCompileResult(res.compile_result);
      setStatusMessage('LaTeX generated and compiled.');
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'LaTeX generation failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleCompile = async () => {
    if (!latexCode.trim()) {
      return;
    }
    const controller = startOperation();
    setStatusMessage('Compiling LaTeX with local pdflatex...');
    try {
      const res = await api.compileLatex(
        {
          latex_code: latexCode,
          document_type: form.documentType,
          language: form.language,
          strategy: form.strategy,
          role: form.role.trim() || resolvedRole,
          company: form.company.trim() || 'unknown-company',
          country: form.country.trim() || 'unknown-country',
        },
        controller.signal,
      );
      setCompileResult(res);
      setLatexCode(res.sanitized_latex);
      setStatusMessage(
        res.success
          ? `Compiled (${res.page_count ?? '?'} page${res.page_count === 1 ? '' : 's'}).`
          : `Compilation reported ${res.diagnostics.length} error(s).`,
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Compilation failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleSave = async () => {
    if (!compileResult?.artifact_id || !latexCode.trim()) {
      return;
    }
    const controller = startOperation();
    setStatusMessage('Publishing PDF to Cloudinary and MongoDB...');
    try {
      const res = await api.saveDocument(
        {
          professional_id: professionalId,
          document_type: form.documentType,
          language: form.language,
          strategy: form.strategy,
          role: form.role.trim() || resolvedRole,
          company: form.company.trim() || 'unknown-company',
          country: form.country.trim() || 'unknown-country',
          blueprint,
          latex_code: latexCode,
          artifact_id: compileResult.artifact_id,
          upload_to_cloudinary: true,
          trigger_portfolio_deploy: true,
        },
        controller.signal,
      );
      setSaveResult(res);
      setStatusMessage('Document saved.');
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Save failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <div className="flex h-screen flex-col bg-surface-base text-text-primary">
      <StudioHeader
        health={health}
        healthError={healthError}
        checkingHealth={checkingHealth}
        isDark={isDark}
        onToggleTheme={() => setIsDark((prev) => !prev)}
        onRefreshHealth={() => void loadHealth()}
      />

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <JobConfigSidebar
          form={form}
          isBusy={isBusy}
          onChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
          onRunFullPipeline={() => void handleRunFullPipeline()}
          onDraftBlueprint={() => void handleDraftBlueprint()}
          onCancel={handleCancel}
        />

        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-surface-panel px-4 py-2">
            <div className="flex items-center gap-1 rounded-lg bg-surface-elevated p-1">
              <button
                type="button"
                onClick={() => setActiveTab('blueprint')}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === 'blueprint'
                    ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                    : 'text-text-muted hover:text-text-primary'
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                1. Reasoner Blueprint
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('latex')}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === 'latex'
                    ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                    : 'text-text-muted hover:text-text-primary'
                }`}
              >
                <Code2 className="h-3.5 w-3.5" />
                2. LaTeX &amp; Compile
              </button>
            </div>

            <div className="flex items-center gap-2">
              {statusMessage && (
                <span
                  role="status"
                  className="inline-flex items-center gap-1.5 text-xs text-text-secondary"
                >
                  {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />}
                  {statusMessage}
                </span>
              )}

              {activeTab === 'latex' && (
                <>
                  <button
                    type="button"
                    disabled={isBusy || !latexCode.trim()}
                    onClick={() => void handleCompile()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs font-medium text-text-primary transition-colors hover:border-accent/50 disabled:opacity-40"
                  >
                    <Hammer className="h-3.5 w-3.5" />
                    Recompile
                  </button>
                  <button
                    type="button"
                    disabled={isBusy || !compileResult?.artifact_id}
                    onClick={() => void handleSave()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-40"
                  >
                    <Save className="h-3.5 w-3.5" />
                    Save &amp; Publish
                  </button>
                </>
              )}
            </div>
          </div>

          {errorBanner && (
            <div
              role="alert"
              className="flex items-center gap-2 border-b border-red-500/30 bg-red-500/10 px-4 py-2 text-xs text-red-400"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{errorBanner}</span>
            </div>
          )}

          {saveResult && (
            <div
              role="status"
              className="flex flex-wrap items-center gap-3 border-b border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-400"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>Saved to MongoDB ({saveResult.record_id})</span>
              {saveResult.uploaded_to_cloudinary && (
                <a
                  href={saveResult.pdf_url}
                  target="_blank"
                  rel="noreferrer"
                  className="underline hover:text-emerald-300"
                >
                  Open Cloudinary PDF
                </a>
              )}
              {saveResult.portfolio_deploy_triggered && (
                <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] font-semibold">
                  pllima.com deploy triggered
                </span>
              )}
            </div>
          )}

          <div className="min-h-0 flex-1 overflow-auto p-4">
            {activeTab === 'blueprint' ? (
              <div className="flex h-full flex-col gap-3">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-semibold text-text-primary">
                      Stage 1 Tagged Blueprint
                    </h2>
                    <p className="text-xs text-text-muted">
                      Inspect or adjust `[TARGET MATCH]` and `[SECONDARY ENTRY]` selections before generating LaTeX.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={isBusy || !blueprint.trim()}
                    onClick={() => void handleGenerateLatexFromBlueprint()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-40"
                  >
                    Generate LaTeX from Blueprint
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>

                <textarea
                  aria-label="Reasoner blueprint editor"
                  value={blueprint}
                  onChange={(e) => setBlueprint(e.target.value)}
                  placeholder="Run Stage 1 or the full streaming pipeline to generate the Reasoner's tagged blueprint..."
                  className="min-h-[360px] flex-1 resize-none rounded-xl border border-border-subtle bg-surface-panel p-4 font-mono text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
                />
              </div>
            ) : (
              <div className="flex h-full flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-text-primary">
                    LaTeX Source
                  </h2>
                  {compileResult && (
                    <div className="flex items-center gap-2 text-xs">
                      <span
                        className={`rounded-full px-2.5 py-0.5 font-medium ${
                          compileResult.success
                            ? 'bg-emerald-500/15 text-emerald-400'
                            : 'bg-red-500/15 text-red-400'
                        }`}
                      >
                        {compileResult.success ? 'Compiled' : 'Compile Failed'}
                      </span>
                      {compileResult.page_count !== null && (
                        <span
                          className={`rounded-full px-2.5 py-0.5 font-medium ${
                            compileResult.page_overflow
                              ? 'bg-red-500/15 text-red-400'
                              : 'bg-surface-elevated text-text-secondary'
                          }`}
                        >
                          {compileResult.page_count} page
                          {compileResult.page_count === 1 ? '' : 's'}
                          {compileResult.page_overflow ? ' (Overflow!)' : ''}
                        </span>
                      )}
                    </div>
                  )}
                </div>

                <textarea
                  aria-label="LaTeX source editor"
                  value={latexCode}
                  onChange={(e) => setLatexCode(e.target.value)}
                  placeholder="Generated LaTeX code will appear here..."
                  className="min-h-[360px] flex-1 resize-none rounded-xl border border-border-subtle bg-surface-panel p-4 font-mono text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
                />
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;
