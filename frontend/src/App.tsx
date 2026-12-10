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
  DocumentMode,
  DocumentType,
  GenerateRequest,
  HealthResponse,
  LanguageCode,
  RequestedStrategyType,
  SaveDocumentResponse,
  StrategyResolution,
  StrategyType,
  StreamEvent,
} from './api/types';
import { DiagnosticsDrawer } from './components/DiagnosticsDrawer';
import { JobConfigSidebar } from './components/JobConfigSidebar';
import {
  type EditorFocusRequest,
  LatexEditor,
} from './components/LatexEditor';
import { PdfPreview } from './components/PdfPreview';
import { StrategyBanner } from './components/StrategyBanner';
import { StudioHeader } from './components/StudioHeader';
import { useSystemTheme } from './hooks/useSystemTheme';
import { fileToDataUrl } from './utils/fileEncoding';
import {
  type StudioFormState,
  getMissingRequiredFields,
} from './utils/formValidation';
import { buildDefaultFixFeedback } from './utils/latexDiagnostics';

type WorkspaceTab = 'blueprint' | 'latex';
type SplitMode = 'split' | 'editor' | 'preview';

interface DocumentSlotState {
  blueprint: string;
  latexCode: string;
  compileResult: CompileResponse | null;
  saveResult: SaveDocumentResponse | null;
  fixFeedback: string;
  focusRequest: EditorFocusRequest | null;
}

interface AppProps {
  api?: StudioApiClient;
}

const INITIAL_FORM: StudioFormState = {
  workflowMode: 'application',
  includeResume: true,
  includeCoverLetter: false,
  networkingHandout: false,
  baselineStrategy: 'generalist_online_resume',
  baselineLanguage: 'en',
  role: '',
  company: '',
  country: '',
  jobDescription: '',
};

function createEmptyDocSlot(): DocumentSlotState {
  return {
    blueprint: '',
    latexCode: '',
    compileResult: null,
    saveResult: null,
    fixFeedback: '',
    focusRequest: null,
  };
}

function getDocumentLabel(docType: DocumentType): string {
  return docType === 'resume' ? 'Resume' : 'Cover Letter';
}

function deriveDocumentMode(form: StudioFormState): DocumentMode {
  if (form.workflowMode === 'baseline') {
    return 'resume';
  }
  if (form.includeResume && form.includeCoverLetter) {
    return 'both';
  }
  return form.includeCoverLetter ? 'cover_letter' : 'resume';
}

export function App({ api = studioApi }: AppProps) {
  const isDark = useSystemTheme();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [checkingHealth, setCheckingHealth] = useState(false);

  const [form, setForm] = useState<StudioFormState>(INITIAL_FORM);
  const [activeDocument, setActiveDocument] = useState<DocumentType>('resume');
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('blueprint');
  const [splitMode, setSplitMode] = useState<SplitMode>('split');
  const [isBusy, setIsBusy] = useState(false);
  const [isImportingImages, setIsImportingImages] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [professionalId, setProfessionalId] = useState<string | null>(null);
  const [resolvedRole, setResolvedRole] = useState<string>('role');
  const [strategyResolution, setStrategyResolution] =
    useState<StrategyResolution | null>(null);
  const [docs, setDocs] = useState<Record<DocumentType, DocumentSlotState>>({
    resume: createEmptyDocSlot(),
    cover_letter: createEmptyDocSlot(),
  });

  const abortRef = useRef<AbortController | null>(null);
  const activeDocRef = useRef<DocumentType>(activeDocument);

  useEffect(() => {
    activeDocRef.current = activeDocument;
  }, [activeDocument]);

  const loadHealth = useCallback(async () => {
    setCheckingHealth(true);
    try {
      const result = await api.fetchHealth();
      setHealth(result);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(
        err instanceof Error ? err.message : 'Unable to reach FastAPI',
      );
    } finally {
      setCheckingHealth(false);
    }
  }, [api]);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const updateDoc = useCallback(
    (
      docType: DocumentType,
      updater: (prev: DocumentSlotState) => DocumentSlotState,
    ) => {
      setDocs((prev) => ({
        ...prev,
        [docType]: updater(prev[docType]),
      }));
    },
    [],
  );

  const handleFormChange = (patch: Partial<StudioFormState>) => {
    const next: StudioFormState = { ...form, ...patch };
    setForm(next);

    if (next.workflowMode === 'baseline') {
      setActiveDocument('resume');
    } else if (next.includeResume && !next.includeCoverLetter) {
      setActiveDocument('resume');
    } else if (!next.includeResume && next.includeCoverLetter) {
      setActiveDocument('cover_letter');
    }
  };

  const effectiveStrategy: StrategyType =
    form.workflowMode === 'baseline'
      ? form.baselineStrategy
      : strategyResolution?.strategy ??
        (form.includeResume && form.networkingHandout
          ? 'networking_resume'
          : 'targeted_resume');

  const effectiveLanguage: LanguageCode =
    form.workflowMode === 'baseline'
      ? form.baselineLanguage
      : strategyResolution?.resolved_language ?? 'en';

  const effectiveCompany =
    form.workflowMode === 'baseline'
      ? 'none'
      : form.company.trim() || 'unknown-company';

  const effectiveCountry =
    form.workflowMode === 'baseline'
      ? 'france'
      : form.country.trim() || 'unknown-country';

  const effectiveRole =
    form.workflowMode === 'baseline' ? resolvedRole : form.role.trim() || resolvedRole;

  const applyCompileOutcome = useCallback(
    (docType: DocumentType, result: CompileResponse | null) => {
      updateDoc(docType, (prev) => {
        if (!result) {
          return { ...prev, compileResult: null };
        }
        const suggestedFix = buildDefaultFixFeedback(result);
        return {
          ...prev,
          compileResult: result,
          latexCode: result.sanitized_latex,
          fixFeedback: suggestedFix || prev.fixFeedback,
        };
      });
    },
    [updateDoc],
  );

  const buildGenerateRequest = (
    overrideMode?: DocumentMode,
    overrideStrategy?: RequestedStrategyType,
  ): GenerateRequest => {
    if (form.workflowMode === 'baseline') {
      return {
        document_type: 'resume',
        document_mode: 'resume',
        language: form.baselineLanguage,
        strategy: overrideStrategy ?? form.baselineStrategy,
        role: null,
        company: 'none',
        country: 'france',
        job_description: '',
      };
    }

    const mode: DocumentMode = overrideMode ?? deriveDocumentMode(form);
    const primaryType: DocumentType =
      mode === 'cover_letter' ? 'cover_letter' : 'resume';
    const requestedStrategy: RequestedStrategyType =
      overrideStrategy ??
      (form.includeResume && form.networkingHandout
        ? 'networking_resume'
        : 'auto');

    return {
      document_type: primaryType,
      document_mode: mode,
      language: 'auto',
      strategy: requestedStrategy,
      role: form.role.trim() || null,
      company: form.company.trim() || 'unknown-company',
      country: form.country.trim() || 'unknown-country',
      job_description: form.jobDescription,
    };
  };

  const startOperation = (): AbortController => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setIsBusy(true);
    setErrorBanner(null);
    return controller;
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsBusy(false);
    setIsImportingImages(false);
    setStatusMessage('Operation cancelled.');
  };

  const applyExtractedImageContext = (extracted: {
    job_description: string;
    role: string;
    company: string;
    country: string;
    content_type?: string;
  }) => {
    const contentTagMap: Record<string, string> = {
      company_info: '[Company Info]',
      recruiter_message: '[Recruiter Message]',
      event_notes: '[Event / Fair Notes]',
    };
    const tag = extracted.content_type
      ? contentTagMap[extracted.content_type]
      : undefined;
    const block = tag
      ? `${tag}\n${extracted.job_description}`
      : extracted.job_description;

    setForm((prev) => ({
      ...prev,
      jobDescription: prev.jobDescription.trim()
        ? `${prev.jobDescription.trim()}\n\n${block}`
        : block,
      role: prev.role.trim() ? prev.role : extracted.role,
      company: prev.company.trim() ? prev.company : extracted.company,
      country: prev.country.trim() ? prev.country : extracted.country,
    }));
  };

  const handleImportImages = async (files: File[]) => {
    if (files.length === 0) {
      return;
    }
    const capped = files.slice(0, 5);
    setIsImportingImages(true);
    setErrorBanner(null);
    setStatusMessage(
      `Extracting context from ${capped.length} image${capped.length === 1 ? '' : 's'}...`,
    );
    try {
      const encoded = await Promise.all(capped.map(fileToDataUrl));
      const extracted = await api.extractJdFromImages({ images: encoded });
      applyExtractedImageContext(extracted);
      setStatusMessage('Extracted context from image.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Unable to extract text from image.',
      );
    } finally {
      setIsImportingImages(false);
    }
  };

  const handleImportLocalImagePaths = async (paths: string[]) => {
    if (paths.length === 0) {
      return;
    }
    const capped = paths.slice(0, 5);
    setIsImportingImages(true);
    setErrorBanner(null);
    setStatusMessage(
      `Extracting context from ${capped.length} pasted image${capped.length === 1 ? '' : 's'}...`,
    );
    try {
      const extracted = await api.extractJdFromImages({ local_paths: capped });
      applyExtractedImageContext(extracted);
      setStatusMessage('Extracted context from pasted image file.');
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Unable to extract text from pasted image file.',
      );
    } finally {
      setIsImportingImages(false);
    }
  };

  const handleStreamEvent = (evt: StreamEvent) => {
    if (evt.event === 'status') {
      if (evt.data.document_type) {
        setActiveDocument(evt.data.document_type);
      }
      setStatusMessage(evt.data.message);
    } else if (evt.event === 'strategy') {
      setStrategyResolution(evt.data);
    } else if (evt.event === 'blueprint') {
      const targetDoc = evt.data.document_type;
      setProfessionalId(evt.data.professional_id);
      setResolvedRole(evt.data.resolved_role);
      if (evt.data.strategy_resolution) {
        setStrategyResolution(evt.data.strategy_resolution);
      }
      setActiveDocument(targetDoc);
      updateDoc(targetDoc, (prev) => ({
        ...prev,
        blueprint: evt.data.blueprint,
        saveResult: null,
      }));
    } else if (evt.event === 'latex') {
      const targetDoc = evt.data.document_type ?? activeDocRef.current;
      setActiveDocument(targetDoc);
      updateDoc(targetDoc, (prev) => ({
        ...prev,
        latexCode: evt.data.latex_code,
      }));
      setActiveTab('latex');
    } else if (evt.event === 'compiled') {
      const targetDoc = evt.data.document_type ?? activeDocRef.current;
      setActiveDocument(targetDoc);
      applyCompileOutcome(targetDoc, evt.data);
      setActiveTab('latex');
    } else if (evt.event === 'done') {
      const generatedBoth = (evt.data.document_types?.length ?? 0) > 1;
      if (evt.data.success) {
        setStatusMessage(
          generatedBoth
            ? 'Resume and Cover Letter compiled to PDF.'
            : 'Pipeline completed and compiled to PDF.',
        );
      } else {
        setStatusMessage(
          generatedBoth
            ? 'Finished with LaTeX compilation errors on one or more documents.'
            : 'Pipeline completed with LaTeX compilation errors.',
        );
      }
    } else if (evt.event === 'error') {
      setErrorBanner(evt.data.message);
    }
  };

  const handleRunFullPipeline = async () => {
    if (getMissingRequiredFields(form).length > 0) {
      return;
    }
    const controller = startOperation();
    const request = buildGenerateRequest();
    const targets: DocumentType[] =
      request.document_mode === 'both'
        ? ['resume', 'cover_letter']
        : [request.document_type ?? 'resume'];

    setActiveDocument(targets[0]);
    setStrategyResolution(null);
    for (const target of targets) {
      updateDoc(target, (prev) => ({ ...prev, saveResult: null }));
    }
    setStatusMessage(
      form.workflowMode === 'baseline'
        ? 'Starting baseline generation pipeline...'
        : 'Researching company profile and starting pipeline...',
    );

    try {
      await api.streamPipeline(request, handleStreamEvent, controller.signal);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Pipeline failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleDraftBlueprint = async () => {
    if (getMissingRequiredFields(form).length > 0) {
      return;
    }
    const controller = startOperation();
    setActiveTab('blueprint');
    const mode = deriveDocumentMode(form);

    try {
      if (mode === 'both') {
        setActiveDocument('resume');
        setStatusMessage('Drafting Stage 1 blueprint for Resume...');
        const resumeRes = await api.generateBlueprint(
          buildGenerateRequest('resume'),
          controller.signal,
        );
        setProfessionalId(resumeRes.professional_id);
        setResolvedRole(resumeRes.resolved_role);
        if (resumeRes.strategy_resolution) {
          setStrategyResolution(resumeRes.strategy_resolution);
        }
        updateDoc('resume', (prev) => ({
          ...prev,
          blueprint: resumeRes.blueprint,
          saveResult: null,
        }));

        setActiveDocument('cover_letter');
        setStatusMessage('Drafting aligned Stage 1 blueprint for Cover Letter...');
        const clReq = buildGenerateRequest('cover_letter', resumeRes.strategy);
        clReq.language = resumeRes.language;
        clReq.job_description = [
          form.jobDescription.trim(),
          `Aligned Resume Blueprint:\n${resumeRes.blueprint}`,
        ]
          .filter(Boolean)
          .join('\n\n');
        const clRes = await api.generateBlueprint(clReq, controller.signal);
        updateDoc('cover_letter', (prev) => ({
          ...prev,
          blueprint: clRes.blueprint,
          saveResult: null,
        }));
        setStatusMessage(
          'Resume and Cover Letter blueprints ready. Review or switch tabs, then generate LaTeX.',
        );
      } else {
        const targetDoc: DocumentType =
          mode === 'cover_letter' ? 'cover_letter' : 'resume';
        setActiveDocument(targetDoc);
        setStatusMessage(
          `Running Stage 1 (Reasoner) for ${getDocumentLabel(targetDoc)}...`,
        );
        const res = await api.generateBlueprint(
          buildGenerateRequest(targetDoc),
          controller.signal,
        );
        setProfessionalId(res.professional_id);
        setResolvedRole(res.resolved_role);
        if (res.strategy_resolution) {
          setStrategyResolution(res.strategy_resolution);
        }
        updateDoc(targetDoc, (prev) => ({
          ...prev,
          blueprint: res.blueprint,
          saveResult: null,
        }));
        setStatusMessage(
          'Stage 1 blueprint ready. Review or edit, then run Stage 2.',
        );
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(
          err instanceof Error ? err.message : 'Blueprint draft failed.',
        );
      }
    } finally {
      setIsBusy(false);
    }
  };

  const currentDoc = docs[activeDocument];

  const handleGenerateLatexFromBlueprint = async () => {
    if (!currentDoc.blueprint.trim()) {
      return;
    }
    const targetDoc = activeDocument;
    const controller = startOperation();
    setStatusMessage(
      `Running Stage 2 (Coder) for ${getDocumentLabel(targetDoc)}...`,
    );
    setActiveTab('latex');
    try {
      const res = await api.generateLatex(
        {
          blueprint: currentDoc.blueprint,
          document_type: targetDoc,
          language: effectiveLanguage,
          strategy: effectiveStrategy,
          role: effectiveRole,
          company: effectiveCompany,
          country: effectiveCountry,
          compile_pdf: true,
        },
        controller.signal,
      );
      updateDoc(targetDoc, (prev) => ({
        ...prev,
        latexCode: res.latex_code,
        saveResult: null,
      }));
      applyCompileOutcome(targetDoc, res.compile_result);
      setStatusMessage(`${getDocumentLabel(targetDoc)} LaTeX compiled.`);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(
          err instanceof Error ? err.message : 'LaTeX generation failed.',
        );
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleCompile = async () => {
    if (!currentDoc.latexCode.trim()) {
      return;
    }
    const targetDoc = activeDocument;
    const controller = startOperation();
    setStatusMessage(
      `Compiling ${getDocumentLabel(targetDoc)} LaTeX with pdflatex...`,
    );
    try {
      const res = await api.compileLatex(
        {
          latex_code: currentDoc.latexCode,
          document_type: targetDoc,
          language: effectiveLanguage,
          strategy: effectiveStrategy,
          role: effectiveRole,
          company: effectiveCompany,
          country: effectiveCountry,
        },
        controller.signal,
      );
      applyCompileOutcome(targetDoc, res);
      setStatusMessage(
        res.success
          ? `${getDocumentLabel(targetDoc)} compiled (${res.page_count ?? '?'} page${res.page_count === 1 ? '' : 's'}).`
          : `Compilation reported ${res.diagnostics.length} error(s).`,
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(
          err instanceof Error ? err.message : 'Compilation failed.',
        );
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleFixWithAi = async () => {
    if (!currentDoc.latexCode.trim() || !currentDoc.fixFeedback.trim()) {
      return;
    }
    const targetDoc = activeDocument;
    const controller = startOperation();
    setStatusMessage(
      `Repairing ${getDocumentLabel(targetDoc)} LaTeX with Coder...`,
    );
    try {
      const res = await api.fixLatex(
        {
          latex_code: currentDoc.latexCode,
          error_feedback: currentDoc.fixFeedback,
          document_type: targetDoc,
          language: effectiveLanguage,
          strategy: effectiveStrategy,
          role: effectiveRole,
          company: effectiveCompany,
          country: effectiveCountry,
          page_count: currentDoc.compileResult?.page_count ?? null,
          compile_pdf: true,
        },
        controller.signal,
      );
      updateDoc(targetDoc, (prev) => ({ ...prev, latexCode: res.latex_code }));
      applyCompileOutcome(targetDoc, res.compile_result);
      if (res.compile_result?.success && !res.compile_result.page_overflow) {
        updateDoc(targetDoc, (prev) => ({ ...prev, fixFeedback: '' }));
      }
      setStatusMessage(
        res.compile_result?.success
          ? `${getDocumentLabel(targetDoc)} repaired and recompiled.`
          : 'Repair finished, but compilation still reported errors.',
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(
          err instanceof Error ? err.message : 'AI repair failed.',
        );
      }
    } finally {
      setIsBusy(false);
    }
  };

  const persistSingleDocument = async (
    targetDoc: DocumentType,
    signal: AbortSignal,
  ): Promise<SaveDocumentResponse | null> => {
    const slot = docs[targetDoc];
    if (!slot.compileResult?.artifact_id || !slot.latexCode.trim()) {
      return null;
    }
    const res = await api.saveDocument(
      {
        professional_id: professionalId,
        document_type: targetDoc,
        language: effectiveLanguage,
        strategy: effectiveStrategy,
        role: effectiveRole,
        company: effectiveCompany,
        country: effectiveCountry,
        blueprint: slot.blueprint,
        latex_code: slot.latexCode,
        artifact_id: slot.compileResult.artifact_id,
        upload_to_cloudinary: true,
        trigger_portfolio_deploy: true,
      },
      signal,
    );
    updateDoc(targetDoc, (prev) => ({ ...prev, saveResult: res }));
    return res;
  };

  const handleSaveActive = async () => {
    if (!currentDoc.compileResult?.artifact_id || !currentDoc.latexCode.trim()) {
      return;
    }
    const targetDoc = activeDocument;
    const controller = startOperation();
    setStatusMessage(
      `Publishing ${getDocumentLabel(targetDoc)} to Cloudinary and MongoDB...`,
    );
    try {
      await persistSingleDocument(targetDoc, controller.signal);
      setStatusMessage(`${getDocumentLabel(targetDoc)} saved.`);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Save failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveBoth = async () => {
    const controller = startOperation();
    setStatusMessage(
      'Publishing Resume and Cover Letter to Cloudinary and MongoDB...',
    );
    try {
      await persistSingleDocument('resume', controller.signal);
      await persistSingleDocument('cover_letter', controller.signal);
      setStatusMessage('Resume and Cover Letter saved.');
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setErrorBanner(err instanceof Error ? err.message : 'Save failed.');
      }
    } finally {
      setIsBusy(false);
    }
  };

  const pdfPreviewUrl = currentDoc.compileResult?.artifact_id
    ? api.getArtifactPdfUrl(currentDoc.compileResult.artifact_id)
    : null;
  const isSinglePageStrategy =
    activeDocument === 'cover_letter' || effectiveStrategy !== 'master_cv';

  const hasResumeContent = Boolean(
    docs.resume.blueprint || docs.resume.latexCode || docs.resume.compileResult,
  );
  const hasCoverLetterContent = Boolean(
    docs.cover_letter.blueprint ||
      docs.cover_letter.latexCode ||
      docs.cover_letter.compileResult,
  );
  const showDocumentSwitcher =
    (form.workflowMode === 'application' &&
      form.includeResume &&
      form.includeCoverLetter) ||
    (hasResumeContent && hasCoverLetterContent);
  const canSaveBoth = Boolean(
    docs.resume.compileResult?.artifact_id &&
      docs.cover_letter.compileResult?.artifact_id,
  );

  return (
    <div className="flex h-screen flex-col bg-surface-base text-text-primary">
      <StudioHeader
        health={health}
        healthError={healthError}
        checkingHealth={checkingHealth}
        onRefreshHealth={() => void loadHealth()}
      />

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <JobConfigSidebar
          form={form}
          isBusy={isBusy}
          isImportingImages={isImportingImages}
          onChange={handleFormChange}
          onImportImages={(files) => void handleImportImages(files)}
          onImportLocalImagePaths={(paths) => void handleImportLocalImagePaths(paths)}
          onRunFullPipeline={() => void handleRunFullPipeline()}
          onDraftBlueprint={() => void handleDraftBlueprint()}
          onCancel={handleCancel}
        />

        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-surface-panel px-4 py-2">
            <div className="flex flex-wrap items-center gap-2">
              {showDocumentSwitcher && (
                <div
                  role="tablist"
                  aria-label="Active document workspace"
                  className="flex items-center gap-1 rounded-lg bg-surface-elevated p-1"
                >
                  {(['resume', 'cover_letter'] as const).map((docType) => {
                    const slot = docs[docType];
                    const comp = slot.compileResult;
                    const badge = comp
                      ? comp.success
                        ? comp.page_overflow
                          ? `${comp.page_count ?? '?'}p!`
                          : `${comp.page_count ?? '?'}p`
                        : 'Err'
                      : null;
                    return (
                      <button
                        key={docType}
                        type="button"
                        role="tab"
                        aria-selected={activeDocument === docType}
                        onClick={() => setActiveDocument(docType)}
                        className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                          activeDocument === docType
                            ? 'bg-accent text-white shadow-sm'
                            : 'text-text-secondary hover:text-text-primary'
                        }`}
                      >
                        {getDocumentLabel(docType)}
                        {badge && (
                          <span
                            className={`rounded px-1.5 py-0.2 text-[10px] font-bold ${
                              activeDocument === docType
                                ? 'bg-white/20 text-white'
                                : comp?.success && !comp.page_overflow
                                  ? 'bg-emerald-500/15 text-emerald-500'
                                  : 'bg-amber-500/20 text-amber-500'
                            }`}
                          >
                            {badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}

              <div className="flex items-center gap-1 rounded-lg bg-surface-elevated p-1">
                <button
                  type="button"
                  onClick={() => setActiveTab('blueprint')}
                  className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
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
                  className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    activeTab === 'latex'
                      ? 'bg-surface-panel text-text-primary shadow-sm ring-1 ring-border-subtle'
                      : 'text-text-muted hover:text-text-primary'
                  }`}
                >
                  <Code2 className="h-3.5 w-3.5" />
                  2. LaTeX &amp; Preview
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {statusMessage && (
                <span
                  role="status"
                  className={`inline-flex items-center gap-1.5 text-xs text-text-secondary ${
                    isBusy || isImportingImages ? 'cursor-progress' : 'cursor-default'
                  }`}
                >
                  {(isBusy || isImportingImages) && (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
                  )}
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
                        title={label}
                        onClick={() => setSplitMode(id)}
                        className={`inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-md transition-colors ${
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
                    disabled={isBusy || !currentDoc.latexCode.trim()}
                    onClick={() => void handleCompile()}
                    className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs font-medium text-text-primary transition-colors hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Hammer className="h-3.5 w-3.5" />
                    Recompile
                  </button>

                  {canSaveBoth && (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => void handleSaveBoth()}
                      className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-semibold text-accent transition-colors hover:bg-accent/20 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Save className="h-3.5 w-3.5" />
                      Save Both
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={isBusy || !currentDoc.compileResult?.artifact_id}
                    onClick={() => void handleSaveActive()}
                    className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Save className="h-3.5 w-3.5" />
                    Save &amp; Publish
                  </button>
                </>
              )}
            </div>
          </div>

          {strategyResolution && (
            <StrategyBanner resolution={strategyResolution} />
          )}

          {errorBanner && (
            <div
              role="alert"
              className="flex items-center gap-2 border-b border-red-500/30 bg-red-500/10 px-4 py-2 text-xs text-red-400"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{errorBanner}</span>
            </div>
          )}

          {currentDoc.saveResult && (
            <div
              role="status"
              className="flex flex-wrap items-center gap-3 border-b border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-500 dark:text-emerald-400"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>
                {getDocumentLabel(activeDocument)} saved to MongoDB (
                {currentDoc.saveResult.record_id})
              </span>
              {currentDoc.saveResult.uploaded_to_cloudinary && (
                <a
                  href={currentDoc.saveResult.pdf_url}
                  target="_blank"
                  rel="noreferrer"
                  className="cursor-pointer underline hover:opacity-80"
                >
                  Open Cloudinary PDF
                </a>
              )}
              {currentDoc.saveResult.portfolio_deploy_triggered && (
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
                    Stage 1 Tagged Blueprint ({getDocumentLabel(activeDocument)})
                  </h2>
                  <p className="text-xs text-text-muted">
                    Inspect or adjust `[TARGET MATCH]` and `[SECONDARY ENTRY]`
                    selections before generating LaTeX.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isBusy || !currentDoc.blueprint.trim()}
                  onClick={() => void handleGenerateLatexFromBlueprint()}
                  className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
                >
                  Generate LaTeX from Blueprint
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>

              <textarea
                aria-label="Reasoner blueprint editor"
                value={currentDoc.blueprint}
                onChange={(e) =>
                  updateDoc(activeDocument, (prev) => ({
                    ...prev,
                    blueprint: e.target.value,
                  }))
                }
                placeholder="Run Stage 1 or the full streaming pipeline to generate the Reasoner's tagged blueprint..."
                className="min-h-[360px] flex-1 cursor-text resize-none rounded-xl border border-border-subtle bg-surface-panel p-4 font-mono text-xs leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent focus:outline-none"
              />
            </div>
          ) : (
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <div
                className={`grid min-h-0 flex-1 gap-3 overflow-hidden p-3 ${
                  splitMode === 'split'
                    ? 'grid-cols-1 xl:grid-cols-2'
                    : 'grid-cols-1'
                }`}
              >
                {splitMode !== 'preview' && (
                  <div className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-border-subtle bg-surface-panel">
                    <div className="flex items-center justify-between border-b border-border-subtle px-3 py-2">
                      <span className="text-xs font-semibold text-text-primary">
                        {getDocumentLabel(activeDocument)} LaTeX Source
                        (CodeMirror 6)
                      </span>
                      <span className="text-[11px] text-text-muted">
                        Ctrl+Enter to recompile
                      </span>
                    </div>
                    <div className="min-h-0 flex-1">
                      <LatexEditor
                        value={currentDoc.latexCode}
                        onChange={(value) =>
                          updateDoc(activeDocument, (prev) => ({
                            ...prev,
                            latexCode: value,
                          }))
                        }
                        diagnostics={currentDoc.compileResult?.diagnostics ?? []}
                        isDark={isDark}
                        readOnly={isBusy}
                        focusRequest={currentDoc.focusRequest}
                        onCompileShortcut={() => void handleCompile()}
                      />
                    </div>
                  </div>
                )}

                {splitMode !== 'editor' && (
                  <PdfPreview
                    pdfUrl={pdfPreviewUrl}
                    pageCount={currentDoc.compileResult?.page_count ?? null}
                    pageOverflow={Boolean(
                      currentDoc.compileResult?.page_overflow,
                    )}
                    isSinglePageStrategy={isSinglePageStrategy}
                    compileSuccess={
                      currentDoc.compileResult
                        ? currentDoc.compileResult.success
                        : null
                    }
                  />
                )}
              </div>

              <DiagnosticsDrawer
                compileResult={currentDoc.compileResult}
                fixFeedback={currentDoc.fixFeedback}
                onChangeFixFeedback={(value) =>
                  updateDoc(activeDocument, (prev) => ({
                    ...prev,
                    fixFeedback: value,
                  }))
                }
                onRunFix={() => void handleFixWithAi()}
                onJumpToLine={(line) =>
                  updateDoc(activeDocument, (prev) => ({
                    ...prev,
                    focusRequest: {
                      line,
                      seq: (prev.focusRequest?.seq ?? 0) + 1,
                    },
                  }))
                }
                isBusy={isBusy}
                hasLatex={Boolean(currentDoc.latexCode.trim())}
              />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
