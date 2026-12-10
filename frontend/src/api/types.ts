export type DocumentType = 'resume' | 'cover_letter';
export type DocumentMode = 'resume' | 'cover_letter' | 'both';
export type LLMProvider = 'gemini' | 'ollama';
export type ComponentHealthStatus = 'ok' | 'degraded' | 'error' | 'unconfigured';

export interface ComponentHealth {
  id: string;
  name: string;
  status: ComponentHealthStatus;
  detail: string;
  required: boolean;
}

export type StrategyType =
  | 'targeted_resume'
  | 'networking_resume'
  | 'master_cv'
  | 'generalist_online_resume';

export type RequestedStrategyType = 'auto' | StrategyType;
export type CulturalStandard = 'anglo_saxon' | 'continental';
export type LanguageCode = 'en' | 'fr' | 'pt-br';
export type RequestedLanguageCode = 'auto' | LanguageCode;
export type CompanyType =
  | 'startup'
  | 'scaleup'
  | 'midsize'
  | 'multinational'
  | 'quant_ib'
  | 'consulting'
  | 'research_lab'
  | 'public_institution'
  | 'local_corporate'
  | 'unknown';
export type ProfilePhotoType = 'ProfilePhoto.jpg' | 'ProfilePhoto_light.jpg';

export interface LatexDiagnostic {
  message: string;
  line: number | null;
  severity: 'error' | 'warning' | string;
}

export interface HealthResponse {
  status: 'ok';
  probed?: boolean;
  active_provider?: LLMProvider;
  gemini_configured?: boolean;
  gemini_model?: string;
  ollama_model?: string;
  ollama_num_threads?: number;
  tesseract_available?: boolean;
  reasoner_model: string;
  coder_model: string;
  reasoner_think: boolean;
  coder_think: boolean;
  ollama_num_ctx: number;
  pdflatex_available: boolean;
  cloudinary_configured: boolean;
  github_deploy_configured: boolean;
  components?: ComponentHealth[];
}

export interface StrategyResolution {
  strategy: StrategyType;
  cultural_standard: CulturalStandard;
  resolved_language: LanguageCode;
  company_type: CompanyType;
  origin_country: string;
  rationale: string;
  company_summary: string;
  engineering_focus: string;
  sources: string[];
  corpus_precedent: string;
}

export interface ResolveStrategyRequest {
  company: string;
  role: string;
  country: string;
  job_description?: string;
  strategy?: RequestedStrategyType;
  language?: RequestedLanguageCode;
  provider?: LLMProvider;
}

export interface GenerateRequest {
  document_type?: DocumentType;
  document_mode?: DocumentMode;
  language: RequestedLanguageCode;
  languages?: LanguageCode[];
  strategy: RequestedStrategyType;
  role?: string | null;
  company: string;
  country: string;
  profile_photo?: ProfilePhotoType | null;
  job_description: string;
  professional_id?: string | null;
  provider?: LLMProvider;
}

export interface BlueprintResponse {
  professional_id: string | null;
  blueprint: string;
  resolved_role: string;
  job_description_used: string;
  language: LanguageCode;
  strategy: StrategyType;
  document_type: DocumentType;
  strategy_resolution?: StrategyResolution | null;
}

export interface CompileLatexRequest {
  latex_code: string;
  document_type: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role: string;
  company: string;
  country: string;
}

export interface CompileResponse {
  artifact_id: string | null;
  success: boolean;
  pdf_path: string;
  tex_path: string;
  sanitized_latex: string;
  log_output: string;
  diagnostics: LatexDiagnostic[];
  page_count: number | null;
  page_overflow: boolean;
}

export interface GenerateLatexRequest {
  blueprint: string;
  document_type: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role: string;
  company: string;
  country: string;
  profile_photo?: ProfilePhotoType | null;
  cultural_standard?: CulturalStandard | null;
  compile_pdf: boolean;
  provider?: LLMProvider;
}

export interface FixLatexRequest {
  latex_code: string;
  error_feedback: string;
  document_type: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role: string;
  company: string;
  country: string;
  profile_photo?: ProfilePhotoType | null;
  cultural_standard?: CulturalStandard | null;
  page_count: number | null;
  compile_pdf: boolean;
  provider?: LLMProvider;
}

export interface LatexGenerationResponse {
  latex_code: string;
  compile_result: CompileResponse | null;
}

export interface SaveDocumentRequest {
  professional_id?: string | null;
  document_type: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role: string;
  company: string;
  country: string;
  blueprint: string;
  latex_code: string;
  artifact_id: string;
  upload_to_cloudinary: boolean;
  trigger_portfolio_deploy: boolean;
}

export interface SaveDocumentResponse {
  record_id: string;
  pdf_url: string;
  uploaded_to_cloudinary: boolean;
  portfolio_deploy_triggered: boolean;
}

export interface ExtractJdImageRequest {
  images?: string[];
  local_paths?: string[];
  provider?: LLMProvider;
}

export interface ExtractJdImageResponse {
  job_description: string;
  role: string;
  company: string;
  country: string;
  content_type?: string;
}

export interface PipelineStatusEvent {
  stage: 'strategy' | 'reasoner' | 'coder' | 'compiler' | string;
  message: string;
  document_type?: DocumentType;
  language?: LanguageCode;
}

export interface StreamCompiledPayload extends CompileResponse {
  document_type?: DocumentType;
  language?: LanguageCode;
}

export type StreamEvent =
  | { event: 'status'; data: PipelineStatusEvent }
  | { event: 'strategy'; data: StrategyResolution }
  | { event: 'blueprint'; data: BlueprintResponse }
  | {
      event: 'latex';
      data: {
        document_type?: DocumentType;
        language?: LanguageCode;
        latex_code: string;
      };
    }
  | { event: 'compiled'; data: StreamCompiledPayload }
  | {
      event: 'done';
      data: {
        success: boolean;
        document_types?: DocumentType[];
        languages?: LanguageCode[];
      };
    }
  | { event: 'error'; data: { message: string } };
