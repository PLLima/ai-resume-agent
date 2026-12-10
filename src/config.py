"""
Configuration module for the AI Resume Agent.
"""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOTENV_PATH = PROJECT_ROOT / ".env"


def load_project_env(dotenv_path: Path | None = None) -> bool:
    """
    Load the repository `.env` file with `override=True` when present.

    Overriding inherited shell variables prevents stale IDE terminal sessions
    (which often snapshot `.env` at terminal startup) from shadowing updated
    `.env` model tags or RAM-safe Ollama bounds.
    """
    target = dotenv_path if dotenv_path is not None else DOTENV_PATH
    if target.is_file():
        return bool(load_dotenv(dotenv_path=target, override=True))
    return bool(load_dotenv())


# Load environment variables from the repository root .env
load_project_env()

LLMProviderName = Literal["gemini", "ollama"]
StageName = Literal["reasoner", "coder", "research"]

SUPPORTED_LLM_PROVIDERS: frozenset[str] = frozenset({"gemini", "ollama"})


def _parse_bool_env(name: str, default: bool) -> bool:
    """Parse a boolean environment variable with a fallback default."""
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


class Config:
    """
    Configuration variables for the application.
    """

    MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    DB_NAME = os.getenv("DB_NAME", "portfolio")

    # Local Ollama Configurations (freeze-safe 4B defaults for 14 GiB CPU hosts)
    OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "600.0"))  # 10 minutes default
    OLLAMA_NUM_CTX = int(
        os.getenv("OLLAMA_NUM_CTX", "4096")
    )  # Bounded context window to keep local KV-cache within safe RAM limits
    OLLAMA_KEEP_ALIVE = os.getenv(
        "OLLAMA_KEEP_ALIVE", "0"
    )  # Unload weights promptly by default to free desktop RAM
    OLLAMA_NUM_THREADS = int(
        os.getenv("OLLAMA_NUM_THREADS", "4")
    )  # Reserve OS/desktop CPU cores so inference never starves the GUI

    # Cloud Gemini API Configurations (Option C hybrid cloud default)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_REASONER_MODEL = os.getenv("GEMINI_REASONER_MODEL", "gemini-4-hydrogen")
    GEMINI_CODER_MODEL = os.getenv("GEMINI_CODER_MODEL", "gemini-4-hydrogen")
    GEMINI_RESEARCH_MODEL = os.getenv("GEMINI_RESEARCH_MODEL", "gemini-4-hydrogen")
    GEMINI_USE_GOOGLE_SEARCH = _parse_bool_env("GEMINI_USE_GOOGLE_SEARCH", True)

    # Model Configurations
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    REASONER_MODEL = os.getenv("REASONER_MODEL", "qwen3.5:4b")
    CODER_MODEL = os.getenv("CODER_MODEL", "qwen3.5:4b")
    REASONER_THINK = _parse_bool_env("REASONER_THINK", True)
    CODER_THINK = _parse_bool_env("CODER_THINK", False)

    # Asset Configurations
    DEFAULT_PROFILE_PHOTO = os.getenv("DEFAULT_PROFILE_PHOTO", None)
    LATEX_ASSETS_DIR = os.getenv("LATEX_ASSETS_DIR", "assets/latex")

    # Cloudinary Configurations (optional; supports CLOUDINARY_URL or split vars)
    CLOUDINARY_URL = os.getenv("CLOUDINARY_URL", "")
    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")
    CLOUDINARY_ROOT_FOLDER = os.getenv("CLOUDINARY_ROOT_FOLDER", "portfolio")
    CLOUDINARY_TIMEOUT = float(os.getenv("CLOUDINARY_TIMEOUT", "60.0"))

    # GitHub Actions Portfolio Redeploy Configurations (optional)
    GITHUB_DEPLOY_TOKEN = os.getenv("GITHUB_DEPLOY_TOKEN", "")
    GITHUB_PORTFOLIO_REPO = os.getenv("GITHUB_PORTFOLIO_REPO", "")
    GITHUB_PORTFOLIO_WORKFLOW = os.getenv("GITHUB_PORTFOLIO_WORKFLOW", "deploy.yml")
    GITHUB_PORTFOLIO_REF = os.getenv("GITHUB_PORTFOLIO_REF", "main")
    GITHUB_API_TIMEOUT = float(os.getenv("GITHUB_API_TIMEOUT", "30.0"))

    @classmethod
    def is_gemini_configured(cls) -> bool:
        """Return True when a non-empty GEMINI_API_KEY is available."""
        return bool(cls.GEMINI_API_KEY.strip())

    @classmethod
    def resolve_provider(cls, provider: str | None = None) -> LLMProviderName:
        """Normalize and validate an LLM provider name (`gemini` or `ollama`)."""
        candidate = (provider or cls.LLM_PROVIDER or "ollama").strip().lower()
        if candidate == "gemini":
            return "gemini"
        if candidate == "ollama":
            return "ollama"
        raise ValueError(f"Unsupported LLM provider: {candidate}")

    @classmethod
    def get_stage_model(
        cls,
        provider: str | None,
        stage: StageName,
    ) -> str:
        """Return the configured model name for a given provider and pipeline stage."""
        active_provider = cls.resolve_provider(provider)
        if active_provider == "gemini":
            if stage == "reasoner":
                return cls.GEMINI_REASONER_MODEL
            if stage == "research":
                return cls.GEMINI_RESEARCH_MODEL
            return cls.GEMINI_CODER_MODEL

        if stage == "reasoner":
            return cls.REASONER_MODEL
        return cls.CODER_MODEL
