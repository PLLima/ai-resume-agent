"""
Configuration module for the AI Resume Agent.
"""

import os

from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()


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

    OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "600.0"))  # 10 minutes default
    OLLAMA_NUM_CTX = int(
        os.getenv("OLLAMA_NUM_CTX", "8192")
    )  # Context limit to balance memory and capability
    OLLAMA_KEEP_ALIVE = os.getenv(
        "OLLAMA_KEEP_ALIVE", "5m"
    )  # Keep-alive window when Stage 1 and Stage 2 share the same model

    # Model Configurations
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
    REASONER_MODEL = os.getenv("REASONER_MODEL", "qwen3.5:9b")
    CODER_MODEL = os.getenv("CODER_MODEL", "qwen3.5:9b")
    REASONER_THINK = _parse_bool_env("REASONER_THINK", True)
    CODER_THINK = _parse_bool_env("CODER_THINK", False)

    # Asset Configurations
    DEFAULT_PROFILE_PHOTO = os.getenv("DEFAULT_PROFILE_PHOTO", None)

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
