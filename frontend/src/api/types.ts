export type DocumentType = 'resume' | 'cover_letter';

export type StrategyType =
  | 'targeted_resume'
  | 'networking_resume'
  | 'master_cv'
  | 'generalist_online_resume';

export type LanguageCode = 'en' | 'fr' | 'pt-br';

export type ProfilePhotoType = 'ProfilePhoto.jpg' | 'ProfilePhoto_light.jpg';

export interface LatexDiagnostic {
  message: string;
  line: number | null;
  severity: 'error' | 'warning' | string;
}

export interface HealthResponse {
  status: 'ok';
  reasoner_model: string;
  coder_model: string;
  reasoner_think: boolean;
  coder_think: boolean;
  ollama_num_ctx: number;
  pdflatex_available: boolean;
  cloudinary_configured: boolean;
  github_deploy_configured: boolean;
}

export interface GenerateRequest {
  document_type: DocumentType;
  language: LanguageCode;
  strategy: StrategyType;
  role?: string | null;
  company: string;
  country: string;
  profile_photo?: ProfilePhotoType | null;
  job_description: string;
  professional_id?: string | null;
}

export interface BlueprintResponse {
  professional_id: string | null;
  blueprint: string;
  resolved_role: string;
  job_description_used: string;
  language: string;
  strategy: StrategyType;
  document_type: DocumentType;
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
  compile_pdf: boolean;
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
  page_count: number | null;
  compile_pdf: boolean;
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

export interface PipelineStatusEvent {
  stage: 'reasoner' | 'coder' | 'compiler' | string;
  message: string;
}

export type StreamEvent =
  | { event: 'status'; data: PipelineStatusEvent }
  | { event: 'blueprint'; data: BlueprintResponse }
  | { event: 'latex'; data: { latex_code: string } }
  | { event: 'compiled'; data: CompileResponse }
  | { event: 'done'; data: { success: boolean } }
  | { event: 'error'; data: { message: string } };
