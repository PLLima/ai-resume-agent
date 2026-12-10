"""
Local vision-based application context extractor for screenshots and images.
Handles job postings, recruiter messages, company/product pages, career fair flyers,
and general notes using Ollama's native multimodal vision (e.g., qwen3.5:9b).
"""

import base64
import binascii
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from src.agents.base import AgentFactory, BaseAgent
from src.config import Config

MAX_IMAGES_PER_REQUEST = 5
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})

_DATA_URL_PREFIX_RE = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,", re.IGNORECASE)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

_EXTRACTION_PROMPT = """You are reading one or more screenshots or images relevant to a job application.
The image(s) may contain a job posting, a recruiter message or email, a company product/about/engineering
page, a career fair flyer, team tech-stack notes, or a mix of these.

Faithfully transcribe ALL useful application information in its original language (role responsibilities,
requirements, tech stack, company products/engineering details, recruiter instructions, hiring manager name,
availability/duration, and location). Ignore unrelated browser chrome and navigation bars.

Return ONLY a valid JSON object with these exact string keys:
{
  "content_type": "One of: job_posting, company_info, recruiter_message, event_notes, mixed",
  "job_description": "Complete faithful transcription of all relevant text and visual facts",
  "role": "Job title if visible, otherwise empty string",
  "company": "Company name if visible, otherwise empty string",
  "country": "Country name if visible or inferable from the city, otherwise empty string"
}"""


@dataclass(frozen=True)
class ExtractedJobPosting:
    """Structured text and optional metadata extracted from application images."""

    job_description: str
    role: str = ""
    company: str = ""
    country: str = ""
    content_type: str = "job_posting"


def _is_supported_image_bytes(raw: bytes) -> bool:
    is_png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpeg = raw.startswith(b"\xff\xd8\xff")
    is_webp = len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return is_png or is_jpeg or is_webp


def decode_and_validate_image(encoded_image: str) -> bytes:
    """
    Decode a raw base64 string or `data:image/...;base64,...` URI and validate
    its size and PNG/JPEG/WebP magic bytes.
    """
    cleaned = _DATA_URL_PREFIX_RE.sub("", encoded_image.strip())
    if not cleaned:
        raise ValueError("Image payload is empty.")
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image encoding.") from exc

    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"Image exceeds maximum allowed size ({MAX_IMAGE_BYTES // (1024 * 1024)} MiB)."
        )
    if not _is_supported_image_bytes(raw):
        raise ValueError(
            "Unsupported image format. Please upload PNG, JPEG, or WebP screenshots."
        )
    return raw


def _normalize_local_path(raw_path: str) -> Path:
    cleaned = raw_path.strip().strip("'\"")
    if not cleaned:
        raise ValueError("Local image path is empty.")
    if cleaned.lower().startswith("file://"):
        parsed = urlparse(cleaned)
        unquoted = unquote(parsed.path)
        if re.match(r"^/[A-Za-z]:/", unquoted):
            unquoted = unquoted[1:]
        return Path(unquoted)
    return Path(cleaned).expanduser()


def load_and_validate_local_image(raw_path: str) -> bytes:
    """
    Safely read a local PNG/JPEG/WebP image pasted from a file explorer.
    Enforces extension, regular-file check, size cap, and real image magic bytes.
    """
    path = _normalize_local_path(raw_path)
    if path.suffix.lower() not in _SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported local file '{path.name}'. Only PNG, JPEG, and WebP images are allowed."
        )
    if not path.is_file():
        raise ValueError(f"Local image file not found: {path}")

    size_bytes = path.stat().st_size
    if size_bytes > MAX_IMAGE_BYTES:
        raise ValueError(
            f"Image '{path.name}' exceeds maximum allowed size "
            f"({MAX_IMAGE_BYTES // (1024 * 1024)} MiB)."
        )

    raw = path.read_bytes()
    if not _is_supported_image_bytes(raw):
        raise ValueError(
            f"File '{path.name}' does not contain valid PNG, JPEG, or WebP image data."
        )
    return raw


def parse_extraction_response(raw_output: str) -> ExtractedJobPosting:
    """
    Parse structured JSON from the vision model response, falling back cleanly
    to raw transcribed text if the model returns plain prose.
    """
    cleaned = raw_output.strip()
    if not cleaned:
        return ExtractedJobPosting(job_description="")

    candidate_json = cleaned
    fence_match = _JSON_FENCE_RE.search(cleaned)
    if fence_match:
        candidate_json = fence_match.group(1)
    elif not cleaned.startswith("{"):
        start_idx = cleaned.find("{")
        end_idx = cleaned.rfind("}")
        if start_idx != -1 and end_idx > start_idx:
            candidate_json = cleaned[start_idx:end_idx + 1]

    try:
        parsed = json.loads(candidate_json)
    except json.JSONDecodeError:
        return ExtractedJobPosting(job_description=cleaned)

    if not isinstance(parsed, dict):
        return ExtractedJobPosting(job_description=cleaned)

    jd_text = str(parsed.get("job_description") or "").strip()
    if not jd_text:
        jd_text = cleaned

    raw_type = str(parsed.get("content_type") or "job_posting").strip().lower()
    valid_types = {
        "job_posting",
        "company_info",
        "recruiter_message",
        "event_notes",
        "mixed",
    }
    content_type = raw_type if raw_type in valid_types else "mixed"

    return ExtractedJobPosting(
        job_description=jd_text,
        role=str(parsed.get("role") or "").strip(),
        company=str(parsed.get("company") or "").strip(),
        country=str(parsed.get("country") or "").strip(),
        content_type=content_type,
    )


class JobDescriptionImageExtractor:
    """Extracts structured application context from screenshots/images via local vision LLM."""

    def __init__(
        self,
        *,
        agent_factory: Callable[[], BaseAgent] | None = None,
        model_name: str = Config.CODER_MODEL,
    ):
        self._agent_factory = (
            agent_factory if agent_factory is not None else AgentFactory.create_agent
        )
        self.model_name = model_name

    def extract_from_inputs(
        self,
        *,
        encoded_images: Sequence[str] = (),
        local_paths: Sequence[str] = (),
        keep_alive: float | str | None = Config.OLLAMA_KEEP_ALIVE,
    ) -> ExtractedJobPosting:
        """Decode base64 images and/or validated local image paths and run local vision."""
        total = len(encoded_images) + len(local_paths)
        if total == 0:
            raise ValueError("At least one screenshot or image path is required.")
        if total > MAX_IMAGES_PER_REQUEST:
            raise ValueError(
                f"At most {MAX_IMAGES_PER_REQUEST} images can be imported at once."
            )

        decoded = [decode_and_validate_image(item) for item in encoded_images]
        decoded.extend(load_and_validate_local_image(item) for item in local_paths)

        agent = self._agent_factory()
        raw_output = agent.generate(
            prompt=_EXTRACTION_PROMPT,
            model_name=self.model_name,
            think=False,
            keep_alive=keep_alive,
            images=decoded,
        )
        return parse_extraction_response(raw_output)

    def extract_from_base64_images(
        self,
        encoded_images: Sequence[str],
        *,
        keep_alive: float | str | None = Config.OLLAMA_KEEP_ALIVE,
    ) -> ExtractedJobPosting:
        """Backward-compatible wrapper extracting from base64-encoded image strings."""
        return self.extract_from_inputs(
            encoded_images=encoded_images, keep_alive=keep_alive
        )
