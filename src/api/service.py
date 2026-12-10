"""
Application service orchestrating the Document Studio API endpoints and SSE stream.
"""

import datetime
import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.api.pipeline_helpers import (
    StageModels,
    StreamContext,
    StreamProgress,
    build_job_description,
    build_stream_context,
    format_sse_event,
    format_verified_header_block,
    load_historical_corpus,
    prepare_llm_candidate_data,
    resolve_photo_for_document,
    resolve_photo_for_standard,
    resolve_role,
    resolve_target_documents,
    resolve_target_languages,
    stream_with_keepalive,
    to_strategy_schema,
)
from src.api.schemas import (
    BlueprintResponse,
    CompileLatexRequest,
    CompileResponse,
    ComponentHealthSchema,
    DiagnosticSchema,
    DocumentType,
    ExtractJdImageRequest,
    ExtractJdImageResponse,
    FixLatexRequest,
    GenerateLatexRequest,
    GenerateRequest,
    HealthResponse,
    LatexGenerationResponse,
    ResolveStrategyRequest,
    SaveDocumentRequest,
    SaveDocumentResponse,
    StrategyResolutionSchema,
)
from src.config import Config, LLMProviderName
from src.db.client import DatabaseClient
from src.utils.cloudinary_client import CloudinaryClient
from src.utils.company_research import (
    CompanyResearchClient,
    StrategyResolution,
    format_strategy_context_block,
)
from src.utils.data_sanitizer import sanitize_professional_data
from src.utils.document_corpus import (
    CorpusQuery,
    build_exemplar_block,
    calibrate_resolution_with_corpus,
)
from src.utils.gemini_research import GeminiCompanyResearcher
from src.utils.github_deploy import GitHubDeployClient
from src.utils.health_probes import run_health_probes
from src.utils.jd_image_extractor import (
    JobDescriptionImageExtractor,
    is_tesseract_available,
)
from src.utils.pdf_compiler import CompileResult, PDFCompiler
from src.utils.pii_shield import PIIShield

logger = logging.getLogger(__name__)


class ProfessionalNotFoundError(LookupError):
    """Raised when no matching professional document exists in MongoDB."""


class ArtifactNotFoundError(LookupError):
    """Raised when an unknown or missing compiled PDF artifact ID is requested."""


@dataclass(frozen=True)
class _StudioIntegrations:
    """Bundled external service clients injected into DocumentStudioService."""

    cloudinary: CloudinaryClient
    github_deploy: GitHubDeployClient
    company_research: CompanyResearchClient
    gemini_research: GeminiCompanyResearcher | None
    jd_image_extractor: JobDescriptionImageExtractor


class DocumentStudioService:
    """
    Coordinates MongoDB retrieval, two-stage LLM generation, LaTeX compilation,
    artifact tracking, and Cloudinary/MongoDB persistence for the FastAPI backend.
    """

    def __init__(
        self,
        *,
        db_factory: Callable[[], DatabaseClient] | None = None,
        reasoner_factory: Callable[[], ReasonerAgent] | None = None,
        coder_factory: Callable[[], CoderAgent] | None = None,
        compiler: PDFCompiler | None = None,
        cloudinary_client: CloudinaryClient | None = None,
        github_deploy_client: GitHubDeployClient | None = None,
        company_research_client: CompanyResearchClient | None = None,
        gemini_research_client: GeminiCompanyResearcher | None = None,
        jd_image_extractor: JobDescriptionImageExtractor | None = None,
    ):
        resolved_company_research = (
            company_research_client
            if company_research_client is not None
            else CompanyResearchClient()
        )
        resolved_gemini_research = (
            gemini_research_client
            if gemini_research_client is not None
            else (
                GeminiCompanyResearcher(fallback_client=resolved_company_research)
                if company_research_client is None
                else None
            )
        )
        self._integrations = _StudioIntegrations(
            cloudinary=(
                cloudinary_client
                if cloudinary_client is not None
                else CloudinaryClient()
            ),
            github_deploy=(
                github_deploy_client
                if github_deploy_client is not None
                else GitHubDeployClient()
            ),
            company_research=resolved_company_research,
            gemini_research=resolved_gemini_research,
            jd_image_extractor=(
                jd_image_extractor
                if jd_image_extractor is not None
                else JobDescriptionImageExtractor()
            ),
        )
        self._db_factory = db_factory if db_factory is not None else self._default_db
        self._reasoner_factory = reasoner_factory
        self._coder_factory = coder_factory
        self._compiler = (
            compiler
            if compiler is not None
            else PDFCompiler(asset_hydrator=self._hydrate_latex_assets)
        )
        self._artifacts: dict[str, str] = {}

    def _hydrate_latex_assets(
        self, filenames: Sequence[str], target_dir: str
    ) -> dict[str, str]:
        if not self._integrations.cloudinary.is_configured():
            return {}
        return self._integrations.cloudinary.sync_latex_assets(
            target_dir, filenames=filenames
        )

    def _create_reasoner(self, provider: LLMProviderName) -> ReasonerAgent:
        if self._reasoner_factory is not None:
            return self._reasoner_factory()
        return ReasonerAgent(provider=provider)

    def _create_coder(self, provider: LLMProviderName) -> CoderAgent:
        if self._coder_factory is not None:
            return self._coder_factory()
        return CoderAgent(provider=provider)

    def _load_stage2_context(
        self,
        provider: LLMProviderName,
        strategy: str,
        language: str,
        document_type: DocumentType,
    ) -> tuple[PIIShield, str]:
        """Load sanitized candidate data once to build Stage 2 PII shield + verified header."""
        try:
            raw_data = self._db_factory().get_professional_data()
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.debug("Skipping DB Stage 2 header lookup: %s", exc)
            return (PIIShield(), "")
        if not raw_data:
            return (PIIShield(), "")
        sanitized = sanitize_professional_data(
            raw_data, strategy, target_language=language
        )
        shield = self._build_pii_shield(provider, sanitized)
        header_block = format_verified_header_block(
            sanitized, strategy, language, document_type=document_type
        )
        return (shield, header_block)

    def _build_pii_shield(
        self,
        provider: LLMProviderName,
        professional_data: dict[str, Any] | None = None,
    ) -> PIIShield:
        if provider != "gemini":
            return PIIShield()
        data = professional_data
        if data is None:
            try:
                data = self._db_factory().get_professional_data()
            except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                logger.debug("Skipping DB PII shield lookup: %s", exc)
                data = None
        return PIIShield.from_professional_data(data)

    def _resolve_company_strategy(
        self,
        *,
        provider: LLMProviderName,
        company: str,
        role: str,
        country: str,
        job_description: str,
        requested_strategy: str,
        language: str,
    ) -> StrategyResolution:
        gemini_research = self._integrations.gemini_research
        if provider == "gemini" and gemini_research is not None:
            return gemini_research.resolve_strategy(
                company=company,
                role=role,
                country=country,
                job_description=job_description,
                requested_strategy=requested_strategy,
                language=language,
            )
        return self._integrations.company_research.resolve_strategy(
            company=company,
            role=role,
            country=country,
            job_description=job_description,
            requested_strategy=requested_strategy,
            language=language,
        )

    def _default_db(self) -> DatabaseClient:
        cleanup = (
            self._integrations.cloudinary.delete_document_by_url
            if self._integrations.cloudinary.is_configured()
            else None
        )
        return DatabaseClient(cloudinary_cleanup=cleanup)

    def _register_artifact(self, pdf_path: str) -> str | None:
        if not pdf_path or not os.path.exists(pdf_path):
            return None
        artifact_id = uuid.uuid4().hex
        self._artifacts[artifact_id] = os.path.abspath(pdf_path)
        return artifact_id

    def _to_compile_response(self, result: CompileResult) -> CompileResponse:
        artifact_id = self._register_artifact(result.pdf_path)
        return CompileResponse(
            artifact_id=artifact_id,
            success=result.success,
            pdf_path=result.pdf_path,
            tex_path=result.tex_path,
            sanitized_latex=result.sanitized_latex,
            log_output=result.log_output,
            diagnostics=[
                DiagnosticSchema(
                    message=diag.message,
                    line=diag.line,
                    severity=diag.severity,
                )
                for diag in result.diagnostics
            ],
            page_count=result.page_count,
            page_overflow=result.page_overflow,
        )

    def get_health(self, *, live_probe: bool = False) -> HealthResponse:
        """Return runtime status and per-component live or static diagnostics."""
        active_provider = Config.resolve_provider(None)
        probe_results = run_health_probes(
            cloudinary_client=self._integrations.cloudinary,
            github_deploy=self._integrations.github_deploy,
            live_probe=live_probe,
        )
        return HealthResponse(
            status="ok",
            probed=live_probe,
            active_provider=active_provider,
            gemini_configured=Config.is_gemini_configured(),
            gemini_model=Config.GEMINI_REASONER_MODEL,
            ollama_model=Config.REASONER_MODEL,
            ollama_num_threads=Config.OLLAMA_NUM_THREADS,
            tesseract_available=is_tesseract_available(),
            reasoner_model=Config.get_stage_model(active_provider, "reasoner"),
            coder_model=Config.get_stage_model(active_provider, "coder"),
            reasoner_think=Config.REASONER_THINK,
            coder_think=Config.CODER_THINK,
            ollama_num_ctx=Config.OLLAMA_NUM_CTX,
            pdflatex_available=shutil.which("pdflatex") is not None,
            cloudinary_configured=self._integrations.cloudinary.is_configured(),
            github_deploy_configured=self._integrations.github_deploy.is_configured(),
            components=[
                ComponentHealthSchema(
                    id=item.component_id,
                    name=item.name,
                    status=item.status,
                    detail=item.detail,
                    required=item.required,
                )
                for item in probe_results
            ],
        )

    def get_artifact_pdf_path(self, artifact_id: str) -> str:
        """Resolve an opaque artifact ID to its verified compiled PDF path."""
        pdf_path = self._artifacts.get(artifact_id)
        if not pdf_path or not os.path.exists(pdf_path):
            raise ArtifactNotFoundError(f"Compiled PDF artifact not found: {artifact_id}")
        return pdf_path

    def extract_jd_from_images(
        self, req: ExtractJdImageRequest
    ) -> ExtractJdImageResponse:
        """Extract application context from images via Gemini Vision or local Tesseract OCR."""
        extracted = self._integrations.jd_image_extractor.extract_from_inputs(
            encoded_images=req.images,
            local_paths=req.local_paths,
            provider=req.provider,
        )
        return ExtractJdImageResponse(
            job_description=extracted.job_description,
            role=extracted.role,
            company=extracted.company,
            country=extracted.country,
            content_type=extracted.content_type,
        )

    def resolve_strategy(
        self, req: ResolveStrategyRequest
    ) -> StrategyResolutionSchema:
        """Resolve strategy tier, language, and standard via web research + corpus calibration."""
        active_provider = Config.resolve_provider(req.provider)
        resolution = self._resolve_company_strategy(
            provider=active_provider,
            company=req.company,
            role=req.role,
            country=req.country,
            job_description=req.job_description,
            requested_strategy=req.strategy,
            language=req.language,
        )
        corpus = load_historical_corpus(self._db_factory())
        calibrated = calibrate_resolution_with_corpus(
            resolution,
            CorpusQuery(
                company=req.company,
                role=req.role,
                country=req.country,
                job_description=req.job_description,
                requested_language=req.language,
            ),
            corpus,
        )
        return to_strategy_schema(calibrated)

    def run_stage1_blueprint(
        self,
        req: GenerateRequest,
        *,
        keep_alive: float | str | None = 0,
    ) -> BlueprintResponse:
        """Fetch MongoDB data, run web research + corpus calibration, and run Stage 1."""
        active_provider = Config.resolve_provider(req.provider)
        db_client = self._db_factory()
        professional_data = db_client.get_professional_data(req.professional_id)
        if not professional_data:
            raise ProfessionalNotFoundError(
                "No professional data found in MongoDB."
            )

        raw_resolution = self._resolve_company_strategy(
            provider=active_provider,
            company=req.company,
            role=req.role or "",
            country=req.country,
            job_description=req.job_description,
            requested_strategy=req.strategy,
            language=req.language,
        )
        raw_prof_id = professional_data.get("_id")
        corpus = load_historical_corpus(db_client, raw_prof_id)
        query = CorpusQuery(
            company=req.company,
            role=req.role or "",
            country=req.country,
            job_description=req.job_description,
            requested_language=req.language,
        )
        resolution = calibrate_resolution_with_corpus(raw_resolution, query, corpus)
        active_strategy = resolution.strategy
        active_language = resolution.resolved_language
        resolved_role = resolve_role(req.role, active_strategy)
        target_doc: DocumentType = (
            "cover_letter" if req.document_mode == "cover_letter" else req.document_type
        )
        strategy_context = format_strategy_context_block(
            resolution, document_type=target_doc
        )
        exemplar_block = build_exemplar_block(
            target_doc, active_language, query, corpus
        )
        job_description = build_job_description(
            resolved_role,
            req.company,
            req.country,
            req.job_description,
            strategy_context=(
                f"{strategy_context}\n\n{exemplar_block}"
                if exemplar_block
                else strategy_context
            ),
        )
        sanitized = sanitize_professional_data(
            professional_data, active_strategy, target_language=active_language
        )
        shield = self._build_pii_shield(active_provider, sanitized)
        llm_candidate = prepare_llm_candidate_data(
            sanitized, active_strategy, target_doc
        )

        reasoner = self._create_reasoner(active_provider)
        raw_blueprint = reasoner.analyze_and_filter(
            job_description=shield.mask_text(job_description),
            professional_data=shield.mask_data(llm_candidate),
            strategy=active_strategy,
            document_type=target_doc,
            target_language=active_language,
            keep_alive=keep_alive,
        )
        blueprint = shield.restore_text(raw_blueprint)

        return BlueprintResponse(
            professional_id=str(raw_prof_id) if raw_prof_id is not None else None,
            blueprint=blueprint,
            resolved_role=resolved_role,
            job_description_used=job_description,
            language=active_language,
            strategy=active_strategy,
            document_type=target_doc,
            strategy_resolution=to_strategy_schema(resolution),
        )

    def compile_latex(self, req: CompileLatexRequest) -> CompileResponse:
        """Compile raw or edited LaTeX code locally and register the PDF artifact."""
        result = self._compiler.compile_detailed(
            latex_code=req.latex_code,
            document_type=req.document_type,
            language=req.language,
            role=req.role,
            company=req.company,
            country=req.country,
            strategy=req.strategy,
        )
        return self._to_compile_response(result)

    def _generate_cleaned_stage2_latex(self, req: GenerateLatexRequest) -> str:
        """Run Stage 2 Coder with verified header metadata and return sanitized LaTeX."""
        active_provider = Config.resolve_provider(req.provider)
        shield, header_block = self._load_stage2_context(
            active_provider, req.strategy, req.language, req.document_type
        )
        coder = self._create_coder(active_provider)
        resolved_photo = resolve_photo_for_standard(
            req.document_type, req.cultural_standard, req.profile_photo
        )
        coder_input = (
            f"{header_block}\n\n{req.blueprint}" if header_block else req.blueprint
        )
        raw_latex = coder.generate_latex(
            filtered_content=shield.mask_text(coder_input),
            document_type=req.document_type,
            strategy=req.strategy,
            profile_photo_filename=resolved_photo,
            target_language=req.language,
            keep_alive=0,
        )
        restored_latex = shield.restore_text(raw_latex)
        return self._compiler.strip_latex_metadata(
            self._compiler.clean_latex_code(restored_latex)
        )

    def _compile_stage2_request(
        self, req: GenerateLatexRequest, cleaned_latex: str
    ) -> CompileResponse:
        return self.compile_latex(
            CompileLatexRequest(
                latex_code=cleaned_latex,
                document_type=req.document_type,
                language=req.language,
                strategy=req.strategy,
                role=req.role,
                company=req.company,
                country=req.country,
            )
        )

    def run_stage2_latex(
        self, req: GenerateLatexRequest
    ) -> LatexGenerationResponse:
        """Run Stage 2 (Coder) from a blueprint and optionally compile to PDF."""
        cleaned_latex = self._generate_cleaned_stage2_latex(req)
        compile_response: CompileResponse | None = None
        if req.compile_pdf:
            compile_response = self._compile_stage2_request(req, cleaned_latex)
            cleaned_latex = compile_response.sanitized_latex
        return LatexGenerationResponse(
            latex_code=cleaned_latex,
            compile_result=compile_response,
        )

    def _iter_stage2_latex_events(
        self, req: GenerateLatexRequest
    ) -> Iterator[str]:
        doc_label = "Resume" if req.document_type == "resume" else "Cover Letter"
        lang_tag = req.language.upper()
        try:
            yield format_sse_event(
                "status",
                {
                    "stage": "coder",
                    "document_type": req.document_type,
                    "language": req.language,
                    "message": f"Generating LaTeX for {doc_label} ({lang_tag})...",
                },
            )
            cleaned_latex = self._generate_cleaned_stage2_latex(req)
            yield format_sse_event(
                "latex",
                {
                    "document_type": req.document_type,
                    "language": req.language,
                    "latex_code": cleaned_latex,
                },
            )

            all_succeeded = True
            if req.compile_pdf:
                yield format_sse_event(
                    "status",
                    {
                        "stage": "compiler",
                        "document_type": req.document_type,
                        "language": req.language,
                        "message": f"Compiling {doc_label} ({lang_tag}) PDF with pdflatex...",
                    },
                )
                compile_response = self._compile_stage2_request(req, cleaned_latex)
                all_succeeded = compile_response.success
                compiled_payload = compile_response.model_dump()
                compiled_payload["document_type"] = req.document_type
                compiled_payload["language"] = req.language
                yield format_sse_event("compiled", compiled_payload)

            yield format_sse_event(
                "done",
                {
                    "success": all_succeeded,
                    "document_types": [req.document_type],
                    "languages": [req.language],
                },
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("Stage 2 LaTeX stream failed")
            yield format_sse_event(
                "error", {"message": f"{type(exc).__name__}: {exc}"}
            )

    def stream_stage2_latex(self, req: GenerateLatexRequest) -> Iterator[str]:
        """Stream Stage 2 Coder + pdflatex progress with SSE keepalive heartbeats."""
        return stream_with_keepalive(self._iter_stage2_latex_events(req))

    def fix_latex(self, req: FixLatexRequest) -> LatexGenerationResponse:
        """Ask the Coder to repair LaTeX errors or page overflow and recompile."""
        active_provider = Config.resolve_provider(req.provider)
        shield = self._build_pii_shield(active_provider)
        coder = self._create_coder(active_provider)
        resolved_photo = resolve_photo_for_standard(
            req.document_type, req.cultural_standard, req.profile_photo
        )
        repaired_raw = coder.fix_latex(
            broken_latex=shield.mask_text(req.latex_code),
            error_feedback=shield.mask_text(req.error_feedback),
            document_type=req.document_type,
            strategy=req.strategy,
            profile_photo_filename=resolved_photo,
            target_language=req.language,
            page_count=req.page_count,
            keep_alive=0,
        )
        restored_latex = shield.restore_text(repaired_raw)
        cleaned_latex = self._compiler.strip_latex_metadata(
            self._compiler.clean_latex_code(restored_latex)
        )

        compile_response: CompileResponse | None = None
        if req.compile_pdf:
            compile_response = self.compile_latex(
                CompileLatexRequest(
                    latex_code=cleaned_latex,
                    document_type=req.document_type,
                    language=req.language,
                    strategy=req.strategy,
                    role=req.role,
                    company=req.company,
                    country=req.country,
                )
            )
            cleaned_latex = compile_response.sanitized_latex

        return LatexGenerationResponse(
            latex_code=cleaned_latex,
            compile_result=compile_response,
        )

    def _stream_single_document(
        self,
        ctx: StreamContext,
        models: StageModels,
        progress: StreamProgress,
        doc_type: DocumentType,
        *,
        is_last_doc: bool,
    ) -> Iterator[str]:
        doc_label = "Resume" if doc_type == "resume" else "Cover Letter"
        active_strategy = ctx.resolution.strategy
        active_language = ctx.resolution.resolved_language
        strategy_schema = to_strategy_schema(ctx.resolution)
        strategy_context = format_strategy_context_block(
            ctx.resolution, document_type=doc_type
        )

        lang_tag = active_language.upper()
        yield format_sse_event(
            "status",
            {
                "stage": "reasoner",
                "document_type": doc_type,
                "language": active_language,
                "message": f"Running Reasoner for {doc_label} ({lang_tag})...",
            },
        )
        exemplar_block = build_exemplar_block(
            doc_type,
            active_language,
            CorpusQuery(
                company=ctx.req.company,
                role=ctx.resolved_role,
                country=ctx.req.country,
                job_description=ctx.req.job_description,
                requested_language=ctx.req.language,
            ),
            ctx.corpus,
        )
        doc_strategy_sections = [strategy_context]
        if exemplar_block:
            doc_strategy_sections.append(exemplar_block)
        doc_jd = build_job_description(
            ctx.resolved_role,
            ctx.req.company,
            ctx.req.country,
            ctx.req.job_description,
            strategy_context="\n\n".join(doc_strategy_sections),
        )
        if doc_type == "cover_letter" and progress.resume_blueprint:
            doc_jd = (
                f"{doc_jd}\n\n"
                "Reference Resume Blueprint (do NOT copy its resume structure — use "
                "strictly to keep project names, dates, and metrics consistent in "
                "your Cover Letter narrative):\n"
                f"{progress.resume_blueprint}"
            )

        shield = ctx.candidate.pii_shield
        llm_candidate = prepare_llm_candidate_data(
            ctx.candidate.sanitized, active_strategy, doc_type
        )
        raw_blueprint = models.reasoner.analyze_and_filter(
            job_description=shield.mask_text(doc_jd),
            professional_data=shield.mask_data(llm_candidate),
            strategy=active_strategy,
            document_type=doc_type,
            target_language=active_language,
            keep_alive=models.warm_keep_alive,
        )
        blueprint = shield.restore_text(raw_blueprint)
        if doc_type == "resume":
            progress.resume_blueprint = blueprint

        blueprint_payload = BlueprintResponse(
            professional_id=ctx.candidate.prof_id,
            blueprint=blueprint,
            resolved_role=ctx.resolved_role,
            job_description_used=doc_jd,
            language=active_language,
            strategy=active_strategy,
            document_type=doc_type,
            strategy_resolution=strategy_schema,
        )
        yield format_sse_event("blueprint", blueprint_payload.model_dump())

        yield format_sse_event(
            "status",
            {
                "stage": "coder",
                "document_type": doc_type,
                "language": active_language,
                "message": f"Generating LaTeX for {doc_label} ({lang_tag})...",
            },
        )
        coder_keep_alive: float | str = 0 if is_last_doc else models.warm_keep_alive
        photo_for_doc = resolve_photo_for_document(
            doc_type, ctx.resolution, ctx.req.profile_photo
        )
        header_block = format_verified_header_block(
            ctx.candidate.sanitized,
            active_strategy,
            active_language,
            document_type=doc_type,
        )
        coder_sections = [strategy_context]
        if header_block:
            coder_sections.append(header_block)
        if doc_type == "cover_letter" and exemplar_block:
            coder_sections.append(exemplar_block)
        coder_sections.append(blueprint)
        raw_latex = models.coder.generate_latex(
            filtered_content=shield.mask_text("\n\n".join(coder_sections)),
            document_type=doc_type,
            strategy=active_strategy,
            profile_photo_filename=photo_for_doc,
            target_language=active_language,
            keep_alive=coder_keep_alive,
        )
        restored_latex = shield.restore_text(raw_latex)
        cleaned_latex = self._compiler.strip_latex_metadata(
            self._compiler.clean_latex_code(restored_latex)
        )
        yield format_sse_event(
            "latex",
            {
                "document_type": doc_type,
                "language": active_language,
                "latex_code": cleaned_latex,
            },
        )

        yield format_sse_event(
            "status",
            {
                "stage": "compiler",
                "document_type": doc_type,
                "language": active_language,
                "message": f"Compiling {doc_label} ({lang_tag}) PDF with pdflatex...",
            },
        )
        compile_response = self.compile_latex(
            CompileLatexRequest(
                latex_code=cleaned_latex,
                document_type=doc_type,
                language=active_language,
                strategy=active_strategy,
                role=ctx.resolved_role,
                company=ctx.req.company,
                country=ctx.req.country,
            )
        )
        progress.all_succeeded = progress.all_succeeded and compile_response.success
        compiled_payload = compile_response.model_dump()
        compiled_payload["document_type"] = doc_type
        compiled_payload["language"] = active_language
        yield format_sse_event("compiled", compiled_payload)

    def _iter_full_pipeline_events(self, req: GenerateRequest) -> Iterator[str]:
        try:
            active_provider = Config.resolve_provider(req.provider)
            yield format_sse_event(
                "status",
                {
                    "stage": "strategy",
                    "message": "Researching company profile and determining strategy...",
                },
            )
            raw_resolution = self._resolve_company_strategy(
                provider=active_provider,
                company=req.company,
                role=req.role or "",
                country=req.country,
                job_description=req.job_description,
                requested_strategy=req.strategy,
                language=req.language,
            )

            db_client = self._db_factory()
            professional_data = db_client.get_professional_data(req.professional_id)
            if not professional_data:
                yield format_sse_event(
                    "error",
                    {"message": "No professional data found in MongoDB."},
                )
                return

            raw_prof_id = professional_data.get("_id")
            corpus = load_historical_corpus(db_client, raw_prof_id)
            resolution = calibrate_resolution_with_corpus(
                raw_resolution,
                CorpusQuery(
                    company=req.company,
                    role=req.role or "",
                    country=req.country,
                    job_description=req.job_description,
                    requested_language=req.language,
                ),
                corpus,
            )
            yield format_sse_event(
                "strategy", to_strategy_schema(resolution).model_dump()
            )

            reasoner = self._create_reasoner(active_provider)
            coder = self._create_coder(active_provider)
            warm_keep_alive: float | str = (
                Config.OLLAMA_KEEP_ALIVE
                if active_provider == "ollama" and reasoner.model_name == coder.model_name
                else 0
            )
            models = StageModels(
                reasoner=reasoner,
                coder=coder,
                warm_keep_alive=warm_keep_alive,
            )
            target_docs = resolve_target_documents(req)
            target_languages = resolve_target_languages(
                req, resolution.resolved_language
            )
            progress = StreamProgress()

            is_multi_lang_baseline = all(
                (
                    resolution.strategy in {"generalist_online_resume", "master_cv"},
                    len(target_languages) > 1,
                )
            )
            if is_multi_lang_baseline:
                for idx, lang in enumerate(target_languages):
                    lang_resolution = self._resolve_company_strategy(
                        provider=active_provider,
                        company=req.company,
                        role=req.role or "",
                        country=req.country,
                        job_description=req.job_description,
                        requested_strategy=req.strategy,
                        language=lang,
                    )
                    lang_ctx = build_stream_context(
                        req,
                        lang_resolution,
                        professional_data,
                        corpus,
                        active_provider,
                    )
                    yield from self._stream_single_document(
                        lang_ctx,
                        models,
                        progress,
                        "resume",
                        is_last_doc=idx == len(target_languages) - 1,
                    )
            else:
                ctx = build_stream_context(
                    req,
                    resolution,
                    professional_data,
                    corpus,
                    active_provider,
                )
                for idx, doc_type in enumerate(target_docs):
                    yield from self._stream_single_document(
                        ctx,
                        models,
                        progress,
                        doc_type,
                        is_last_doc=idx == len(target_docs) - 1,
                    )

            yield format_sse_event(
                "done",
                {
                    "success": progress.all_succeeded,
                    "document_types": target_docs,
                    "languages": target_languages,
                },
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("Full pipeline stream failed")
            yield format_sse_event(
                "error", {"message": f"{type(exc).__name__}: {exc}"}
            )

    def stream_full_pipeline(self, req: GenerateRequest) -> Iterator[str]:
        """
        Execute strategy research + Stage 1 -> Stage 2 -> pdflatex compilation for
        resume, cover_letter, or both simultaneously while yielding SSE frames
        with keepalive heartbeats.
        """
        return stream_with_keepalive(self._iter_full_pipeline_events(req))

    def save_document(self, req: SaveDocumentRequest) -> SaveDocumentResponse:
        """Upload compiled PDF to Cloudinary (when configured) and persist to MongoDB."""
        pdf_path = self.get_artifact_pdf_path(req.artifact_id)

        uploaded = False
        pdf_url = pdf_path
        if req.upload_to_cloudinary and self._integrations.cloudinary.is_configured():
            upload_result = self._integrations.cloudinary.upload_document(
                pdf_path,
                document_type=req.document_type,
                language=req.language,
            )
            pdf_url = upload_result.secure_url
            uploaded = True

        db_client = self._db_factory()
        professional_id: Any = req.professional_id
        if not professional_id:
            prof_doc = db_client.get_professional_data()
            if prof_doc is not None:
                professional_id = prof_doc.get("_id")

        metadata = {
            "professionalId": professional_id,
            "metadata": {
                "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "targetLanguage": req.language,
                "targetRole": req.role,
                "targetCompany": req.company,
                "targetCountry": req.country,
                "templateUsed": req.strategy,
            },
            "finalOutput": {
                "latexPromptContext": req.blueprint,
                "rawLatexCode": req.latex_code,
                "pdfUrl": pdf_url,
            },
        }

        if req.document_type == "resume":
            record_id = db_client.save_resume(metadata)
        else:
            record_id = db_client.save_cover_letter(metadata)

        deploy_triggered = False
        should_trigger_deploy = all(
            (
                req.document_type == "resume",
                req.strategy == "generalist_online_resume",
                uploaded,
                req.trigger_portfolio_deploy,
                self._integrations.github_deploy.is_configured(),
            )
        )
        if should_trigger_deploy:
            try:
                deploy_triggered = (
                    self._integrations.github_deploy.trigger_portfolio_deploy()
                )
            except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                logger.warning(
                    "Saved resume '%s', but failed to trigger portfolio redeploy: %s",
                    record_id,
                    exc,
                )

        return SaveDocumentResponse(
            record_id=record_id,
            pdf_url=pdf_url,
            uploaded_to_cloudinary=uploaded,
            portfolio_deploy_triggered=deploy_triggered,
        )
