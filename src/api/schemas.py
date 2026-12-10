"""
Pydantic v2 request and response schemas for the FastAPI Document Studio API.
"""

from typing import Literal

from pydantic import BaseModel, Field

DocumentType = Literal["resume", "cover_letter"]
DocumentMode = Literal["resume", "cover_letter", "both"]
LLMProviderType = Literal["gemini", "ollama"]
ComponentHealthStatus = Literal["ok", "degraded", "error", "unconfigured"]
StrategyType = Literal[
    "targeted_resume",
    "networking_resume",
    "master_cv",
    "generalist_online_resume",
]
RequestedStrategyType = Literal[
    "auto",
    "targeted_resume",
    "networking_resume",
    "master_cv",
    "generalist_online_resume",
]
CulturalStandardType = Literal["anglo_saxon", "continental"]
ResolvedLanguageCode = Literal["en", "fr", "pt-br"]
CompanyType = Literal[
    "startup",
    "scaleup",
    "midsize",
    "multinational",
    "quant_ib",
    "consulting",
    "research_lab",
    "public_institution",
    "local_corporate",
    "unknown",
]
ProfilePhotoType = Literal["ProfilePhoto.jpg", "ProfilePhoto_light.jpg"]


class StrategyResolutionSchema(BaseModel):
    """Web-grounded resolution of resume strategy tier, language, and cultural standard."""

    strategy: StrategyType
    cultural_standard: CulturalStandardType
    resolved_language: ResolvedLanguageCode = "en"
    company_type: CompanyType = "unknown"
    origin_country: str = ""
    rationale: str
    company_summary: str = ""
    engineering_focus: str = ""
    sources: list[str] = Field(default_factory=list)
    corpus_precedent: str = ""


class ResolveStrategyRequest(BaseModel):
    """Input payload for resolving company strategy and cultural standard via web research."""

    company: str = "unknown-company"
    role: str = ""
    country: str = "unknown-country"
    language: str = Field(default="auto", min_length=2, max_length=16)
    job_description: str = ""
    strategy: RequestedStrategyType = "auto"
    provider: LLMProviderType | None = None


class DiagnosticSchema(BaseModel):
    """Single parsed pdflatex error or warning for editor line markers."""

    message: str
    line: int | None = None
    severity: str = "error"


class ComponentHealthSchema(BaseModel):
    """Live or configuration health status of an individual backend dependency."""

    id: str
    name: str
    status: ComponentHealthStatus
    detail: str
    required: bool = True


class HealthResponse(BaseModel):
    """Runtime readiness snapshot for the desktop client."""

    status: Literal["ok"] = "ok"
    probed: bool = False
    active_provider: LLMProviderType = "ollama"
    gemini_configured: bool = False
    gemini_model: str = "gemini-4-hydrogen"
    ollama_model: str = "qwen3.5:4b"
    ollama_num_threads: int = 4
    tesseract_available: bool = False
    reasoner_model: str
    coder_model: str
    reasoner_think: bool
    coder_think: bool
    ollama_num_ctx: int
    pdflatex_available: bool
    cloudinary_configured: bool
    github_deploy_configured: bool = False
    components: list[ComponentHealthSchema] = Field(default_factory=list)


class GenerateRequest(BaseModel):
    """Input payload for full pipeline execution or Stage 1 blueprint generation."""

    document_type: DocumentType = "resume"
    document_mode: DocumentMode | None = None
    language: str = Field(default="auto", min_length=2, max_length=16)
    languages: list[str] | None = None
    strategy: RequestedStrategyType = "auto"
    role: str | None = None
    company: str = "unknown-company"
    country: str = "unknown-country"
    profile_photo: ProfilePhotoType | None = None
    job_description: str = ""
    professional_id: str | None = None
    provider: LLMProviderType | None = None


class BlueprintResponse(BaseModel):
    """Output of Stage 1 (Reasoner) suitable for optional editing before Stage 2."""

    professional_id: str | None = None
    blueprint: str
    resolved_role: str
    job_description_used: str
    language: str
    strategy: StrategyType
    document_type: DocumentType
    strategy_resolution: StrategyResolutionSchema | None = None


class CompileLatexRequest(BaseModel):
    """Input payload for compiling raw or user-edited LaTeX locally."""

    latex_code: str = Field(..., min_length=1)
    document_type: DocumentType = "resume"
    language: str = Field(default="en", min_length=2, max_length=16)
    strategy: StrategyType = "targeted_resume"
    role: str = "role"
    company: str = "unknown-company"
    country: str = "unknown-country"


class CompileResponse(BaseModel):
    """Structured outcome of local pdflatex compilation."""

    artifact_id: str | None = None
    success: bool
    pdf_path: str
    tex_path: str
    sanitized_latex: str
    log_output: str
    diagnostics: list[DiagnosticSchema]
    page_count: int | None = None
    page_overflow: bool = False


class GenerateLatexRequest(BaseModel):
    """Input payload for Stage 2 LaTeX generation from an approved blueprint."""

    blueprint: str = Field(..., min_length=1)
    document_type: DocumentType = "resume"
    language: str = Field(default="en", min_length=2, max_length=16)
    strategy: StrategyType = "targeted_resume"
    role: str = "role"
    company: str = "unknown-company"
    country: str = "unknown-country"
    profile_photo: ProfilePhotoType | None = None
    cultural_standard: CulturalStandardType | None = None
    compile_pdf: bool = True
    provider: LLMProviderType | None = None


class FixLatexRequest(BaseModel):
    """Input payload for repairing LaTeX compile errors or page overflows via AI."""

    latex_code: str = Field(..., min_length=1)
    error_feedback: str = Field(..., min_length=1)
    document_type: DocumentType = "resume"
    language: str = Field(default="en", min_length=2, max_length=16)
    strategy: StrategyType = "targeted_resume"
    role: str = "role"
    company: str = "unknown-company"
    country: str = "unknown-country"
    profile_photo: ProfilePhotoType | None = None
    cultural_standard: CulturalStandardType | None = None
    page_count: int | None = None
    compile_pdf: bool = True
    provider: LLMProviderType | None = None


class LatexGenerationResponse(BaseModel):
    """Response carrying generated/repaired LaTeX and optional compilation metadata."""

    latex_code: str
    compile_result: CompileResponse | None = None


class SaveDocumentRequest(BaseModel):
    """Input payload for persisting an approved PDF to Cloudinary and MongoDB."""

    professional_id: str | None = None
    document_type: DocumentType = "resume"
    language: str = Field(default="en", min_length=2, max_length=16)
    strategy: StrategyType = "targeted_resume"
    role: str = "role"
    company: str = "unknown-company"
    country: str = "unknown-country"
    blueprint: str = ""
    latex_code: str = Field(..., min_length=1)
    artifact_id: str = Field(..., min_length=1)
    upload_to_cloudinary: bool = True
    trigger_portfolio_deploy: bool = True


class SaveDocumentResponse(BaseModel):
    """Persistence confirmation returned after saving a finalized document."""

    record_id: str
    pdf_url: str
    uploaded_to_cloudinary: bool
    portfolio_deploy_triggered: bool = False


class ExtractJdImageRequest(BaseModel):
    """Base64 screenshots and/or validated local image paths for hybrid vision/OCR extraction."""

    images: list[str] = Field(default_factory=list, max_length=5)
    local_paths: list[str] = Field(default_factory=list, max_length=5)
    provider: LLMProviderType | None = None


class ExtractJdImageResponse(BaseModel):
    """Transcribed application context and optional detected posting fields."""

    job_description: str
    role: str = ""
    company: str = ""
    country: str = ""
    content_type: str = "job_posting"
