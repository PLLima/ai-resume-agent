import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Code2,
  Columns2,
  Eye,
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
import { DiagnosticsDrawer } from './components/DiagnosticsDrawer';
import {
  JobConfigSidebar,
  type StudioFormState,
} from './components/JobConfigSidebar';
import {
  type EditorFocusRequest,
  LatexEditor,
} from './components/LatexEditor';
import { PdfPreview } from './components/PdfPreview';
import { StudioHeader } from './components/StudioHeader';
import { buildDefaultFixFeedback } from './utils/latexDiagnostics';

type WorkspaceTab = 'blueprint' | 'latex';
type SplitMode = 'split' | 'editor' | 'preview';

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
  const [splitMode, setSplitMode] = useState<SplitMode>('split');
  const [isBusy, setIsBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [professionalId, setProfessionalId] = useState<string | null>(null);
  const [resolvedRole, setResolvedRole] = useState<string>('role');
  const [blueprint, setBlueprint] = useState<string>('');
  const [latexCode, setLatexCode] = useState<string>('');
  const [compileResult, setCompileResult] = useState<CompileResponse | null>(null);
  const [saveResult, setSaveResult] = useState<SaveDocumentResponse | null>(null);
  const [fixFeedback, setFixFeedback] = useState<string>('');
  const [focusRequest, setFocusRequest] = useState<EditorFocusRequest | null>(null);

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

  const applyCompileOutcome = (result: CompileResponse | null) => {
    setCompileResult(result);
    if (result) {
      setLatexCode(result.sanitized_latex);
      const suggestedFix = buildDefaultFixFeedback(result);
      if (suggestedFix) {
        setFixFeedback(suggestedFix);
      }
    }
  };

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
      applyCompileOutcome(evt.data);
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
      applyCompileOutcome(res.compile_result);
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
      applyCompileOutcome(res);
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

  const handleFixWithAi = async () => {
    if (!latexCode.trim() || !fixFeedback.trim()) {
      return;
    }
    const controller = startOperation();
    setStatusMessage('Repairing LaTeX with Coder and recompiling...');
    try {
      const res = await api.fixLatex(
        {
          latex_code: latexCode,
          error_feedback: fixFeedback,
          document_type: form.documentType,
          language: form.language,
          strategy: form.strategy,
          role: form.role.trim() || resolvedRole,
          company: form.company.trim() || 'unknown-company',
          country: form.country.trim() || 'unknown-country',
          profile_photo: form.profilePhoto || null,
          page_count: compileResult?.page_count ?? null,
          compile_pdf: true,
        },
        controller.signal,
      );
      setLatexCode(res.latex_code);
      applyCompileOutcome(res.compile_result);
      if (res.compile_result?.success && !res.compile_result.page_overflow) {
        setFixFeedback('');
      }
      setStatusMessage(
        res.compile_result?.success
          ? 'LaTeX repaired and recompiled.'
          : 'Repair finished, but compilation still reported errors.',
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'AI repair failed.');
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

  const pdfPreviewUrl = compileResult?.artifact_id
    ? api.getArtifactPdfUrl(compileResult.artifact_id)
    : null;
  const isSinglePageStrategy =
    form.documentType === 'cover_letter' || form.strategy !== 'master_cv';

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
                2. LaTeX &amp; Preview
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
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
                  <div
                    role="group"
                    aria-label="Workspace layout mode"
                    className="hidden items-center gap-0.5 rounded-lg bg-surface-elevated p-0.5 sm:flex"
                  >
                    {(
                      [
                        { id: 'editor', icon: Code2, label: 'Editor only' },
                        { id: 'split', icon: Columns2, label: 'Split view' },
                        { id: 'preview', icon: Eye, label: 'Preview only' },
                      ] as const
                    ).map(({ id, icon: Icon, label }) => (
                      <button
                        key={id}
                        type="button"
                        aria-label={label}
                        onClick={() => setSplitMode(id)}
                        className={`inline-flex h-7 w-7 items-center justify-center rounded-md transition-colors ${
                          splitMode === id
                            ? 'bg-surface-panel text-text-primary shadow-xs'
                            : 'text-text-muted hover:text-text-primary'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5" />
                      </button>
                    ))}
                  </div>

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

          {activeTab === 'blueprint' ? (
            <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-text-primary">
                    Stage 1 Tagged Blueprint
                  </h2>
                  <p className="text-xs text-text-muted">
                    Inspect or adjust `[TARGET MATCH]` and `[SECONDARY ENTRY]` selections before
                    generating LaTeX.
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
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <div
                className={`grid min-h-0 flex-1 gap-3 overflow-hidden p-3 ${
                  splitMode === 'split' ? 'grid-cols-1 xl:grid-cols-2' : 'grid-cols-1'
                }`}
              >
                {splitMode !== 'preview' && (
                  <div className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-border-subtle bg-surface-panel">
                    <div className="flex items-center justify-between border-b border-border-subtle px-3 py-2">
                      <span className="text-xs font-semibold text-text-primary">
                        LaTeX Source (CodeMirror 6)
                      </span>
                      <span className="text-[11px] text-text-muted">
                        Ctrl+Enter to recompile
                      </span>
                    </div>
                    <div className="min-h-0 flex-1">
                      <LatexEditor
                        value={latexCode}
                        onChange={setLatexCode}
                        diagnostics={compileResult?.diagnostics ?? []}
                        isDark={isDark}
                        readOnly={isBusy}
                        focusRequest={focusRequest}
                        onCompileShortcut={() => void handleCompile()}
                      />
                    </div>
                  </div>
                )}

                {splitMode !== 'editor' && (
                  <PdfPreview
                    pdfUrl={pdfPreviewUrl}
                    pageCount={compileResult?.page_count ?? null}
                    pageOverflow={Boolean(compileResult?.page_overflow)}
                    isSinglePageStrategy={isSinglePageStrategy}
                    compileSuccess={compileResult ? compileResult.success : null}
                  />
                )}
              </div>

              <DiagnosticsDrawer
                compileResult={compileResult}
                fixFeedback={fixFeedback}
                onChangeFixFeedback={setFixFeedback}
                onRunFix={() => void handleFixWithAi()}
                onJumpToLine={(line) =>
                  setFocusRequest((prev) => ({ line, seq: (prev?.seq ?? 0) + 1 }))
                }
                isBusy={isBusy}
                hasLatex={Boolean(latexCode.trim())}
              />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
