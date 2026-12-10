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
  SlidersHorizontal,
  Square,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { StudioApiClient, studioApi } from './api/client';
import type {
  CompileResponse,
  DocumentMode,
  DocumentType,
  GenerateRequest,
  HealthResponse,
  LLMProvider,
  LanguageCode,
  RequestedStrategyType,
  SaveDocumentResponse,
  StrategyResolution,
  StrategyType,
  StreamEvent,
} from './api/types';
import { BlueprintViewer } from './components/BlueprintViewer';
import { DiagnosticsDrawer } from './components/DiagnosticsDrawer';
import { JobConfigSidebar } from './components/JobConfigSidebar';
import {
  type EditorFocusRequest,
  LatexEditor,
} from './components/LatexEditor';
import { PdfPreview } from './components/PdfPreview';
import {
  type ProcessItemStatus,
  type ProcessItemSummary,
  StrategyBanner,
} from './components/StrategyBanner';
import { StudioHeader } from './components/StudioHeader';
import { useSystemTheme } from './hooks/useSystemTheme';
import { fileToDataUrl } from './utils/fileEncoding';
import {
  ALL_BASELINE_LANGUAGES,
  type StudioFormState,
  getMissingRequiredFields,
} from './utils/formValidation';
import { buildDefaultFixFeedback } from './utils/latexDiagnostics';

type WorkspaceTab = 'blueprint' | 'latex';
type SplitMode = 'split' | 'editor' | 'preview';
type CompactPane = 'config' | 'workspace';
type WorkspaceSlotKey =
  | 'resume'
  | 'cover_letter'
  | 'baseline:en'
  | 'baseline:fr'
  | 'baseline:pt-br';

interface DocumentSlotState {
  status: ProcessItemStatus;
  strategyResolution: StrategyResolution | null;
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
  baselineLanguages: [...ALL_BASELINE_LANGUAGES],
  role: '',
  company: '',
  country: '',
  jobDescription: '',
};

function createEmptyDocSlot(): DocumentSlotState {
  return {
    status: 'idle',
    strategyResolution: null,
    blueprint: '',
    latexCode: '',
    compileResult: null,
    saveResult: null,
    fixFeedback: '',
    focusRequest: null,
  };
}

function baselineSlotKey(lang: LanguageCode): WorkspaceSlotKey {
  return `baseline:${lang}`;
}

function isBaselineSlot(slot: WorkspaceSlotKey): boolean {
  return slot.startsWith('baseline:');
}

function getSlotDocumentType(slot: WorkspaceSlotKey): DocumentType {
  return slot === 'cover_letter' ? 'cover_letter' : 'resume';
}

function getSlotLanguage(
  slot: WorkspaceSlotKey,
  resolvedAppLanguage: LanguageCode,
): LanguageCode {
  if (slot === 'baseline:en') {
    return 'en';
  }
  if (slot === 'baseline:fr') {
    return 'fr';
  }
  if (slot === 'baseline:pt-br') {
    return 'pt-br';
  }
  return resolvedAppLanguage;
}

function getSlotDisplayLabel(slot: WorkspaceSlotKey): string {
  if (slot === 'resume') {
    return 'Resume';
  }
  if (slot === 'cover_letter') {
    return 'Cover Letter';
  }
  return slot.replace('baseline:', '').toUpperCase();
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
  const [provider, setProvider] = useState<LLMProvider>('gemini');
  const userPickedProviderRef = useRef(false);

  const [form, setForm] = useState<StudioFormState>(INITIAL_FORM);
  const [activeSlot, setActiveSlot] = useState<WorkspaceSlotKey>('resume');
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('blueprint');
  const [splitMode, setSplitMode] = useState<SplitMode>('split');
  const [compactPane, setCompactPane] = useState<CompactPane>('config');
  const [isBusy, setIsBusy] = useState(false);
  const [isImportingImages, setIsImportingImages] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [professionalId, setProfessionalId] = useState<string | null>(null);
  const [resolvedRole, setResolvedRole] = useState<string>('role');
  const [strategyResolution, setStrategyResolution] =
    useState<StrategyResolution | null>(null);
  const [activeBatchSlots, setActiveBatchSlots] = useState<WorkspaceSlotKey[]>(
    [],
  );
  const [docs, setDocs] = useState<Record<WorkspaceSlotKey, DocumentSlotState>>({
    resume: createEmptyDocSlot(),
    cover_letter: createEmptyDocSlot(),
    'baseline:en': createEmptyDocSlot(),
    'baseline:fr': createEmptyDocSlot(),
    'baseline:pt-br': createEmptyDocSlot(),
  });

  const abortRef = useRef<AbortController | null>(null);
  const activeSlotRef = useRef<WorkspaceSlotKey>(activeSlot);
  const workflowModeRef = useRef(form.workflowMode);
  const activeBatchRef = useRef<WorkspaceSlotKey[]>(activeBatchSlots);

  useEffect(() => {
    activeSlotRef.current = activeSlot;
  }, [activeSlot]);

  useEffect(() => {
    workflowModeRef.current = form.workflowMode;
  }, [form.workflowMode]);

  useEffect(() => {
    activeBatchRef.current = activeBatchSlots;
  }, [activeBatchSlots]);

  const loadHealth = useCallback(async () => {
    setCheckingHealth(true);
    try {
      const result = await api.fetchHealth();
      setHealth(result);
      setHealthError(null);
      if (!userPickedProviderRef.current) {
        const defaultProvider: LLMProvider =
          result.active_provider === 'gemini' && result.gemini_configured !== false
            ? 'gemini'
            : 'ollama';
        setProvider(defaultProvider);
      } else if (result.gemini_configured === false) {
        setProvider('ollama');
      }
    } catch (err) {
      setHealth(null);
      setHealthError(
        err instanceof Error ? err.message : 'Unable to reach FastAPI',
      );
    } finally {
      setCheckingHealth(false);
    }
  }, [api]);

  const handleProviderChange = useCallback((next: LLMProvider) => {
    userPickedProviderRef.current = true;
    setProvider(next);
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const updateDoc = useCallback(
    (
      slotKey: WorkspaceSlotKey,
      updater: (prev: DocumentSlotState) => DocumentSlotState,
    ) => {
      setDocs((prev) => ({
        ...prev,
        [slotKey]: updater(prev[slotKey]),
      }));
    },
    [],
  );

  const handleFormChange = (patch: Partial<StudioFormState>) => {
    const next: StudioFormState = { ...form, ...patch };
    setForm(next);

    if (next.workflowMode === 'baseline') {
      const activeLang = isBaselineSlot(activeSlot)
        ? getSlotLanguage(activeSlot, 'en')
        : null;
      if (!activeLang || !next.baselineLanguages.includes(activeLang)) {
        setActiveSlot(baselineSlotKey(next.baselineLanguages[0] ?? 'en'));
      }
      return;
    }

    if (next.includeResume && !next.includeCoverLetter) {
      setActiveSlot('resume');
    } else if (!next.includeResume && next.includeCoverLetter) {
      setActiveSlot('cover_letter');
    } else if (isBaselineSlot(activeSlot)) {
      setActiveSlot('resume');
    }
  };

  const effectiveStrategy: StrategyType =
    form.workflowMode === 'baseline'
      ? form.baselineStrategy
      : strategyResolution?.strategy ??
        (form.includeResume && form.networkingHandout
          ? 'networking_resume'
          : 'targeted_resume');

  const resolvedAppLanguage: LanguageCode =
    strategyResolution?.resolved_language ?? 'en';
  const activeDocType = getSlotDocumentType(activeSlot);
  const activeSlotLanguage = getSlotLanguage(activeSlot, resolvedAppLanguage);

  const effectiveCompany =
    form.workflowMode === 'baseline'
      ? 'none'
      : form.company.trim() || 'unknown-company';

  const effectiveCountry =
    form.workflowMode === 'baseline'
      ? 'france'
      : form.country.trim() || 'unknown-country';

  const effectiveRole =
    form.workflowMode === 'baseline'
      ? resolvedRole
      : form.role.trim() || resolvedRole;

  const applyCompileOutcome = useCallback(
    (slotKey: WorkspaceSlotKey, result: CompileResponse | null) => {
      updateDoc(slotKey, (prev) => {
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
    overrideBaselineLang?: LanguageCode,
  ): GenerateRequest => {
    if (form.workflowMode === 'baseline') {
      const targetLangs = overrideBaselineLang
        ? [overrideBaselineLang]
        : form.baselineLanguages;
      return {
        document_type: 'resume',
        document_mode: 'resume',
        language: targetLangs[0] ?? 'en',
        languages: targetLangs,
        strategy: overrideStrategy ?? form.baselineStrategy,
        role: null,
        company: 'none',
        country: 'france',
        job_description: '',
        provider,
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
      provider,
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
    setDocs((prev) => {
      const next = { ...prev };
      for (const key of Object.keys(next) as WorkspaceSlotKey[]) {
        if (next[key].status === 'queued' || next[key].status === 'running') {
          next[key] = { ...next[key], status: 'idle' };
        }
      }
      return next;
    });
    setStatusMessage('Operation aborted.');
  };

  const markActiveBatchFailed = (fallbackStatus: string) => {
    setDocs((prev) => {
      const next = { ...prev };
      let markedRunning = false;
      for (const key of Object.keys(next) as WorkspaceSlotKey[]) {
        if (next[key].status === 'running') {
          next[key] = { ...next[key], status: 'error' };
          markedRunning = true;
        } else if (next[key].status === 'queued') {
          next[key] = { ...next[key], status: 'idle' };
        }
      }
      if (!markedRunning) {
        const current = activeSlotRef.current;
        if (next[current] && next[current].status === 'idle') {
          next[current] = { ...next[current], status: 'error' };
        }
      }
      return next;
    });
    setStatusMessage(fallbackStatus);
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
      const extracted = await api.extractJdFromImages({
        images: encoded,
        provider,
      });
      applyExtractedImageContext(extracted);
      setStatusMessage('Extracted context from image.');
    } catch (err) {
      setStatusMessage('Image extraction failed.');
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Unable to extract text from image.',
      );
      void loadHealth();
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
      const extracted = await api.extractJdFromImages({
        local_paths: capped,
        provider,
      });
      applyExtractedImageContext(extracted);
      setStatusMessage('Extracted context from pasted image file.');
    } catch (err) {
      setStatusMessage('Image extraction failed.');
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Unable to extract text from pasted image file.',
      );
      void loadHealth();
    } finally {
      setIsImportingImages(false);
    }
  };

  const resolveEventSlot = (
    docType?: DocumentType,
    language?: LanguageCode,
  ): WorkspaceSlotKey => {
    if (workflowModeRef.current === 'baseline') {
      if (language) {
        return baselineSlotKey(language);
      }
      return isBaselineSlot(activeSlotRef.current)
        ? activeSlotRef.current
        : 'baseline:en';
    }
    if (docType) {
      return docType;
    }
    return isBaselineSlot(activeSlotRef.current)
      ? 'resume'
      : activeSlotRef.current;
  };

  const handleStreamEvent = (evt: StreamEvent) => {
    if (evt.event === 'status') {
      if (evt.data.document_type || evt.data.language) {
        const targetSlot = resolveEventSlot(
          evt.data.document_type,
          evt.data.language,
        );
        setActiveSlot(targetSlot);
        updateDoc(targetSlot, (prev) => ({
          ...prev,
          status:
            prev.status === 'ready' || prev.status === 'error'
              ? prev.status
              : 'running',
        }));
      }
      setStatusMessage(evt.data.message);
    } else if (evt.event === 'strategy') {
      setStrategyResolution(evt.data);
      const firstSlot = activeBatchRef.current[0];
      if (firstSlot) {
        updateDoc(firstSlot, (prev) => ({
          ...prev,
          strategyResolution: prev.strategyResolution ?? evt.data,
        }));
      }
    } else if (evt.event === 'blueprint') {
      const targetSlot = resolveEventSlot(
        evt.data.document_type,
        evt.data.language,
      );
      setProfessionalId(evt.data.professional_id);
      setResolvedRole(evt.data.resolved_role);
      if (evt.data.strategy_resolution) {
        setStrategyResolution(evt.data.strategy_resolution);
      }
      setActiveSlot(targetSlot);
      updateDoc(targetSlot, (prev) => ({
        ...prev,
        status: 'running',
        strategyResolution:
          evt.data.strategy_resolution ?? prev.strategyResolution,
        blueprint: evt.data.blueprint,
        saveResult: null,
      }));
    } else if (evt.event === 'latex') {
      const targetSlot = resolveEventSlot(
        evt.data.document_type,
        evt.data.language,
      );
      setActiveSlot(targetSlot);
      updateDoc(targetSlot, (prev) => ({
        ...prev,
        status: 'running',
        latexCode: evt.data.latex_code,
      }));
      setActiveTab('latex');
    } else if (evt.event === 'compiled') {
      const targetSlot = resolveEventSlot(
        evt.data.document_type,
        evt.data.language,
      );
      setActiveSlot(targetSlot);
      applyCompileOutcome(targetSlot, evt.data);
      updateDoc(targetSlot, (prev) => ({
        ...prev,
        status: evt.data.success ? 'ready' : 'error',
      }));
      setActiveTab('latex');
    } else if (evt.event === 'done') {
      const firstSlot = activeBatchRef.current[0];
      if (firstSlot) {
        setActiveSlot(firstSlot);
      }
      const langCount = evt.data.languages?.length ?? 1;
      const generatedBoth = (evt.data.document_types?.length ?? 0) > 1;
      if (evt.data.success) {
        if (langCount > 1 && evt.data.languages) {
          setStatusMessage(
            `Compiled ${evt.data.languages.map((l) => l.toUpperCase()).join(', ')} PDFs.`,
          );
        } else {
          setStatusMessage(
            generatedBoth
              ? 'Resume and Cover Letter compiled to PDF.'
              : 'Pipeline completed and compiled to PDF.',
          );
        }
      } else {
        setStatusMessage(
          generatedBoth || langCount > 1
            ? 'Finished with LaTeX compilation errors on one or more documents.'
            : 'Pipeline completed with LaTeX compilation errors.',
        );
      }
    } else if (evt.event === 'error') {
      markActiveBatchFailed('Pipeline failed.');
      setErrorBanner(evt.data.message);
      void loadHealth();
    }
  };

  const handleRunFullPipeline = async () => {
    if (getMissingRequiredFields(form).length > 0) {
      return;
    }
    const controller = startOperation();
    const request = buildGenerateRequest();
    const targetSlots: WorkspaceSlotKey[] =
      form.workflowMode === 'baseline'
        ? form.baselineLanguages.map(baselineSlotKey)
        : request.document_mode === 'both'
          ? ['resume', 'cover_letter']
          : [request.document_type ?? 'resume'];

    setActiveBatchSlots(targetSlots);
    activeBatchRef.current = targetSlots;
    setActiveSlot(targetSlots[0]);
    setCompactPane('workspace');
    setStrategyResolution(null);
    setDocs((prev) => {
      const next = { ...prev };
      for (const slot of targetSlots) {
        next[slot] = {
          ...createEmptyDocSlot(),
          status: 'queued',
        };
      }
      return next;
    });
    setStatusMessage(
      form.workflowMode === 'baseline'
        ? `Starting baseline pipeline (${form.baselineLanguages.map((l) => l.toUpperCase()).join(', ')})...`
        : 'Researching company profile and starting pipeline...',
    );

    try {
      await api.streamPipeline(request, handleStreamEvent, controller.signal);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        markActiveBatchFailed('Pipeline failed.');
        setErrorBanner(err instanceof Error ? err.message : 'Pipeline failed.');
        void loadHealth();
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
    setCompactPane('workspace');
    setStrategyResolution(null);

    const targetSlots: WorkspaceSlotKey[] =
      form.workflowMode === 'baseline'
        ? form.baselineLanguages.map(baselineSlotKey)
        : deriveDocumentMode(form) === 'both'
          ? ['resume', 'cover_letter']
          : [deriveDocumentMode(form) === 'cover_letter' ? 'cover_letter' : 'resume'];

    setActiveBatchSlots(targetSlots);
    activeBatchRef.current = targetSlots;
    setActiveSlot(targetSlots[0]);
    setDocs((prev) => {
      const next = { ...prev };
      for (const slot of targetSlots) {
        next[slot] = {
          ...createEmptyDocSlot(),
          status: 'queued',
        };
      }
      return next;
    });

    try {
      if (form.workflowMode === 'baseline') {
        for (const lang of form.baselineLanguages) {
          const slot = baselineSlotKey(lang);
          setActiveSlot(slot);
          updateDoc(slot, (prev) => ({ ...prev, status: 'running' }));
          setStatusMessage(
            `Drafting Stage 1 blueprint (${lang.toUpperCase()})...`,
          );
          const res = await api.generateBlueprint(
            buildGenerateRequest('resume', form.baselineStrategy, lang),
            controller.signal,
          );
          setProfessionalId(res.professional_id);
          setResolvedRole(res.resolved_role);
          if (res.strategy_resolution) {
            setStrategyResolution(res.strategy_resolution);
          }
          updateDoc(slot, (prev) => ({
            ...prev,
            status: 'ready',
            strategyResolution: res.strategy_resolution ?? null,
            blueprint: res.blueprint,
            saveResult: null,
          }));
        }
        setActiveSlot(targetSlots[0]);
        setStatusMessage(
          form.baselineLanguages.length > 1
            ? 'All selected baseline blueprints are ready.'
            : 'Stage 1 blueprint ready. Review or edit, then run Stage 2.',
        );
        return;
      }

      const mode = deriveDocumentMode(form);
      if (mode === 'both') {
        setActiveSlot('resume');
        updateDoc('resume', (prev) => ({ ...prev, status: 'running' }));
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
          status: 'ready',
          strategyResolution: resumeRes.strategy_resolution ?? null,
          blueprint: resumeRes.blueprint,
          saveResult: null,
        }));

        setActiveSlot('cover_letter');
        updateDoc('cover_letter', (prev) => ({ ...prev, status: 'running' }));
        setStatusMessage(
          'Drafting aligned Stage 1 blueprint for Cover Letter...',
        );
        const clReq = buildGenerateRequest('cover_letter', resumeRes.strategy);
        clReq.language = resumeRes.language;
        clReq.job_description = [
          form.jobDescription.trim(),
          `Reference Resume Blueprint (do NOT copy its resume structure — use strictly to keep project names, dates, and metrics consistent in your Cover Letter narrative):\n${resumeRes.blueprint}`,
        ]
          .filter(Boolean)
          .join('\n\n');
        const clRes = await api.generateBlueprint(clReq, controller.signal);
        updateDoc('cover_letter', (prev) => ({
          ...prev,
          status: 'ready',
          strategyResolution:
            clRes.strategy_resolution ?? resumeRes.strategy_resolution ?? null,
          blueprint: clRes.blueprint,
          saveResult: null,
        }));
        setActiveSlot('resume');
        setStatusMessage(
          'Resume and Cover Letter blueprints ready. Review or switch tabs, then generate LaTeX.',
        );
      } else {
        const targetSlot: WorkspaceSlotKey =
          mode === 'cover_letter' ? 'cover_letter' : 'resume';
        setActiveSlot(targetSlot);
        updateDoc(targetSlot, (prev) => ({ ...prev, status: 'running' }));
        setStatusMessage(
          `Running Stage 1 (Reasoner) for ${getSlotDisplayLabel(targetSlot)}...`,
        );
        const res = await api.generateBlueprint(
          buildGenerateRequest(targetSlot),
          controller.signal,
        );
        setProfessionalId(res.professional_id);
        setResolvedRole(res.resolved_role);
        if (res.strategy_resolution) {
          setStrategyResolution(res.strategy_resolution);
        }
        updateDoc(targetSlot, (prev) => ({
          ...prev,
          status: 'ready',
          strategyResolution: res.strategy_resolution ?? null,
          blueprint: res.blueprint,
          saveResult: null,
        }));
        setStatusMessage(
          'Stage 1 blueprint ready. Review or edit, then run Stage 2.',
        );
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        markActiveBatchFailed('Blueprint draft failed.');
        setErrorBanner(
          err instanceof Error ? err.message : 'Blueprint draft failed.',
        );
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const currentDoc = docs[activeSlot];

  const streamStage2ForSlot = async (
    targetSlot: WorkspaceSlotKey,
    signal: AbortSignal,
    options?: { switchToLatexOnOutput?: boolean },
  ): Promise<{ compiledOk: boolean; hadError: boolean }> => {
    const slotDoc = docs[targetSlot];
    const slotResolution = slotDoc.strategyResolution ?? strategyResolution;
    const slotLabel = getSlotDisplayLabel(targetSlot);
    const switchToLatex = options?.switchToLatexOnOutput ?? true;
    let hadError = false;
    let compiledOk = true;

    updateDoc(targetSlot, (prev) => ({ ...prev, status: 'running' }));
    setStatusMessage(`Running Stage 2 (Coder) for ${slotLabel}...`);

    await api.streamGenerateLatex(
      {
        blueprint: slotDoc.blueprint,
        document_type: getSlotDocumentType(targetSlot),
        language: getSlotLanguage(targetSlot, resolvedAppLanguage),
        strategy: slotResolution?.strategy ?? effectiveStrategy,
        role: effectiveRole,
        company: effectiveCompany,
        country: effectiveCountry,
        cultural_standard: slotResolution?.cultural_standard ?? null,
        compile_pdf: true,
        provider,
      },
      (evt) => {
        if (evt.event === 'status') {
          setStatusMessage(evt.data.message);
        } else if (evt.event === 'latex') {
          updateDoc(targetSlot, (prev) => ({
            ...prev,
            latexCode: evt.data.latex_code,
            saveResult: null,
          }));
          if (switchToLatex) {
            setActiveTab('latex');
          }
        } else if (evt.event === 'compiled') {
          compiledOk = evt.data.success;
          applyCompileOutcome(targetSlot, evt.data);
          updateDoc(targetSlot, (prev) => ({
            ...prev,
            status: evt.data.success ? 'ready' : 'error',
          }));
          if (switchToLatex) {
            setActiveTab('latex');
          }
        } else if (evt.event === 'done') {
          compiledOk = evt.data.success;
          setStatusMessage(
            evt.data.success
              ? `${slotLabel} LaTeX compiled.`
              : `${slotLabel} compiled with LaTeX errors.`,
          );
        } else if (evt.event === 'error') {
          hadError = true;
          compiledOk = false;
          updateDoc(targetSlot, (prev) => ({ ...prev, status: 'error' }));
          setStatusMessage('LaTeX generation failed.');
          setErrorBanner(evt.data.message);
          void loadHealth();
        }
      },
      signal,
    );

    return { compiledOk, hadError };
  };

  const handleGenerateLatexFromBlueprint = async () => {
    if (!currentDoc.blueprint.trim()) {
      return;
    }
    const targetSlot = activeSlot;
    const controller = startOperation();
    try {
      const { hadError } = await streamStage2ForSlot(
        targetSlot,
        controller.signal,
      );
      if (!hadError) {
        setActiveTab('latex');
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        updateDoc(targetSlot, (prev) => ({ ...prev, status: 'error' }));
        setStatusMessage('LaTeX generation failed.');
        setErrorBanner(
          err instanceof Error ? err.message : 'LaTeX generation failed.',
        );
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleGenerateAllLatexFromBlueprints = async (
    targetSlots: WorkspaceSlotKey[],
  ) => {
    const validSlots = targetSlots.filter(
      (key) => docs[key].blueprint.trim().length > 0,
    );
    if (validSlots.length === 0) {
      return;
    }
    const controller = startOperation();
    setActiveBatchSlots(validSlots);
    activeBatchRef.current = validSlots;
    setActiveSlot(validSlots[0]);
    setDocs((prev) => {
      const next = { ...prev };
      for (const slot of validSlots) {
        next[slot] = { ...next[slot], status: 'queued' };
      }
      return next;
    });

    try {
      let allCompiledOk = true;
      let anyError = false;
      for (const slot of validSlots) {
        if (controller.signal.aborted) {
          return;
        }
        setActiveSlot(slot);
        const { compiledOk, hadError } = await streamStage2ForSlot(
          slot,
          controller.signal,
          { switchToLatexOnOutput: false },
        );
        allCompiledOk = allCompiledOk && compiledOk;
        if (hadError) {
          anyError = true;
          markActiveBatchFailed('LaTeX generation failed.');
          break;
        }
      }
      if (!anyError) {
        setActiveSlot(validSlots[0]);
        setActiveTab('latex');
        const labels = validSlots.map(getSlotDisplayLabel).join(', ');
        setStatusMessage(
          allCompiledOk
            ? `Compiled ${labels} PDFs from blueprints.`
            : 'Finished with LaTeX compilation errors on one or more documents.',
        );
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        markActiveBatchFailed('LaTeX generation failed.');
        setErrorBanner(
          err instanceof Error ? err.message : 'LaTeX generation failed.',
        );
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleCompile = async () => {
    if (!currentDoc.latexCode.trim()) {
      return;
    }
    const targetSlot = activeSlot;
    const controller = startOperation();
    setStatusMessage(
      `Compiling ${getSlotDisplayLabel(targetSlot)} LaTeX with pdflatex...`,
    );
    try {
      const res = await api.compileLatex(
        {
          latex_code: currentDoc.latexCode,
          document_type: getSlotDocumentType(targetSlot),
          language: getSlotLanguage(targetSlot, resolvedAppLanguage),
          strategy: effectiveStrategy,
          role: effectiveRole,
          company: effectiveCompany,
          country: effectiveCountry,
        },
        controller.signal,
      );
      applyCompileOutcome(targetSlot, res);
      setStatusMessage(
        res.success
          ? `${getSlotDisplayLabel(targetSlot)} compiled (${res.page_count ?? '?'} page${res.page_count === 1 ? '' : 's'}).`
          : `Compilation reported ${res.diagnostics.length} error(s).`,
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setStatusMessage('Compilation failed.');
        setErrorBanner(
          err instanceof Error ? err.message : 'Compilation failed.',
        );
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleFixWithAi = async () => {
    if (!currentDoc.latexCode.trim() || !currentDoc.fixFeedback.trim()) {
      return;
    }
    const targetSlot = activeSlot;
    const controller = startOperation();
    setStatusMessage(
      `Repairing ${getSlotDisplayLabel(targetSlot)} LaTeX with Coder...`,
    );
    try {
      const slotResolution = currentDoc.strategyResolution ?? strategyResolution;
      const res = await api.fixLatex(
        {
          latex_code: currentDoc.latexCode,
          error_feedback: currentDoc.fixFeedback,
          document_type: getSlotDocumentType(targetSlot),
          language: getSlotLanguage(targetSlot, resolvedAppLanguage),
          strategy: slotResolution?.strategy ?? effectiveStrategy,
          role: effectiveRole,
          company: effectiveCompany,
          country: effectiveCountry,
          cultural_standard: slotResolution?.cultural_standard ?? null,
          page_count: currentDoc.compileResult?.page_count ?? null,
          compile_pdf: true,
          provider,
        },
        controller.signal,
      );
      updateDoc(targetSlot, (prev) => ({ ...prev, latexCode: res.latex_code }));
      applyCompileOutcome(targetSlot, res.compile_result);
      if (res.compile_result?.success && !res.compile_result.page_overflow) {
        updateDoc(targetSlot, (prev) => ({ ...prev, fixFeedback: '' }));
      }
      setStatusMessage(
        res.compile_result?.success
          ? `${getSlotDisplayLabel(targetSlot)} repaired and recompiled.`
          : 'Repair finished, but compilation still reported errors.',
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setStatusMessage('AI repair failed.');
        setErrorBanner(
          err instanceof Error ? err.message : 'AI repair failed.',
        );
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const persistSingleSlot = async (
    targetSlot: WorkspaceSlotKey,
    signal: AbortSignal,
    triggerPortfolioDeploy = true,
  ): Promise<SaveDocumentResponse | null> => {
    const slot = docs[targetSlot];
    if (!slot.compileResult?.artifact_id || !slot.latexCode.trim()) {
      return null;
    }
    const res = await api.saveDocument(
      {
        professional_id: professionalId,
        document_type: getSlotDocumentType(targetSlot),
        language: getSlotLanguage(targetSlot, resolvedAppLanguage),
        strategy: effectiveStrategy,
        role: effectiveRole,
        company: effectiveCompany,
        country: effectiveCountry,
        blueprint: slot.blueprint,
        latex_code: slot.latexCode,
        artifact_id: slot.compileResult.artifact_id,
        upload_to_cloudinary: true,
        trigger_portfolio_deploy: triggerPortfolioDeploy,
      },
      signal,
    );
    updateDoc(targetSlot, (prev) => ({ ...prev, saveResult: res }));
    return res;
  };

  const handleSaveActive = async () => {
    if (!currentDoc.compileResult?.artifact_id || !currentDoc.latexCode.trim()) {
      return;
    }
    const targetSlot = activeSlot;
    const controller = startOperation();
    setStatusMessage(
      `Publishing ${getSlotDisplayLabel(targetSlot)} to Cloudinary and MongoDB...`,
    );
    try {
      await persistSingleSlot(targetSlot, controller.signal, true);
      setStatusMessage(`${getSlotDisplayLabel(targetSlot)} saved.`);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setStatusMessage('Save failed.');
        setErrorBanner(err instanceof Error ? err.message : 'Save failed.');
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveBatch = async (targetSlots: WorkspaceSlotKey[]) => {
    const readySlots = targetSlots.filter(
      (key) => docs[key].compileResult?.artifact_id && docs[key].latexCode.trim(),
    );
    if (readySlots.length === 0) {
      return;
    }
    const controller = startOperation();
    setStatusMessage(
      `Publishing ${readySlots.map(getSlotDisplayLabel).join(', ')} to Cloudinary and MongoDB...`,
    );
    try {
      for (let idx = 0; idx < readySlots.length; idx += 1) {
        const isLast = idx === readySlots.length - 1;
        await persistSingleSlot(readySlots[idx], controller.signal, isLast);
      }
      setStatusMessage(
        `Saved ${readySlots.map(getSlotDisplayLabel).join(', ')}.`,
      );
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setStatusMessage('Save failed.');
        setErrorBanner(err instanceof Error ? err.message : 'Save failed.');
        void loadHealth();
      }
    } finally {
      setIsBusy(false);
    }
  };

  const pdfPreviewUrl = currentDoc.compileResult?.artifact_id
    ? api.getArtifactPdfUrl(currentDoc.compileResult.artifact_id)
    : null;
  const isSinglePageStrategy =
    activeDocType === 'cover_letter' || effectiveStrategy !== 'master_cv';

  const isSlotCompleted = (slotKey: WorkspaceSlotKey): boolean => {
    const slot = docs[slotKey];
    return slot.status === 'ready' || slot.status === 'error';
  };

  const completedBaselineSlots: WorkspaceSlotKey[] = ALL_BASELINE_LANGUAGES.map(
    baselineSlotKey,
  ).filter(isSlotCompleted);

  const completedAppSlots: WorkspaceSlotKey[] = (
    ['resume', 'cover_letter'] as const
  ).filter(isSlotCompleted);

  // Expose interactive workspace tabs ONLY after processing finishes AND ONLY
  // for documents that actually completed (never unfinished or queued slots).
  const switcherSlots: WorkspaceSlotKey[] = isBusy
    ? []
    : form.workflowMode === 'baseline'
      ? completedBaselineSlots.length > 1
        ? completedBaselineSlots
        : []
      : completedAppSlots.length > 1
        ? completedAppSlots
        : [];

  const readyBatchSlots: WorkspaceSlotKey[] =
    form.workflowMode === 'baseline'
      ? completedBaselineSlots.filter((key) =>
          Boolean(docs[key].compileResult?.artifact_id),
        )
      : completedAppSlots.filter((key) =>
          Boolean(docs[key].compileResult?.artifact_id),
        );

  const readyBlueprintSlots: WorkspaceSlotKey[] =
    form.workflowMode === 'baseline'
      ? ALL_BASELINE_LANGUAGES.map(baselineSlotKey).filter(
          (key) => docs[key].blueprint.trim().length > 0,
        )
      : (['resume', 'cover_letter'] as const).filter(
          (key) => docs[key].blueprint.trim().length > 0,
        );

  const relevantBatchKeys: WorkspaceSlotKey[] =
    activeBatchSlots.length > 0 &&
    (form.workflowMode === 'baseline'
      ? activeBatchSlots.every(isBaselineSlot)
      : activeBatchSlots.every((key) => !isBaselineSlot(key)))
      ? activeBatchSlots
      : [];

  // Never leak another slot's StrategyResolution (e.g., FR showing under PT-BR)
  // during multi-slot batches while the active slot is still drafting.
  const activeSlotResolution: StrategyResolution | null =
    relevantBatchKeys.length > 1
      ? currentDoc.strategyResolution
      : currentDoc.strategyResolution ?? strategyResolution;

  const hasBlueprintOutput = currentDoc.blueprint.trim().length > 0;

  const batchProcessItems: ProcessItemSummary[] = relevantBatchKeys.map(
    (key) => ({
      key,
      label: getSlotDisplayLabel(key),
      documentType: getSlotDocumentType(key),
      status: docs[key].status,
      resolution: docs[key].strategyResolution,
      pageCount: docs[key].compileResult?.page_count ?? null,
      pageOverflow: Boolean(docs[key].compileResult?.page_overflow),
    }),
  );

  return (
    <div className="flex h-screen min-w-0 flex-col overflow-hidden bg-surface-base text-text-primary">
      <StudioHeader
        health={health}
        healthError={healthError}
        checkingHealth={checkingHealth}
        provider={provider}
        onProviderChange={handleProviderChange}
        providerDisabled={isBusy || isImportingImages}
        onRefreshHealth={() => void loadHealth()}
      />

      <div
        role="tablist"
        aria-label="Compact window pane switcher"
        className="grid shrink-0 grid-cols-2 gap-1.5 border-b border-border-subtle bg-surface-panel p-2 lg:hidden"
      >
        <button
          type="button"
          role="tab"
          aria-selected={compactPane === 'config'}
          onClick={() => setCompactPane('config')}
          className={`inline-flex cursor-pointer select-none items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
            compactPane === 'config'
              ? 'bg-accent text-white shadow-sm'
              : 'bg-surface-elevated text-text-secondary hover:text-text-primary'
          }`}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          Configure
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={compactPane === 'workspace'}
          onClick={() => setCompactPane('workspace')}
          className={`inline-flex cursor-pointer select-none items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
            compactPane === 'workspace'
              ? 'bg-accent text-white shadow-sm'
              : 'bg-surface-elevated text-text-secondary hover:text-text-primary'
          }`}
        >
          {isBusy ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <FileText className="h-3.5 w-3.5" />
          )}
          Workspace
          {currentDoc.compileResult?.artifact_id && !isBusy && (
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                compactPane === 'workspace' ? 'bg-white' : 'bg-emerald-500'
              }`}
            />
          )}
        </button>
      </div>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col lg:flex-row">
        <JobConfigSidebar
          form={form}
          isBusy={isBusy}
          isImportingImages={isImportingImages}
          className={compactPane === 'config' ? 'flex flex-1 lg:flex-none' : 'hidden lg:flex'}
          onChange={handleFormChange}
          onImportImages={(files) => void handleImportImages(files)}
          onImportLocalImagePaths={(paths) =>
            void handleImportLocalImagePaths(paths)
          }
          onRunFullPipeline={() => void handleRunFullPipeline()}
          onDraftBlueprint={() => void handleDraftBlueprint()}
          onCancel={handleCancel}
        />

        <main
          className={`min-h-0 min-w-0 flex-1 flex-col overflow-hidden ${
            compactPane === 'workspace' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-surface-panel px-3 py-2 sm:px-4">
            {isBusy ? (
              <div
                data-testid="workspace-processing-bar"
                className="flex w-full flex-wrap items-center justify-between gap-2"
              >
                <span
                  role="status"
                  className="inline-flex cursor-progress items-center gap-2 text-xs font-medium text-text-primary"
                >
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
                  {statusMessage ?? 'Processing document pipeline...'}
                </span>
                <button
                  type="button"
                  onClick={handleCancel}
                  className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-xs font-semibold text-red-500 transition-colors hover:bg-red-500/20"
                >
                  <Square className="h-3 w-3 fill-current" />
                  Abort
                </button>
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  {switcherSlots.length > 1 && (
                    <div
                      role="tablist"
                      aria-label="Active document workspace"
                      className="flex items-center gap-1 rounded-lg bg-surface-elevated p-1"
                    >
                      {switcherSlots.map((slotKey) => {
                        const slot = docs[slotKey];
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
                            key={slotKey}
                            type="button"
                            role="tab"
                            aria-selected={activeSlot === slotKey}
                            onClick={() => setActiveSlot(slotKey)}
                            className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                              activeSlot === slotKey
                                ? 'bg-accent text-white shadow-sm'
                                : 'text-text-secondary hover:text-text-primary'
                            }`}
                          >
                            {getSlotDisplayLabel(slotKey)}
                            {badge && (
                              <span
                                className={`rounded px-1.5 py-0.2 text-[10px] font-bold ${
                                  activeSlot === slotKey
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
                        isImportingImages ? 'cursor-progress' : 'cursor-default'
                      }`}
                    >
                      {isImportingImages && (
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
                        className="flex items-center gap-0.5 rounded-lg bg-surface-elevated p-0.5"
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
                        disabled={!currentDoc.latexCode.trim()}
                        onClick={() => void handleCompile()}
                        className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs font-medium text-text-primary transition-colors enabled:hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        <Hammer className="h-3.5 w-3.5" />
                        Recompile
                      </button>

                      {readyBatchSlots.length > 1 && (
                        <button
                          type="button"
                          onClick={() => void handleSaveBatch(readyBatchSlots)}
                          className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-semibold text-accent transition-colors enabled:hover:bg-accent/20 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          <Save className="h-3.5 w-3.5" />
                          {form.workflowMode === 'baseline'
                            ? `Save All (${readyBatchSlots.length})`
                            : 'Save Both'}
                        </button>
                      )}

                      <button
                        type="button"
                        disabled={!currentDoc.compileResult?.artifact_id}
                        onClick={() => void handleSaveActive()}
                        className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white transition-colors enabled:hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        <Save className="h-3.5 w-3.5" />
                        Save &amp; Publish
                      </button>
                    </>
                  )}
                </div>
              </>
            )}
          </div>

          {(activeSlotResolution || batchProcessItems.length > 1) && (
            <StrategyBanner
              resolution={activeSlotResolution}
              documentType={activeDocType}
              activeLabel={getSlotDisplayLabel(activeSlot)}
              processItems={batchProcessItems}
              isRunning={isBusy}
            />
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
                {getSlotDisplayLabel(activeSlot)} saved to MongoDB (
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
            hasBlueprintOutput ? (
              <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3 sm:p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-text-primary">
                      {activeDocType === 'cover_letter'
                        ? 'Stage 1 Cover Letter Blueprint'
                        : `Stage 1 Tagged Blueprint (${getSlotDisplayLabel(activeSlot)})`}
                    </h2>
                    <p className="text-xs text-text-muted">
                      {activeDocType === 'cover_letter'
                        ? 'Review or refine the planned narrative angle, employer hooks, and verified proof points before generating LaTeX.'
                        : 'Inspect or adjust `[TARGET MATCH]` and `[SECONDARY ENTRY]` selections before generating LaTeX.'}
                    </p>
                  </div>
                  {!isBusy && (
                    <div className="flex flex-wrap items-center gap-2">
                      {readyBlueprintSlots.length > 1 ? (
                        <>
                          <button
                            type="button"
                            onClick={() =>
                              void handleGenerateLatexFromBlueprint()
                            }
                            className="inline-flex shrink-0 cursor-pointer select-none items-center gap-1.5 rounded-lg border border-border-subtle bg-surface-elevated px-3 py-2 text-xs font-medium text-text-primary transition-colors enabled:hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            Generate LaTeX ({getSlotDisplayLabel(activeSlot)})
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void handleGenerateAllLatexFromBlueprints(
                                readyBlueprintSlots,
                              )
                            }
                            className="inline-flex shrink-0 cursor-pointer select-none items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-xs font-semibold text-white transition-colors enabled:hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            {form.workflowMode === 'baseline'
                              ? `Generate All LaTeX (${readyBlueprintSlots.length})`
                              : 'Generate Both LaTeX'}
                            <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() =>
                            void handleGenerateLatexFromBlueprint()
                          }
                          className="inline-flex shrink-0 cursor-pointer select-none items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-xs font-semibold text-white transition-colors enabled:hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          Generate LaTeX from Blueprint
                          <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  )}
                </div>

                <BlueprintViewer
                  value={currentDoc.blueprint}
                  readOnly={isBusy}
                  onChange={(nextValue) =>
                    updateDoc(activeSlot, (prev) => ({
                      ...prev,
                      blueprint: nextValue,
                    }))
                  }
                />
              </div>
            ) : isBusy ? (
              <div
                data-testid="blueprint-processing-state"
                className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
              >
                <Loader2 className="h-7 w-7 animate-spin text-accent" />
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-text-primary">
                    {statusMessage ?? `Preparing ${getSlotDisplayLabel(activeSlot)}...`}
                  </p>
                  <p className="text-xs text-text-muted">
                    The Stage 1 blueprint will appear here once the Reasoner completes.
                  </p>
                </div>
              </div>
            ) : (
              <div
                data-testid="blueprint-empty-state"
                className="flex flex-1 flex-col items-center justify-center gap-2.5 p-6 text-center text-text-muted"
              >
                <FileText className="h-9 w-9 opacity-35" />
                <p className="text-sm font-medium text-text-secondary">
                  Ready to draft a document
                </p>
                <p className="max-w-sm text-xs leading-relaxed">
                  Configure a job application or baseline CV on the left to run Stage 1
                  or the full pipeline.
                </p>
              </div>
            )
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
                        {getSlotDisplayLabel(activeSlot)} LaTeX Source (
                        {activeSlotLanguage.toUpperCase()} • CodeMirror 6)
                      </span>
                      <span className="text-[11px] text-text-muted">
                        Ctrl+Enter to recompile
                      </span>
                    </div>
                    <div className="min-h-0 flex-1">
                      <LatexEditor
                        value={currentDoc.latexCode}
                        onChange={(value) =>
                          updateDoc(activeSlot, (prev) => ({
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
                  updateDoc(activeSlot, (prev) => ({
                    ...prev,
                    fixFeedback: value,
                  }))
                }
                onRunFix={() => void handleFixWithAi()}
                onJumpToLine={(line) =>
                  updateDoc(activeSlot, (prev) => ({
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
