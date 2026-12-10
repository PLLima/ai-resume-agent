"""
FastAPI application factory exposing the Document Studio REST and SSE endpoints.
"""

import logging

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from src.api.schemas import (
    BlueprintResponse,
    CompileLatexRequest,
    CompileResponse,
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
from src.api.service import (
    ArtifactNotFoundError,
    DocumentStudioService,
    ProfessionalNotFoundError,
)

logger = logging.getLogger(__name__)

LOCAL_ALLOWED_ORIGINS: list[str] = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
]


def create_app(service: DocumentStudioService | None = None) -> FastAPI:
    """Create and configure a FastAPI instance wired to DocumentStudioService."""
    studio = service if service is not None else DocumentStudioService()

    api = FastAPI(
        title="AI Resume & Cover Letter Architect API",
        version="0.1.0",
        description=(
            "Local FastAPI backend providing two-stage LLM generation, LaTeX "
            "compilation diagnostics, PDF preview streaming, and MongoDB/Cloudinary persistence."
        ),
    )

    api.add_middleware(
        CORSMiddleware,
        allow_origins=LOCAL_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
        headers: dict[str, str] = {}
        origin = request.headers.get("origin")
        if origin and origin in LOCAL_ALLOWED_ORIGINS:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Access-Control-Allow-Credentials"] = "true"
            headers["Vary"] = "Origin"
        return JSONResponse(
            status_code=500,
            content={"detail": f"{type(exc).__name__}: {exc}"},
            headers=headers,
        )

    @api.get("/api/health", response_model=HealthResponse)
    def health_check(probe: bool = False) -> HealthResponse:
        return studio.get_health(live_probe=probe)

    @api.post("/api/strategy/resolve", response_model=StrategyResolutionSchema)
    def resolve_strategy(req: ResolveStrategyRequest) -> StrategyResolutionSchema:
        return studio.resolve_strategy(req)

    @api.post("/api/jd/extract-image", response_model=ExtractJdImageResponse)
    def extract_jd_image(req: ExtractJdImageRequest) -> ExtractJdImageResponse:
        try:
            return studio.extract_jd_from_images(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/api/pipeline/blueprint", response_model=BlueprintResponse)
    def generate_blueprint(req: GenerateRequest) -> BlueprintResponse:
        try:
            return studio.run_stage1_blueprint(req)
        except ProfessionalNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/api/pipeline/latex", response_model=LatexGenerationResponse)
    def generate_latex(req: GenerateLatexRequest) -> LatexGenerationResponse:
        try:
            return studio.run_stage2_latex(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/api/pipeline/latex/stream")
    def stream_latex(req: GenerateLatexRequest) -> StreamingResponse:
        return StreamingResponse(
            studio.stream_stage2_latex(req),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @api.post("/api/pipeline/stream")
    def stream_pipeline(req: GenerateRequest) -> StreamingResponse:
        return StreamingResponse(
            studio.stream_full_pipeline(req),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @api.post("/api/latex/compile", response_model=CompileResponse)
    def compile_latex(req: CompileLatexRequest) -> CompileResponse:
        return studio.compile_latex(req)

    @api.post("/api/latex/fix", response_model=LatexGenerationResponse)
    def fix_latex(req: FixLatexRequest) -> LatexGenerationResponse:
        try:
            return studio.fix_latex(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.get("/api/artifacts/{artifact_id}/pdf")
    def get_artifact_pdf(artifact_id: str) -> FileResponse:
        try:
            pdf_path = studio.get_artifact_pdf_path(artifact_id)
        except ArtifactNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(path=pdf_path, media_type="application/pdf")

    @api.post("/api/documents/save", response_model=SaveDocumentResponse)
    def save_document(req: SaveDocumentRequest) -> SaveDocumentResponse:
        try:
            return studio.save_document(req)
        except ArtifactNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return api


app = create_app()


if __name__ == "__main__":
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=8000, reload=False)
