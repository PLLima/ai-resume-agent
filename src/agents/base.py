"""
Base Agent Module supporting hybrid Cloud (Gemini) and Local (Ollama) LLM providers.
"""

import base64
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

import ollama
from google import genai
from google.genai import types as genai_types

from src.config import Config

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


def strip_thinking_blocks(text: str) -> str:
    """Remove any inline `<think>...</think>` reasoning blocks from model output."""
    return _THINK_BLOCK_RE.sub("", text).strip()


def _detect_image_mime_type(raw_bytes: bytes) -> str:
    """Detect PNG, JPEG, or WebP MIME type from image header magic bytes."""
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def _coerce_image_bytes(image: str | bytes) -> bytes:
    """Convert raw bytes or base64/data-URL strings into raw image bytes."""
    if isinstance(image, bytes):
        return image
    payload = image.strip()
    if payload.lower().startswith("data:") and "," in payload:
        payload = payload.split(",", 1)[1]
    return base64.b64decode(payload, validate=False)


def _extract_grounding_urls(response: genai_types.GenerateContentResponse) -> tuple[str, ...]:
    """Extract deduplicated web grounding URLs from a Gemini API response."""
    urls: list[str] = []
    seen: set[str] = set()
    candidates = response.candidates or []
    for candidate in candidates:
        metadata = candidate.grounding_metadata
        if not metadata or not metadata.grounding_chunks:
            continue
        for chunk in metadata.grounding_chunks:
            web = chunk.web
            uri = web.uri.strip() if web and web.uri else ""
            if uri.startswith(("https://", "http://")) and uri not in seen:
                seen.add(uri)
                urls.append(uri)
    return tuple(urls)


class BaseAgent(ABC):
    """
    Abstract base class for LLM interactions.
    Ensures switching between Cloud Gemini and Local Ollama stays uniform.
    """

    @abstractmethod
    def generate(
        self,
        prompt: str,
        model_name: str,
        *,
        think: bool | None = None,
        keep_alive: float | str | None = 0,
        images: Sequence[str | bytes] | None = None,
    ) -> str:
        """Generate response from the model."""


class OllamaAgent(BaseAgent):
    """
    Agent implementation for local Ollama models with CPU thread & KV-cache bounds.
    """

    def __init__(self) -> None:
        self.client = ollama.Client(
            host=Config.OLLAMA_HOST, timeout=Config.OLLAMA_TIMEOUT
        )

    def generate(
        self,
        prompt: str,
        model_name: str,
        *,
        think: bool | None = None,
        keep_alive: float | str | None = 0,
        images: Sequence[str | bytes] | None = None,
    ) -> str:
        """Generate response from the local Ollama model."""
        try:
            kwargs: dict[str, Any] = {
                "model": model_name,
                "prompt": prompt,
                "keep_alive": keep_alive,
                "options": {
                    "num_ctx": Config.OLLAMA_NUM_CTX,
                    "num_thread": Config.OLLAMA_NUM_THREADS,
                },
            }
            if think is not None:
                kwargs["think"] = think
            if images:
                kwargs["images"] = list(images)

            response = self.client.generate(**kwargs)
            return strip_thinking_blocks(str(response["response"]))
        except Exception as exc:
            print(f"❌ OllamaAgent Error: {exc}")
            raise


class GeminiAgent(BaseAgent):
    """
    Agent implementation for the Google Gemini Developer API (`google-genai`).

    Supports configurable thinking levels (`HIGH` for reasoning, `LOW` for fast
    LaTeX generation), native multimodal image parts, and Google Search grounding.
    """

    def __init__(self, api_key: str | None = None) -> None:
        resolved_key = (
            api_key if api_key is not None else Config.GEMINI_API_KEY
        ).strip()
        if not resolved_key:
            raise ValueError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in .env "
                "or switch provider to 'ollama'."
            )
        self.client = genai.Client(api_key=resolved_key)

    @staticmethod
    def _build_thinking_config(
        think: bool | None,
    ) -> genai_types.ThinkingConfig | None:
        if think is True:
            return genai_types.ThinkingConfig(
                thinking_level=genai_types.ThinkingLevel.HIGH
            )
        if think is False:
            return genai_types.ThinkingConfig(
                thinking_level=genai_types.ThinkingLevel.LOW
            )
        return None

    @staticmethod
    def _build_contents(
        prompt: str,
        images: Sequence[str | bytes] | None,
    ) -> str | genai_types.Content:
        if not images:
            return prompt
        parts: list[genai_types.Part] = [genai_types.Part.from_text(text=prompt)]
        for item in images:
            raw_bytes = _coerce_image_bytes(item)
            mime_type = _detect_image_mime_type(raw_bytes)
            parts.append(
                genai_types.Part.from_bytes(data=raw_bytes, mime_type=mime_type)
            )
        return genai_types.Content(role="user", parts=parts)

    def generate(
        self,
        prompt: str,
        model_name: str,
        *,
        think: bool | None = None,
        keep_alive: float | str | None = 0,
        images: Sequence[str | bytes] | None = None,
    ) -> str:
        """Generate a text response from the Gemini API."""
        _ = keep_alive  # Cloud models are stateless; parameter kept for BaseAgent parity.
        try:
            thinking_cfg = self._build_thinking_config(think)
            config = (
                genai_types.GenerateContentConfig(thinking_config=thinking_cfg)
                if thinking_cfg is not None
                else None
            )
            contents = self._build_contents(prompt, images)
            response = self.client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            return strip_thinking_blocks(response.text or "")
        except Exception as exc:
            print(f"❌ GeminiAgent Error: {exc}")
            raise

    def generate_with_search(
        self,
        prompt: str,
        model_name: str,
        *,
        think: bool | None = False,
    ) -> tuple[str, tuple[str, ...]]:
        """
        Generate a response grounded with Google Search and return `(text, urls)`.
        """
        try:
            thinking_cfg = self._build_thinking_config(think)
            config = genai_types.GenerateContentConfig(
                tools=[genai_types.Tool(google_search=genai_types.GoogleSearch())],
                thinking_config=thinking_cfg,
            )
            response = self.client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            text = strip_thinking_blocks(response.text or "")
            urls = _extract_grounding_urls(response)
            return text, urls
        except Exception as exc:
            print(f"❌ GeminiAgent Search Error: {exc}")
            raise


class AgentFactory:
    """Factory to create the appropriate agent based on configuration or request override."""

    @staticmethod
    def create_agent(provider: str | None = None) -> BaseAgent:
        """Create and return an agent instance for `gemini` or `ollama`."""
        active_provider = Config.resolve_provider(provider)
        if active_provider == "ollama":
            return OllamaAgent()
        if active_provider == "gemini":
            return GeminiAgent()
        raise ValueError(f"Unsupported LLM provider: {active_provider}")
