"""
Local vision-based Job Description extractor for job posting screenshots.
Uses Ollama's multimodal vision support on the configured local model (e.g., qwen3.5:9b).
"""

import base64
import binascii
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from src.agents.base import AgentFactory, BaseAgent
from src.config import Config

MAX_IMAGES_PER_REQUEST = 5
MAX_IMAGE_BYTES = 10 * 1024 * 1024

_DATA_URL_PREFIX_RE = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,", re.IGNORECASE)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

_EXTRACTION_PROMPT = """You are reading one or more screenshots of a job posting.
Transcribe ALL visible job posting content accurately in its original language (responsibilities,
requirements, tech stack, duration, start date, location, and company description).
Ignore browser chrome, navigation menus, and unrelated sidebars.

Return ONLY a valid JSON object with these exact string keys:
{
  "job_description": "Full faithful transcription of the job posting text",
  "role": "Job title if visible, otherwise empty string",
  "company": "Company name if visible, otherwise empty string",
  "country": "Country name if visible or inferable from the city, otherwise empty string"
}"""


@dataclass(frozen=True)
class ExtractedJobPosting:
    """Structured text and optional metadata extracted from job posting screenshots."""

    job_description: str
    role: str = ""
    company: str = ""
    country: str = ""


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

    return ExtractedJobPosting(
        job_description=jd_text,
        role=str(parsed.get("role") or "").strip(),
        company=str(parsed.get("company") or "").strip(),
        country=str(parsed.get("country") or "").strip(),
    )


class JobDescriptionImageExtractor:
    """Extracts structured job description text from screenshots via local vision LLM."""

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

    def extract_from_base64_images(
        self,
        encoded_images: Sequence[str],
        *,
        keep_alive: float | str | None = Config.OLLAMA_KEEP_ALIVE,
    ) -> ExtractedJobPosting:
        """Decode screenshots and run local vision transcription."""
        if not encoded_images:
            raise ValueError("At least one screenshot image is required.")
        if len(encoded_images) > MAX_IMAGES_PER_REQUEST:
            raise ValueError(
                f"At most {MAX_IMAGES_PER_REQUEST} images can be imported at once."
            )

        decoded = [decode_and_validate_image(item) for item in encoded_images]
        agent = self._agent_factory()
        raw_output = agent.generate(
            prompt=_EXTRACTION_PROMPT,
            model_name=self.model_name,
            think=False,
            keep_alive=keep_alive,
            images=decoded,
        )
        return parse_extraction_response(raw_output)
