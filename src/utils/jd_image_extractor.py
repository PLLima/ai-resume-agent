"""
Hybrid application-context extractor for screenshots and images.

Routes image transcription based on the active LLM provider:
- Cloud Gemini (`provider="gemini"`): uses native Gemini Vision (`gemini-4-hydrogen`,
  0 MB local RAM) to transcribe job postings, recruiter messages, company/product
  pages, or event flyers into structured JSON.
- Local Ollama (`provider="ollama"`): uses lightweight CPU-only Tesseract OCR
  (~50 MB RAM) instead of loading a local multimodal vision projector so low-RAM
  desktops never freeze.
"""

import base64
import binascii
import io
import json
import re
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytesseract  # type: ignore[import-untyped]
from PIL import Image, UnidentifiedImageError

from src.agents.base import AgentFactory, BaseAgent
from src.config import Config

MAX_IMAGES_PER_REQUEST = 5
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_PREFERRED_TESSERACT_LANGS: tuple[str, ...] = ("eng", "fra", "por")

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


def is_tesseract_available() -> bool:
    """Return True when the local `tesseract` OCR binary is available on PATH."""
    return shutil.which("tesseract") is not None


def _select_tesseract_languages() -> str:
    """Build a `+`-joined Tesseract language string from installed EN/FR/PT packs."""
    try:
        installed = set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        return "eng"

    selected = [lang for lang in _PREFERRED_TESSERACT_LANGS if lang in installed]
    return "+".join(selected) if selected else "eng"


def extract_text_with_tesseract(image_bytes_list: Sequence[bytes]) -> ExtractedJobPosting:
    """
    Transcribe one or more validated image buffers locally with Tesseract OCR (~50 MB RAM).
    """
    if not is_tesseract_available():
        raise ValueError(
            "Tesseract OCR is not installed locally. Install it with: "
            "sudo apt install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-por "
            "(or switch to Cloud: Gemini)."
        )

    lang_spec = _select_tesseract_languages()
    chunks: list[str] = []
    for raw_bytes in image_bytes_list:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                text = str(pytesseract.image_to_string(img, lang=lang_spec)).strip()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("Unable to decode image for local Tesseract OCR.") from exc
        if text:
            chunks.append(text)

    combined = "\n\n---\n\n".join(chunks).strip()
    return ExtractedJobPosting(
        job_description=combined,
        content_type="job_posting" if combined else "mixed",
    )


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
    """
    Extracts structured application context from screenshots/images using:
    - Cloud Gemini Vision when `provider == "gemini"` (0 MB local RAM), or
    - Local Tesseract OCR when `provider == "ollama"` (~50 MB RAM, never loads
      an Ollama vision projector).
    """

    def __init__(
        self,
        *,
        agent_factory: Callable[[], BaseAgent] | None = None,
        model_name: str | None = None,
    ) -> None:
        self._agent_factory = agent_factory
        self.model_name = model_name

    def extract_from_inputs(
        self,
        *,
        encoded_images: Sequence[str] = (),
        local_paths: Sequence[str] = (),
        keep_alive: float | str | None = None,
        provider: str | None = None,
    ) -> ExtractedJobPosting:
        """Decode base64/local images and route to Gemini Vision or local Tesseract OCR."""
        total = len(encoded_images) + len(local_paths)
        if total == 0:
            raise ValueError("At least one screenshot or image path is required.")
        if total > MAX_IMAGES_PER_REQUEST:
            raise ValueError(
                f"At most {MAX_IMAGES_PER_REQUEST} images can be imported at once."
            )

        decoded = [decode_and_validate_image(item) for item in encoded_images]
        decoded.extend(load_and_validate_local_image(item) for item in local_paths)

        active_provider = Config.resolve_provider(provider)
        if active_provider == "ollama":
            return extract_text_with_tesseract(decoded)

        if self._agent_factory is None and not Config.is_gemini_configured():
            return extract_text_with_tesseract(decoded)

        agent = (
            self._agent_factory()
            if self._agent_factory is not None
            else AgentFactory.create_agent("gemini")
        )
        vision_model = self.model_name or Config.get_stage_model("gemini", "coder")
        raw_output = agent.generate(
            prompt=_EXTRACTION_PROMPT,
            model_name=vision_model,
            think=False,
            keep_alive=keep_alive if keep_alive is not None else 0,
            images=decoded,
        )
        return parse_extraction_response(raw_output)

    def extract_from_base64_images(
        self,
        encoded_images: Sequence[str],
        *,
        keep_alive: float | str | None = None,
        provider: str | None = None,
    ) -> ExtractedJobPosting:
        """Backward-compatible wrapper extracting from base64-encoded image strings."""
        return self.extract_from_inputs(
            encoded_images=encoded_images,
            keep_alive=keep_alive,
            provider=provider,
        )
