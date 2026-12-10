"""
Live and lightweight component health probes for the Document Studio backend.

Verifies real connectivity and tool readiness for MongoDB, Gemini API, Local
Ollama, `pdflatex`, Tesseract OCR, Cloudinary, and GitHub Auto-Deploy without
incurring billable LLM tokens or exposing secret credentials in error text.
"""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

import httpx
from google import genai
from pymongo import MongoClient

from src.config import Config
from src.utils.cloudinary_client import CloudinaryClient
from src.utils.github_deploy import GitHubDeployClient
from src.utils.jd_image_extractor import is_tesseract_available

ComponentStatus = Literal["ok", "degraded", "error", "unconfigured"]


@dataclass(frozen=True)
class ComponentProbeResult:
    """Single backend dependency diagnostic result."""

    component_id: str
    name: str
    status: ComponentStatus
    detail: str
    required: bool = True


def _probe_mongodb(live_probe: bool, timeout_ms: int = 2500) -> ComponentProbeResult:
    if not live_probe:
        configured = bool(Config.MONGODB_URI.strip())
        return ComponentProbeResult(
            component_id="mongodb",
            name="MongoDB",
            status="ok" if configured else "error",
            detail=(
                f"Configured for database '{Config.DB_NAME}' (live ping not requested)."
                if configured
                else "MONGODB_URI is not configured in .env."
            ),
            required=True,
        )

    client: MongoClient[dict[str, object]] | None = None
    try:
        client = MongoClient(
            Config.MONGODB_URI,
            serverSelectionTimeoutMS=timeout_ms,
            connectTimeoutMS=timeout_ms,
        )
        client.admin.command("ping")
        return ComponentProbeResult(
            component_id="mongodb",
            name="MongoDB",
            status="ok",
            detail=f"Connected to MongoDB database '{Config.DB_NAME}'.",
            required=True,
        )
    except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        return ComponentProbeResult(
            component_id="mongodb",
            name="MongoDB",
            status="error",
            detail=f"MongoDB ping failed ({type(exc).__name__}). Check network/URI/IP allowlist.",
            required=True,
        )
    finally:
        if client is not None:
            client.close()


def _probe_gemini(live_probe: bool) -> ComponentProbeResult:
    if not Config.is_gemini_configured():
        return ComponentProbeResult(
            component_id="gemini",
            name="Gemini API",
            status="unconfigured",
            detail="GEMINI_API_KEY is not set in .env.",
            required=False,
        )
    if not live_probe:
        return ComponentProbeResult(
            component_id="gemini",
            name="Gemini API",
            status="ok",
            detail=f"API key configured for {Config.GEMINI_REASONER_MODEL}.",
            required=False,
        )

    try:
        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        client.models.get(model=Config.GEMINI_REASONER_MODEL)
        return ComponentProbeResult(
            component_id="gemini",
            name="Gemini API",
            status="ok",
            detail=f"Verified access to {Config.GEMINI_REASONER_MODEL}.",
            required=False,
        )
    except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        return ComponentProbeResult(
            component_id="gemini",
            name="Gemini API",
            status="error",
            detail=(
                f"Gemini API check failed for {Config.GEMINI_REASONER_MODEL} "
                f"({type(exc).__name__}). Verify GEMINI_API_KEY and network access."
            ),
            required=False,
        )


def _matches_ollama_model(installed_names: set[str], target_model: str) -> bool:
    cleaned = target_model.strip().lower()
    return cleaned in installed_names or (
        ":" not in cleaned and f"{cleaned}:latest" in installed_names
    )


def _probe_ollama(live_probe: bool, timeout: float = 1.5) -> ComponentProbeResult:
    target_model = Config.REASONER_MODEL
    if not live_probe:
        return ComponentProbeResult(
            component_id="ollama",
            name="Ollama (Local 4B)",
            status="ok",
            detail=f"Configured for {target_model} at {Config.OLLAMA_HOST}.",
            required=False,
        )

    url = f"{Config.OLLAMA_HOST.rstrip('/')}/api/tags"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(url)
        if response.status_code != 200:
            return ComponentProbeResult(
                component_id="ollama",
                name="Ollama (Local 4B)",
                status="error",
                detail=f"Ollama returned HTTP {response.status_code} at {Config.OLLAMA_HOST}.",
                required=False,
            )
        payload = response.json()
        raw_models = payload.get("models", []) if isinstance(payload, dict) else []
        installed = {
            str(item.get("name", "")).strip().lower()
            for item in raw_models
            if isinstance(item, dict) and item.get("name")
        }
        if _matches_ollama_model(installed, target_model):
            return ComponentProbeResult(
                component_id="ollama",
                name="Ollama (Local 4B)",
                status="ok",
                detail=f"Ollama running with '{target_model}' installed.",
                required=False,
            )
        return ComponentProbeResult(
            component_id="ollama",
            name="Ollama (Local 4B)",
            status="degraded",
            detail=(
                f"Ollama is running, but '{target_model}' is not pulled "
                f"(run: ollama pull {target_model})."
            ),
            required=False,
        )
    except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        return ComponentProbeResult(
            component_id="ollama",
            name="Ollama (Local 4B)",
            status="error",
            detail=f"Ollama daemon unreachable at {Config.OLLAMA_HOST}.",
            required=False,
        )


def _probe_pdflatex() -> ComponentProbeResult:
    available = shutil.which("pdflatex") is not None
    return ComponentProbeResult(
        component_id="pdflatex",
        name="pdflatex",
        status="ok" if available else "error",
        detail=(
            "pdflatex compiler found on PATH."
            if available
            else "pdflatex binary not found on PATH. Install TeX Live or MacTeX."
        ),
        required=True,
    )


def _probe_tesseract() -> ComponentProbeResult:
    available = is_tesseract_available()
    return ComponentProbeResult(
        component_id="tesseract",
        name="Tesseract OCR",
        status="ok" if available else "degraded",
        detail=(
            "Tesseract OCR binary found on PATH."
            if available
            else "Tesseract OCR not installed (needed for offline Local 4B screenshot import)."
        ),
        required=False,
    )


def _probe_cloudinary(
    cloudinary_client: CloudinaryClient,
    live_probe: bool,
) -> ComponentProbeResult:
    if not cloudinary_client.is_configured():
        return ComponentProbeResult(
            component_id="cloudinary",
            name="Cloudinary",
            status="unconfigured",
            detail="Cloudinary not configured; compiled PDFs remain local.",
            required=False,
        )
    if not live_probe:
        return ComponentProbeResult(
            component_id="cloudinary",
            name="Cloudinary",
            status="ok",
            detail="Cloudinary credentials configured.",
            required=False,
        )
    ok, detail = cloudinary_client.ping()
    return ComponentProbeResult(
        component_id="cloudinary",
        name="Cloudinary",
        status="ok" if ok else "error",
        detail=detail,
        required=False,
    )


def _probe_github_deploy(
    github_deploy: GitHubDeployClient,
    live_probe: bool,
) -> ComponentProbeResult:
    if not github_deploy.is_configured():
        return ComponentProbeResult(
            component_id="github_deploy",
            name="pllima.com Auto-Deploy",
            status="unconfigured",
            detail="GitHub Actions auto-deploy token/repo not configured.",
            required=False,
        )
    if not live_probe:
        return ComponentProbeResult(
            component_id="github_deploy",
            name="pllima.com Auto-Deploy",
            status="ok",
            detail="GitHub Actions auto-deploy configured.",
            required=False,
        )
    ok, detail = github_deploy.ping()
    return ComponentProbeResult(
        component_id="github_deploy",
        name="pllima.com Auto-Deploy",
        status="ok" if ok else "error",
        detail=detail,
        required=False,
    )


def run_health_probes(
    *,
    cloudinary_client: CloudinaryClient,
    github_deploy: GitHubDeployClient,
    live_probe: bool = False,
) -> list[ComponentProbeResult]:
    """
    Run backend component health checks in deterministic display order.

    When `live_probe=True`, network probes execute concurrently so the entire
    diagnostic check finishes within ~2.5 seconds.
    """
    if not live_probe:
        return [
            _probe_mongodb(live_probe=False),
            _probe_gemini(live_probe=False),
            _probe_ollama(live_probe=False),
            _probe_pdflatex(),
            _probe_tesseract(),
            _probe_cloudinary(cloudinary_client, live_probe=False),
            _probe_github_deploy(github_deploy, live_probe=False),
        ]

    with ThreadPoolExecutor(max_workers=6) as executor:
        fut_mongo = executor.submit(_probe_mongodb, True)
        fut_gemini = executor.submit(_probe_gemini, True)
        fut_ollama = executor.submit(_probe_ollama, True)
        fut_cloud = executor.submit(_probe_cloudinary, cloudinary_client, True)
        fut_github = executor.submit(_probe_github_deploy, github_deploy, True)

        local_pdflatex = _probe_pdflatex()
        local_tesseract = _probe_tesseract()

        return [
            fut_mongo.result(),
            fut_gemini.result(),
            fut_ollama.result(),
            local_pdflatex,
            local_tesseract,
            fut_cloud.result(),
            fut_github.result(),
        ]
