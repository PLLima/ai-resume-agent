"""
Unit tests for prompt generators, strategy rules, and prompt-doc synchronization.
"""

from pathlib import Path
import re
import unittest

from src.prompts.coder_prompts import get_coder_prompt
from src.prompts.reasoner_prompts import get_reasoner_prompt
from src.prompts.strategy_rules import (
    COVER_LETTER_STRATEGY,
    GENERALIST_ONLINE_RESUME_STRATEGY,
    MASTER_CV_STRATEGY,
    NETWORKING_RESUME_STRATEGY,
    TARGETED_RESUME_STRATEGY,
    get_default_profile_photo,
    get_strategy_rules,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DOC_PATH = REPO_ROOT / "agent-system-prompts.md"


def _extract_xml_block(markdown_text: str, tag_name: str) -> str:
    pattern = rf"<{tag_name}>\n(.*?)\n</{tag_name}>"
    match = re.search(pattern, markdown_text, flags=re.DOTALL)
    if not match:
        raise AssertionError(f"XML block <{tag_name}> not found in documentation.")
    return match.group(1)


class TestStrategyRules(unittest.TestCase):
    """Test cases for strategy rule selection and photo asset defaults."""

    def test_strategy_routing(self):
        """Verify routing for all 5 document strategies and legacy aliases."""
        self.assertEqual(get_strategy_rules("master_cv"), MASTER_CV_STRATEGY.strip())
        self.assertEqual(
            get_strategy_rules("targeted_resume"), TARGETED_RESUME_STRATEGY.strip()
        )
        self.assertEqual(
            get_strategy_rules("networking_resume"),
            NETWORKING_RESUME_STRATEGY.strip(),
        )
        self.assertEqual(
            get_strategy_rules("generalist_online_resume"),
            GENERALIST_ONLINE_RESUME_STRATEGY.strip(),
        )
        self.assertEqual(
            get_strategy_rules("cover_letter", document_type="cover_letter"),
            COVER_LETTER_STRATEGY.strip(),
        )

        # Legacy aliases
        self.assertEqual(
            get_strategy_rules("online_ats"), TARGETED_RESUME_STRATEGY.strip()
        )
        self.assertEqual(
            get_strategy_rules("in_person"), NETWORKING_RESUME_STRATEGY.strip()
        )
        self.assertEqual(
            get_strategy_rules("general"), TARGETED_RESUME_STRATEGY.strip()
        )

    def test_default_profile_photo(self):
        """Verify default profile photo asset selection per strategy."""
        self.assertEqual(get_default_profile_photo("master_cv"), "ProfilePhoto.jpg")
        self.assertEqual(
            get_default_profile_photo("networking_resume"), "ProfilePhoto.jpg"
        )
        self.assertEqual(get_default_profile_photo("in_person"), "ProfilePhoto.jpg")
        self.assertEqual(
            get_default_profile_photo("targeted_resume"), "ProfilePhoto_light.jpg"
        )
        self.assertEqual(
            get_default_profile_photo("generalist_online_resume"),
            "ProfilePhoto_light.jpg",
        )

    def test_generalist_online_privacy_rules(self):
        """Verify generalist_online_resume enforces public privacy and metadata rules."""
        rules = get_strategy_rules("generalist_online_resume")
        self.assertIn("5. Public Privacy & Data Minimization (CRITICAL):", rules)
        self.assertIn("NEVER include `contact.phone` anywhere in the document.", rules)
        self.assertIn("`contact@pllima.com`", rules)
        self.assertIn("`website`, `linkedin`, and `github`", rules)
        self.assertIn("`Paris Area, France` [EN]", rules)
        self.assertIn("`Région parisienne, France` [FR]", rules)
        self.assertIn("`Região de Paris, França` [PT-BR]", rules)
        self.assertIn("country-only (`France` / `França`)", rules)
        self.assertIn(r"\pdfinfoomitdate=1", rules)
        self.assertIn(r"\pdfsuppressptexinfo=-1", rules)
        self.assertIn(r"\ifdefined\pdftrailerid\pdftrailerid{}\fi", rules)
        self.assertIn("pdfcreator={}, pdfproducer={}", rules)

    def test_all_strategies_include_pdf_metadata_hygiene(self):
        """Verify all 5 strategies require PDF metadata sanitization."""
        strategies = [
            ("master_cv", "resume"),
            ("targeted_resume", "resume"),
            ("networking_resume", "resume"),
            ("generalist_online_resume", "resume"),
            ("cover_letter", "cover_letter"),
        ]
        for strategy, doc_type in strategies:
            rules = get_strategy_rules(strategy, document_type=doc_type)
            self.assertIn(r"\pdfinfoomitdate=1", rules)
            self.assertIn(r"\pdfsuppressptexinfo=-1", rules)
            self.assertIn(r"\ifdefined\pdftrailerid\pdftrailerid{}\fi", rules)
            self.assertIn("pdfcreator={}, pdfproducer={}", rules)

    def test_exact_sync_with_agent_system_prompts_doc(self):
        """Verify zero drift between agent-system-prompts.md and Python prompt constants."""
        if not PROMPTS_DOC_PATH.exists():
            self.skipTest("agent-system-prompts.md not available in environment.")

        doc_text = PROMPTS_DOC_PATH.read_text(encoding="utf-8")
        expected_blocks = {
            "strategy_rules_master_cv": MASTER_CV_STRATEGY.strip(),
            "strategy_rules_targeted_resume": TARGETED_RESUME_STRATEGY.strip(),
            "strategy_rules_networking_resume": NETWORKING_RESUME_STRATEGY.strip(),
            "strategy_rules_generalist_online_resume": (
                GENERALIST_ONLINE_RESUME_STRATEGY.strip()
            ),
            "strategy_rules_cover_letter": COVER_LETTER_STRATEGY.strip(),
        }
        for tag, constant_value in expected_blocks.items():
            self.assertEqual(_extract_xml_block(doc_text, tag), constant_value)

        coder_template = _extract_xml_block(doc_text, "coder_base_prompt")
        rendered_coder = get_coder_prompt(
            filtered_content="BLUEPRINT_CONTENT",
            document_type="resume",
            strategy="generalist_online_resume",
        )
        expected_coder = (
            coder_template.replace("{document_type}", "resume")
            .replace("{profile_photo_filename}", "ProfilePhoto_light.jpg")
            .replace("{strategy_rules}", GENERALIST_ONLINE_RESUME_STRATEGY.strip())
            .replace("{filtered_content}", "BLUEPRINT_CONTENT")
        )
        self.assertEqual(rendered_coder, expected_coder)


class TestPromptGenerators(unittest.TestCase):
    """Test cases for Coder and Reasoner prompt construction."""

    def test_coder_prompt_defaults(self):
        """Verify coder prompt incorporates default photo, metadata hygiene, and strategy."""
        prompt = get_coder_prompt(
            filtered_content="Candidate Content",
            document_type="resume",
            strategy="targeted_resume",
        )
        expected_photo_line = (
            "Profile Photo Asset (use ONLY when the active strategy requires a photo): "
            "ProfilePhoto_light.jpg"
        )
        self.assertIn(expected_photo_line, prompt)
        self.assertIn("Always include PDF metadata sanitization in the preamble", prompt)
        self.assertIn(r"\pdfinfoomitdate=1", prompt)
        self.assertIn(r"\pdfsuppressptexinfo=-1", prompt)
        self.assertIn(r"\ifdefined\pdftrailerid\pdftrailerid{}\fi", prompt)
        self.assertIn("Strategy Rules for Targeted Resumes (ATS/Online):", prompt)
        self.assertIn("Candidate Content", prompt)
        self.assertIn("LaTeX resume", prompt)

    def test_coder_prompt_custom_photo(self):
        """Verify coder prompt uses explicitly provided photo asset."""
        prompt = get_coder_prompt(
            filtered_content="Content",
            document_type="resume",
            strategy="targeted_resume",
            profile_photo_filename="ProfilePhoto.jpg",
        )
        expected_photo_line = (
            "Profile Photo Asset (use ONLY when the active strategy requires a photo): "
            "ProfilePhoto.jpg"
        )
        self.assertIn(expected_photo_line, prompt)

    def test_reasoner_prompt_cardinality(self):
        """Verify reasoner prompt contains blueprint directives including cardinality."""
        prompt = get_reasoner_prompt(
            job_description="Senior Linux Engineer",
            professional_data={"name": "Test User"},
            strategy="targeted_resume",
        )
        self.assertIn("Senior Linux Engineer", prompt)
        self.assertIn(
            "STRICTLY obey any `[TARGET MATCH]` cardinality caps and total entry limits",
            prompt,
        )
        self.assertIn("[TARGET MATCH]", prompt)
        self.assertIn("[SECONDARY ENTRY]", prompt)


if __name__ == "__main__":
    unittest.main()
