"""
Base Agent Module.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

import ollama

from src.config import Config

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


def strip_thinking_blocks(text: str) -> str:
    """Remove any inline `<think>...</think>` reasoning blocks from model output."""
    return _THINK_BLOCK_RE.sub("", text).strip()


class BaseAgent(ABC):
    """
    Abstract base class for LLM interactions.
    Ensures that switching between Ollama, Gemini, etc. is straightforward.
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
    Agent implementation for Ollama models.
    """

    def __init__(self):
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
        """Generate response from the Ollama model."""
        try:
            kwargs: dict[str, Any] = {
                "model": model_name,
                "prompt": prompt,
                "keep_alive": keep_alive,
                "options": {
                    "num_ctx": Config.OLLAMA_NUM_CTX
                },  # Configurable context window
            }
            if think is not None:
                kwargs["think"] = think
            if images:
                kwargs["images"] = list(images)

            response = self.client.generate(**kwargs)
            return strip_thinking_blocks(str(response["response"]))
        except Exception as e:
            print(f"❌ OllamaAgent Error: {e}")
            raise


class AgentFactory:
    """Factory to create the appropriate agent based on configuration."""

    @staticmethod
    def create_agent(provider: str = Config.LLM_PROVIDER) -> BaseAgent:
        """Create and return an agent instance."""
        if provider == "ollama":
            return OllamaAgent()

        raise ValueError(f"Unsupported LLM provider: {provider}")
