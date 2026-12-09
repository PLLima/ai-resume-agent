"""
Application service orchestrating the Document Studio API endpoints and SSE stream.
"""

import datetime
import json
import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.api.schemas import (
    BlueprintResponse,
    CompileLatexRequest,
    CompileResponse,
    DiagnosticSchema,
    FixLatexRequest,
    GenerateLatexRequest,
    GenerateRequest,
    HealthResponse,
    LatexGenerationResponse,
    SaveDocumentRequest,
    SaveDocumentResponse,
)
from src.config import Config
from src.db.client import DatabaseClient
from src.utils.cloudinary_client import CloudinaryClient
from src.utils.data_sanitizer import sanitize_professional_data
from src.utils.github_deploy import GitHubDeployClient
from src.utils.pdf_compiler import CompileResult, PDFCompiler

logger = logging.getLogger(__name__)

_DEFAULT_ROLE_BY_STRATEGY: dict[str, str] = {
    "networking_resume": "general-tech-in-person-networking",
    "master_cv": "master-curriculum-vitae",
    "generalist_online_resume": "generalist-software-engineer",
}


class ProfessionalNotFoundError(LookupError):
    """Raised when no matching professional document exists in MongoDB."""


class ArtifactNotFoundError(LookupError):
    """Raised when an unknown or missing compiled PDF artifact ID is requested."""


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Serialize a named Server-Sent Event frame with JSON payload."""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


def _resolve_role(role: str | None, strategy: str) -> str:
    if role and role.strip():
        return role.strip()
    return _DEFAULT_ROLE_BY_STRATEGY.get(strategy, "software-engineer-embedded-linux")


def _build_job_description(
    role: str, company: str, country: str, raw_jd: str
) -> str:
    target_role = (
        f"{role.replace('-', ' ').title()} at {company.title()} in {country.title()}"
    )
    cleaned_jd = raw_jd.strip()
    if cleaned_jd:
        return f"Target Context: {target_role}\n\n{cleaned_jd}"
    return target_role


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
    ):
        self._cloudinary = (
            cloudinary_client if cloudinary_client is not None else CloudinaryClient()
        )
        self._github_deploy = (
            github_deploy_client
            if github_deploy_client is not None
            else GitHubDeployClient()
        )
        self._db_factory = db_factory if db_factory is not None else self._default_db
        self._reasoner_factory = (
            reasoner_factory if reasoner_factory is not None else ReasonerAgent
        )
        self._coder_factory = (
            coder_factory if coder_factory is not None else CoderAgent
        )
        self._compiler = compiler if compiler is not None else PDFCompiler()
        self._artifacts: dict[str, str] = {}

    def _default_db(self) -> DatabaseClient:
        cleanup = (
            self._cloudinary.delete_document_by_url
            if self._cloudinary.is_configured()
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

    def get_health(self) -> HealthResponse:
        """Return runtime status and configured model parameters."""
        return HealthResponse(
            status="ok",
            reasoner_model=Config.REASONER_MODEL,
            coder_model=Config.CODER_MODEL,
            reasoner_think=Config.REASONER_THINK,
            coder_think=Config.CODER_THINK,
            ollama_num_ctx=Config.OLLAMA_NUM_CTX,
            pdflatex_available=shutil.which("pdflatex") is not None,
            cloudinary_configured=self._cloudinary.is_configured(),
            github_deploy_configured=self._github_deploy.is_configured(),
        )

    def get_artifact_pdf_path(self, artifact_id: str) -> str:
        """Resolve an opaque artifact ID to its verified compiled PDF path."""
        pdf_path = self._artifacts.get(artifact_id)
        if not pdf_path or not os.path.exists(pdf_path):
            raise ArtifactNotFoundError(f"Compiled PDF artifact not found: {artifact_id}")
        return pdf_path

    def run_stage1_blueprint(
        self,
        req: GenerateRequest,
        *,
        keep_alive: float | str | None = 0,
    ) -> BlueprintResponse:
        """Fetch and sanitize MongoDB data, then run Stage 1 (Reasoner)."""
        db_client = self._db_factory()
        professional_data = db_client.get_professional_data(req.professional_id)
        if not professional_data:
            raise ProfessionalNotFoundError(
                "No professional data found in MongoDB."
            )

        resolved_role = _resolve_role(req.role, req.strategy)
        job_description = _build_job_description(
            resolved_role, req.company, req.country, req.job_description
        )
        sanitized = sanitize_professional_data(
            professional_data, req.strategy, target_language=req.language
        )

        reasoner = self._reasoner_factory()
        blueprint = reasoner.analyze_and_filter(
            job_description=job_description,
            professional_data=sanitized,
            strategy=req.strategy,
            document_type=req.document_type,
            target_language=req.language,
            keep_alive=keep_alive,
        )

        raw_prof_id = professional_data.get("_id")
        return BlueprintResponse(
            professional_id=str(raw_prof_id) if raw_prof_id is not None else None,
            blueprint=blueprint,
            resolved_role=resolved_role,
            job_description_used=job_description,
            language=req.language,
            strategy=req.strategy,
            document_type=req.document_type,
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

    def run_stage2_latex(
        self, req: GenerateLatexRequest
    ) -> LatexGenerationResponse:
        """Run Stage 2 (Coder) from a blueprint and optionally compile to PDF."""
        coder = self._coder_factory()
        raw_latex = coder.generate_latex(
            filtered_content=req.blueprint,
            document_type=req.document_type,
            strategy=req.strategy,
            profile_photo_filename=req.profile_photo,
            target_language=req.language,
            keep_alive=0,
        )
        cleaned_latex = self._compiler.strip_latex_metadata(
            self._compiler.clean_latex_code(raw_latex)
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

    def fix_latex(self, req: FixLatexRequest) -> LatexGenerationResponse:
        """Ask the Coder to repair LaTeX errors or page overflow and recompile."""
        coder = self._coder_factory()
        repaired_raw = coder.fix_latex(
            broken_latex=req.latex_code,
            error_feedback=req.error_feedback,
            document_type=req.document_type,
            strategy=req.strategy,
            profile_photo_filename=req.profile_photo,
            target_language=req.language,
            page_count=req.page_count,
            keep_alive=0,
        )
        cleaned_latex = self._compiler.strip_latex_metadata(
            self._compiler.clean_latex_code(repaired_raw)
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

    def stream_full_pipeline(self, req: GenerateRequest) -> Iterator[str]:
        """
        Execute Stage 1 -> Stage 2 -> pdflatex compilation while yielding SSE
        progress frames for live UI feedback.
        """
        try:
            yield format_sse_event(
                "status",
                {
                    "stage": "reasoner",
                    "message": "Fetching career profile and running Reasoner...",
                },
            )
            reasoner = self._reasoner_factory()
            coder = self._coder_factory()
            shared_model = reasoner.model_name == coder.model_name
            stage1_keep_alive: float | str = (
                Config.OLLAMA_KEEP_ALIVE if shared_model else 0
            )

            db_client = self._db_factory()
            professional_data = db_client.get_professional_data(req.professional_id)
            if not professional_data:
                yield format_sse_event(
                    "error",
                    {"message": "No professional data found in MongoDB."},
                )
                return

            resolved_role = _resolve_role(req.role, req.strategy)
            job_description = _build_job_description(
                resolved_role, req.company, req.country, req.job_description
            )
            sanitized = sanitize_professional_data(
                professional_data, req.strategy, target_language=req.language
            )

            blueprint = reasoner.analyze_and_filter(
                job_description=job_description,
                professional_data=sanitized,
                strategy=req.strategy,
                document_type=req.document_type,
                target_language=req.language,
                keep_alive=stage1_keep_alive,
            )

            raw_prof_id = professional_data.get("_id")
            blueprint_payload = BlueprintResponse(
                professional_id=(
                    str(raw_prof_id) if raw_prof_id is not None else None
                ),
                blueprint=blueprint,
                resolved_role=resolved_role,
                job_description_used=job_description,
                language=req.language,
                strategy=req.strategy,
                document_type=req.document_type,
            )
            yield format_sse_event("blueprint", blueprint_payload.model_dump())

            yield format_sse_event(
                "status",
                {
                    "stage": "coder",
                    "message": "Generating LaTeX document...",
                },
            )
            raw_latex = coder.generate_latex(
                filtered_content=blueprint,
                document_type=req.document_type,
                strategy=req.strategy,
                profile_photo_filename=req.profile_photo,
                target_language=req.language,
                keep_alive=0,
            )
            cleaned_latex = self._compiler.strip_latex_metadata(
                self._compiler.clean_latex_code(raw_latex)
            )
            yield format_sse_event("latex", {"latex_code": cleaned_latex})

            yield format_sse_event(
                "status",
                {
                    "stage": "compiler",
                    "message": "Compiling PDF with pdflatex...",
                },
            )
            compile_response = self.compile_latex(
                CompileLatexRequest(
                    latex_code=cleaned_latex,
                    document_type=req.document_type,
                    language=req.language,
                    strategy=req.strategy,
                    role=resolved_role,
                    company=req.company,
                    country=req.country,
                )
            )
            yield format_sse_event("compiled", compile_response.model_dump())
            yield format_sse_event(
                "done",
                {"success": compile_response.success},
            )
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            yield format_sse_event("error", {"message": str(exc)})

    def save_document(self, req: SaveDocumentRequest) -> SaveDocumentResponse:
        """Upload compiled PDF to Cloudinary (when configured) and persist to MongoDB."""
        pdf_path = self.get_artifact_pdf_path(req.artifact_id)

        uploaded = False
        pdf_url = pdf_path
        if req.upload_to_cloudinary and self._cloudinary.is_configured():
            upload_result = self._cloudinary.upload_document(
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
                self._github_deploy.is_configured(),
            )
        )
        if should_trigger_deploy:
            try:
                deploy_triggered = self._github_deploy.trigger_portfolio_deploy()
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
