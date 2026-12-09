"""
Unit tests for agent thinking controls, `<think>` stripping, and shared-model keep-alive.
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.agents.base import OllamaAgent, strip_thinking_blocks
from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.config import Config
from src.main import main as run_cli_main
from src.utils.pdf_compiler import CompileResult


class TestThinkingControlsAndAgents(unittest.TestCase):
    """Test cases for OllamaAgent, ReasonerAgent, CoderAgent, and shared-model keep-alive."""

    def test_strip_thinking_blocks_removes_multiline_tags(self):
        """Verify inline <think>...</think> blocks are stripped cleanly."""
        raw = "<think>\nStep 1: check rules\nStep 2: verify\n</think>\nFinal Blueprint"
        self.assertEqual(strip_thinking_blocks(raw), "Final Blueprint")
        self.assertEqual(strip_thinking_blocks("Plain output"), "Plain output")

    @patch("src.agents.base.ollama.Client")
    def test_ollama_agent_forwards_think_and_keep_alive_and_strips_think(
        self, mock_client_cls
    ):
        """Verify OllamaAgent forwards think/keep_alive and strips inline think tags."""
        mock_client = MagicMock()
        mock_client.generate.return_value = {
            "response": "<think>internal chain</think>\nStructured output"
        }
        mock_client_cls.return_value = mock_client

        agent = OllamaAgent()
        result = agent.generate(
            prompt="Analyze",
            model_name="qwen3.5:9b",
            think=True,
            keep_alive="5m",
        )

        self.assertEqual(result, "Structured output")
        mock_client.generate.assert_called_once_with(
            model="qwen3.5:9b",
            prompt="Analyze",
            keep_alive="5m",
            options={"num_ctx": Config.OLLAMA_NUM_CTX},
            think=True,
        )

    @patch("src.agents.reasoner.AgentFactory.create_agent")
    def test_reasoner_agent_forwards_language_think_and_keep_alive(self, mock_factory):
        """Verify ReasonerAgent passes target_language, think, and keep_alive."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "Blueprint"
        mock_factory.return_value = mock_llm

        agent = ReasonerAgent(model_name="qwen3.5:9b", think=True)
        output = agent.analyze_and_filter(
            job_description="Embedded Linux Engineer",
            professional_data={"name": "Pedro"},
            strategy="targeted_resume",
            document_type="resume",
            target_language="fr",
            keep_alive="5m",
        )

        self.assertEqual(output, "Blueprint")
        call_kwargs = mock_llm.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:9b")
        self.assertIs(call_kwargs["think"], True)
        self.assertEqual(call_kwargs["keep_alive"], "5m")
        self.assertIn("Target Language: French (fr)", call_kwargs["prompt"])

    @patch("src.agents.coder.AgentFactory.create_agent")
    def test_coder_agent_forwards_language_think_and_keep_alive(self, mock_factory):
        """Verify CoderAgent passes target_language, think=False, and keep_alive=0."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = r"\documentclass{article}"
        mock_factory.return_value = mock_llm

        agent = CoderAgent(model_name="qwen3.5:9b", think=False)
        output = agent.generate_latex(
            filtered_content="Blueprint",
            document_type="resume",
            strategy="targeted_resume",
            target_language="pt-br",
            keep_alive=0,
        )

        self.assertEqual(output, r"\documentclass{article}")
        call_kwargs = mock_llm.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:9b")
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(call_kwargs["keep_alive"], 0)
        self.assertIn(
            "Target Language: Brazilian Portuguese (pt-br)", call_kwargs["prompt"]
        )

    @patch("src.agents.coder.AgentFactory.create_agent")
    def test_coder_agent_fix_latex_forwards_feedback_and_think(self, mock_factory):
        """Verify CoderAgent.fix_latex sends compiler feedback and page count."""
        mock_llm = MagicMock()
        mock_llm.generate.return_value = (
            r"\documentclass{article}\begin{document}Fixed\end{document}"
        )
        mock_factory.return_value = mock_llm

        agent = CoderAgent(model_name="qwen3.5:9b", think=False)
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
        self.assertEqual(call_kwargs["model_name"], "qwen3.5:9b")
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
        mock_db_cls,
        mock_reasoner_cls,
        mock_coder_cls,
        mock_compiler_cls,
        mock_cloudinary_cls,
        mock_github_cls,
    ):
        """Verify Stage 1 keeps weights resident when Reasoner and Coder share a model."""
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
        mock_reasoner.model_name = "qwen3.5:9b"
        mock_reasoner.analyze_and_filter.return_value = "Blueprint"
        mock_reasoner_cls.return_value = mock_reasoner

        mock_coder = MagicMock()
        mock_coder.model_name = "qwen3.5:9b"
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


if __name__ == "__main__":
    unittest.main()
