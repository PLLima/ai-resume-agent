"""
Unit tests for hybrid Cloud (Gemini) and Local (Ollama) agents, thinking controls,
`<think>` stripping, Ollama resource bounds, and CLI PII shielding.
"""

import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from google.genai import types as genai_types

from src.agents.base import (
    AgentFactory,
    GeminiAgent,
    OllamaAgent,
    strip_thinking_blocks,
)
from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.config import Config
from src.main import main as run_cli_main
from src.utils.pdf_compiler import CompileResult
from src.utils.pii_shield import EMAIL_PLACEHOLDER, PHONE_PLACEHOLDER


class TestThinkingControlsAndAgents(unittest.TestCase):
    """Test cases for OllamaAgent, GeminiAgent, ReasonerAgent, CoderAgent, and CLI."""

    def test_strip_thinking_blocks_removes_multiline_tags(self) -> None:
        """Verify inline <think>...</think> blocks are stripped cleanly."""
        raw = "<think>\nStep 1: check rules\nStep 2: verify\n</think>\nFinal Blueprint"
        self.assertEqual(strip_thinking_blocks(raw), "Final Blueprint")
        self.assertEqual(strip_thinking_blocks("Plain output"), "Plain output")

    @patch("src.agents.base.ollama.Client")
    def test_ollama_agent_forwards_think_keep_alive_and_resource_bounds(
        self, mock_client_cls: MagicMock
    ) -> None:
        """Verify OllamaAgent forwards num_ctx, num_thread, think, and keep_alive."""
        mock_client = MagicMock()
        mock_client.generate.return_value = {
            "response": "<think>internal chain</think>\nStructured output"
        }
        mock_client_cls.return_value = mock_client

        agent = OllamaAgent()
        result = agent.generate(
            prompt="Analyze",
            model_name="qwen3.5:4b",
            think=True,
            keep_alive="0",
        )

        self.assertEqual(result, "Structured output")
        mock_client.generate.assert_called_once_with(
            model="qwen3.5:4b",
            prompt="Analyze",
            keep_alive="0",
            options={
                "num_ctx": Config.OLLAMA_NUM_CTX,
                "num_thread": Config.OLLAMA_NUM_THREADS,
            },
            think=True,
        )

    def test_gemini_agent_rejects_missing_api_key(self) -> None:
        """Verify GeminiAgent raises a descriptive ValueError when key is empty."""
        with self.assertRaises(ValueError):
            GeminiAgent(api_key="   ")

    @patch("src.agents.base.genai.Client")
    def test_gemini_agent_maps_thinking_levels_and_multimodal_images(
        self, mock_genai_client_cls: MagicMock
    ) -> None:
        """Verify GeminiAgent configures ThinkingLevel and MIME-typed image parts."""
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Structured Gemini output",
            candidates=[],
        )
        mock_genai_client_cls.return_value = mock_client

        agent = GeminiAgent(api_key="test-key")
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        jpeg_b64 = "data:image/jpeg;base64," + base64.b64encode(
            b"\xff\xd8\xff\xe0" + b"\x00" * 8
        ).decode("ascii")

        output = agent.generate(
            prompt="Extract posting",
            model_name="gemini-4-hydrogen",
            think=True,
            images=[png_bytes, jpeg_b64],
        )

        self.assertEqual(output, "Structured Gemini output")
        call_kwargs = mock_client.models.generate_content.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-4-hydrogen")
        self.assertEqual(
            call_kwargs["config"].thinking_config.thinking_level,
            genai_types.ThinkingLevel.HIGH,
        )
        parts = call_kwargs["contents"].parts
        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[0].text, "Extract posting")
        self.assertEqual(parts[1].inline_data.mime_type, "image/png")
        self.assertEqual(parts[2].inline_data.mime_type, "image/jpeg")

        # Verify think=False maps to ThinkingLevel.LOW
        agent.generate(
            prompt="Write LaTeX",
            model_name="gemini-4-hydrogen",
            think=False,
        )
        low_kwargs = mock_client.models.generate_content.call_args.kwargs
        self.assertEqual(
            low_kwargs["config"].thinking_config.thinking_level,
            genai_types.ThinkingLevel.LOW,
        )

    @patch("src.agents.base.genai.Client")
    def test_gemini_agent_generate_with_search_extracts_grounding_urls(
        self, mock_genai_client_cls: MagicMock
    ) -> None:
        """Verify Google Search grounding attaches tool and deduplicates citation URLs."""
        mock_client = MagicMock()
        mock_response = SimpleNamespace(
            text='{"company_type": "startup"}',
            candidates=[
                SimpleNamespace(
                    grounding_metadata=SimpleNamespace(
                        grounding_chunks=[
                            SimpleNamespace(
                                web=SimpleNamespace(uri="https://mistral.ai/about")
                            ),
                            SimpleNamespace(
                                web=SimpleNamespace(uri="https://mistral.ai/about")
                            ),
                            SimpleNamespace(
                                web=SimpleNamespace(
                                    uri="https://en.wikipedia.org/wiki/Mistral_AI"
                                )
                            ),
                            SimpleNamespace(web=None),
                        ]
                    )
                )
            ],
        )
        mock_client.models.generate_content.return_value = mock_response
        mock_genai_client_cls.return_value = mock_client

        agent = GeminiAgent(api_key="test-key")
        text, urls = agent.generate_with_search(
            prompt="Research Mistral AI",
            model_name="gemini-4-hydrogen",
            think=False,
        )

        self.assertEqual(text, '{"company_type": "startup"}')
        self.assertEqual(
            urls,
            (
                "https://mistral.ai/about",
                "https://en.wikipedia.org/wiki/Mistral_AI",
            ),
        )
        call_kwargs = mock_client.models.generate_content.call_args.kwargs
        self.assertEqual(len(call_kwargs["config"].tools), 1)
        self.assertIsNotNone(call_kwargs["config"].tools[0].google_search)

    @patch("src.agents.base.genai.Client")
    @patch("src.agents.base.ollama.Client")
    def test_agent_factory_creates_gemini_and_ollama_and_rejects_unknown(
        self,
        _mock_ollama_client: MagicMock,
        _mock_genai_client: MagicMock,
    ) -> None:
        """Verify AgentFactory instantiates both providers and rejects invalid names."""
        with patch.object(Config, "GEMINI_API_KEY", "test-key"):
            self.assertIsInstance(AgentFactory.create_agent("gemini"), GeminiAgent)
        self.assertIsInstance(AgentFactory.create_agent("ollama"), OllamaAgent)
        with self.assertRaises(ValueError):
            AgentFactory.create_agent("unknown-provider")

    @patch("src.agents.reasoner.AgentFactory.create_agent")
    def test_reasoner_agent_forwards_language_think_and_keep_alive(
        self, mock_factory: MagicMock
    ) -> None:
        """Verify ReasonerAgent resolves provider model and passes prompt arguments."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "Blueprint"
        mock_factory.return_value = mock_llm

        agent = ReasonerAgent(model_name="qwen3.5:4b", think=True, provider="ollama")
        output = agent.analyze_and_filter(
            job_description="Embedded Linux Engineer",
            professional_data={"name": "Pedro"},
            strategy="targeted_resume",
            document_type="resume",
            target_language="fr",
            keep_alive="5m",
        )

        self.assertEqual(output, "Blueprint")
        mock_factory.assert_called_once_with("ollama")
        call_kwargs = mock_llm.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:4b")
        self.assertIs(call_kwargs["think"], True)
        self.assertEqual(call_kwargs["keep_alive"], "5m")
        self.assertIn("Target Language: French (fr)", call_kwargs["prompt"])

        gemini_reasoner = ReasonerAgent(provider="gemini")
        self.assertEqual(gemini_reasoner.model_name, Config.GEMINI_REASONER_MODEL)

    @patch("src.agents.coder.AgentFactory.create_agent")
    def test_coder_agent_forwards_language_think_and_keep_alive(
        self, mock_factory: MagicMock
    ) -> None:
        """Verify CoderAgent passes target_language, think=False, and keep_alive=0."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = r"\documentclass{article}"
        mock_factory.return_value = mock_llm

        agent = CoderAgent(model_name="qwen3.5:4b", think=False, provider="ollama")
        output = agent.generate_latex(
            filtered_content="Blueprint",
            document_type="resume",
            strategy="targeted_resume",
            target_language="pt-br",
            keep_alive=0,
        )

        self.assertEqual(output, r"\documentclass{article}")
        mock_factory.assert_called_once_with("ollama")
        call_kwargs = mock_llm.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:4b")
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(call_kwargs["keep_alive"], 0)
        self.assertIn(
            "Target Language: Brazilian Portuguese (pt-br)", call_kwargs["prompt"]
        )

        gemini_coder = CoderAgent(provider="gemini")
        self.assertEqual(gemini_coder.model_name, Config.GEMINI_CODER_MODEL)

    @patch("src.agents.coder.AgentFactory.create_agent")
    def test_coder_agent_fix_latex_forwards_feedback_and_think(
        self, mock_factory: MagicMock
    ) -> None:
        """Verify CoderAgent.fix_latex sends compiler feedback and page count."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = (
            r"\documentclass{article}\begin{document}Fixed\end{document}"
        )
        mock_factory.return_value = mock_llm

        agent = CoderAgent(model_name="qwen3.5:4b", think=False, provider="ollama")
        repaired = agent.fix_latex(
            broken_latex=r"\documentclass{article}\begin{document}\oops\end{document}",
            error_feedback="Line 1: Undefined control sequence \\oops",
            strategy="targeted_resume",
            target_language="fr",
            page_count=2,
            keep_alive=0,
        )

        self.assertIn("Fixed", repaired)
        call_kwargs = mock_llm.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:4b")
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(call_kwargs["keep_alive"], 0)
        self.assertIn("French (fr)", call_kwargs["prompt"])
        self.assertIn("Current Compiled Page Count: 2", call_kwargs["prompt"])
        self.assertIn("Undefined control sequence", call_kwargs["prompt"])

    @patch("src.main.GitHubDeployClient")
    @patch("src.main.CloudinaryClient")
    @patch("src.main.PDFCompiler")
    @patch("src.main.CoderAgent")
    @patch("src.main.ReasonerAgent")
    @patch("src.main.DatabaseClient")
    def test_main_keeps_shared_model_warm_between_stages(
        self,
        mock_db_cls: MagicMock,
        mock_reasoner_cls: MagicMock,
        mock_coder_cls: MagicMock,
        mock_compiler_cls: MagicMock,
        mock_cloudinary_cls: MagicMock,
        mock_github_cls: MagicMock,
    ) -> None:
        """Verify Stage 1 keeps Ollama weights warm when Reasoner and Coder share a model."""
        mock_cloudinary = MagicMock()
        mock_cloudinary.is_configured.return_value = False
        mock_cloudinary_cls.return_value = mock_cloudinary

        mock_github = MagicMock()
        mock_github.is_configured.return_value = False
        mock_github_cls.return_value = mock_github

        mock_db = MagicMock()
        mock_db.get_professional_data.return_value = {
            "_id": "prof-1",
            "name": "Pedro",
            "location": {"en": "Paris Area, France", "fr": "Région parisienne, France"},
        }
        mock_db.save_resume.return_value = "resume-1"
        mock_db_cls.return_value = mock_db

        mock_reasoner = MagicMock()
        mock_reasoner.model_name = "qwen3.5:4b"
        mock_reasoner.analyze_and_filter.return_value = "Blueprint"
        mock_reasoner_cls.return_value = mock_reasoner

        mock_coder = MagicMock()
        mock_coder.model_name = "qwen3.5:4b"
        mock_coder.generate_latex.return_value = r"\documentclass{article}"
        mock_coder_cls.return_value = mock_coder

        mock_compiler = MagicMock()
        mock_compiler.compile_detailed.return_value = CompileResult(
            success=True,
            pdf_path="output/resumes/fr/doc.pdf",
            tex_path="output/resumes/fr/doc.tex",
            sanitized_latex=r"\documentclass{article}",
            log_output="",
            diagnostics=(),
            page_count=1,
            page_overflow=False,
        )
        mock_compiler_cls.return_value = mock_compiler

        with tempfile.TemporaryDirectory() as tmp_dir:
            jd_path = Path(tmp_dir) / "jd.txt"
            jd_path.write_text("Seeking Embedded Linux Engineer (C/C++).", encoding="utf-8")
            with patch(
                "sys.argv",
                [
                    "main.py",
                    "resume",
                    "fr",
                    "--strategy",
                    "master_cv",
                    "--provider",
                    "ollama",
                    "--jd-file",
                    str(jd_path),
                ],
            ):
                run_cli_main()

        reasoner_kwargs = mock_reasoner.analyze_and_filter.call_args.kwargs
        self.assertEqual(reasoner_kwargs["target_language"], "fr")
        self.assertEqual(reasoner_kwargs["keep_alive"], Config.OLLAMA_KEEP_ALIVE)
        self.assertIn(
            "Seeking Embedded Linux Engineer (C/C++).",
            reasoner_kwargs["job_description"],
        )

        coder_kwargs = mock_coder.generate_latex.call_args.kwargs
        self.assertEqual(coder_kwargs["target_language"], "fr")
        self.assertEqual(coder_kwargs["keep_alive"], 0)

        saved_doc = mock_db.save_resume.call_args.args[0]
        self.assertEqual(
            saved_doc["finalOutput"]["rawLatexCode"], r"\documentclass{article}"
        )
        self.assertEqual(saved_doc["finalOutput"]["latexPromptContext"], "Blueprint")

    @patch("src.main.GitHubDeployClient")
    @patch("src.main.CloudinaryClient")
    @patch("src.main.PDFCompiler")
    @patch("src.main.CoderAgent")
    @patch("src.main.ReasonerAgent")
    @patch("src.main.DatabaseClient")
    def test_main_shields_and_restores_pii_for_gemini_provider(
        self,
        mock_db_cls: MagicMock,
        mock_reasoner_cls: MagicMock,
        mock_coder_cls: MagicMock,
        mock_compiler_cls: MagicMock,
        mock_cloudinary_cls: MagicMock,
        mock_github_cls: MagicMock,
    ) -> None:
        """Verify CLI masks PII before Gemini calls and restores it before compile/save."""
        mock_cloudinary = MagicMock()
        mock_cloudinary.is_configured.return_value = False
        mock_cloudinary_cls.return_value = mock_cloudinary

        mock_github = MagicMock()
        mock_github.is_configured.return_value = False
        mock_github_cls.return_value = mock_github

        mock_db = MagicMock()
        mock_db.get_professional_data.return_value = {
            "_id": "prof-1",
            "name": "Pedro",
            "contact": {
                "phone": "+33 6 12 34 56 78",
                "email": "contact@pllima.com",
            },
        }
        mock_db.save_resume.return_value = "resume-gemini-1"
        mock_db_cls.return_value = mock_db

        mock_reasoner = MagicMock()
        mock_reasoner.model_name = "gemini-4-hydrogen"
        mock_reasoner.analyze_and_filter.return_value = (
            f"Contact: {PHONE_PLACEHOLDER} | {EMAIL_PLACEHOLDER}"
        )
        mock_reasoner_cls.return_value = mock_reasoner

        mock_coder = MagicMock()
        mock_coder.model_name = "gemini-4-hydrogen"
        mock_coder.generate_latex.return_value = (
            f"\\documentclass{{article}}\\begin{{document}}"
            f"{PHONE_PLACEHOLDER} / {EMAIL_PLACEHOLDER}\\end{{document}}"
        )
        mock_coder_cls.return_value = mock_coder

        mock_compiler = MagicMock()
        mock_compiler.compile_detailed.side_effect = lambda tex, **_kw: CompileResult(
            success=True,
            pdf_path="output/resumes/en/doc.pdf",
            tex_path="output/resumes/en/doc.tex",
            sanitized_latex=tex,
            log_output="",
            diagnostics=(),
            page_count=1,
            page_overflow=False,
        )
        mock_compiler_cls.return_value = mock_compiler

        with patch(
            "sys.argv",
            ["main.py", "resume", "en", "--provider", "gemini"],
        ):
            run_cli_main()

        sent_prof = mock_reasoner.analyze_and_filter.call_args.kwargs[
            "professional_data"
        ]
        self.assertEqual(sent_prof["contact"]["phone"], PHONE_PLACEHOLDER)
        self.assertEqual(sent_prof["contact"]["email"], EMAIL_PLACEHOLDER)

        compiled_tex = mock_compiler.compile_detailed.call_args.args[0]
        self.assertIn("+33 6 12 34 56 78", compiled_tex)
        self.assertIn("contact@pllima.com", compiled_tex)
        self.assertNotIn(PHONE_PLACEHOLDER, compiled_tex)

        saved_doc = mock_db.save_resume.call_args.args[0]
        self.assertIn(
            "+33 6 12 34 56 78", saved_doc["finalOutput"]["latexPromptContext"]
        )
        self.assertNotIn(
            PHONE_PLACEHOLDER, saved_doc["finalOutput"]["latexPromptContext"]
        )


if __name__ == "__main__":
    unittest.main()
