"""
Unit tests for prompt generators, strategy rules, and prompt-doc synchronization.
"""

import json
import re
import unittest
from pathlib import Path

from src.prompts.coder_prompts import get_coder_prompt, get_coder_retry_prompt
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
        self.assertIsNone(
            get_default_profile_photo("targeted_resume", document_type="cover_letter")
        )
        self.assertIsNone(
            get_default_profile_photo("master_cv", document_type="cover_letter")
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

    def test_candidate_name_black_color_standardization(self):
        """Verify candidate name is rendered in black (no primary color) across all strategies."""
        resume_strategies = (
            "master_cv",
            "generalist_online_resume",
            "targeted_resume",
            "networking_resume",
        )
        for strategy in resume_strategies:
            rules = get_strategy_rules(strategy)
            self.assertIn(r"strictly in standard black (`\textbf{...}`)", rules)
            self.assertIn(
                r"NEVER apply `\color{primary}` or `\textcolor{primary}{...}` "
                "to the candidate's name",
                rules,
            )
            self.assertIn(
                "reserve `primary` exclusively for section headings, section rules, "
                "and the circular profile photo border",
                rules,
            )

            coder_prompt = get_coder_prompt(
                filtered_content="Candidate Content",
                document_type="resume",
                strategy=strategy,
            )
            self.assertIn(
                r"Always render the candidate's full name in the document header "
                r"in standard black (`\textbf{...}`)",
                coder_prompt,
            )
            self.assertIn(
                r"NEVER apply `\color{primary}` or `\textcolor{primary}{...}` "
                "to the candidate's name",
                coder_prompt,
            )

    def test_target_language_alphabetical_sorting_directives(self):
        """Verify all 4 resume strategies enforce target-language alphabetical sorting."""
        resume_strategies = (
            "master_cv",
            "targeted_resume",
            "networking_resume",
            "generalist_online_resume",
        )
        required_snippets = (
            "strict case-insensitive alphabetical sorting IN THE TARGET LANGUAGE",
            "AND the Spoken Languages list",
            "`C, C#, C++`",
            "`English, French, Portuguese` (EN)",
            "`anglais, français, portugais` (FR)",
            "`Francês, Inglês, Português` (PT-BR)",
            (
                "`apprentissage automatique, architecture de systèmes, "
                "bases de données relationnelles, ...`"
            ),
            (
                "`Aprendizado de Máquina, Arquitetura de Sistemas, "
                "Bancos de Dados Relacionais, ...`"
            ),
        )
        for strategy in resume_strategies:
            rules = get_strategy_rules(strategy)
            self.assertNotIn("based on their English translation", rules)
            for snippet in required_snippets:
                self.assertIn(snippet, rules)

    def test_master_cv_anti_chronological_achievements(self):
        """Verify master_cv Rule 8 includes achievements sorted by dateIssued descending."""
        rules = get_strategy_rules("master_cv")
        self.assertIn(
            "Sort all `education`, `projects`, `experiences`, `volunteering`, "
            "and `achievements` entries in strict anti-chronological order",
            rules,
        )
        self.assertIn("newest `dateIssued` descending for `achievements`", rules)

    def test_generalist_online_non_redundant_achievements(self):
        """Verify generalist_online_resume Rule 2 enforces up to 3 non-redundant achievements."""
        rules = get_strategy_rules("generalist_online_resume")
        self.assertIn("up to 3 non-redundant achievements", rules)
        self.assertIn(
            "excluding awards already stated in Education's `resumeDescription`, "
            "such as the BRAFITEC scholarship",
            rules,
        )

    def test_exact_sync_with_agent_system_prompts_doc(self):
        """Verify zero drift between agent-system-prompts.md and Python prompt constants."""
        if not PROMPTS_DOC_PATH.exists():
            self.skipTest("agent-system-prompts.md not available in environment.")

        doc_text = PROMPTS_DOC_PATH.read_text(encoding="utf-8")
        self.assertIn("**Baseline Document Singleton Retention:**", doc_text)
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
            target_language="fr",
        )
        expected_coder = (
            coder_template.replace("{document_type}", "resume")
            .replace("{target_language}", "French (fr)")
            .replace("{profile_photo_filename}", "ProfilePhoto_light.jpg")
            .replace("{strategy_rules}", GENERALIST_ONLINE_RESUME_STRATEGY.strip())
            .replace("{filtered_content}", "BLUEPRINT_CONTENT")
        )
        self.assertEqual(rendered_coder, expected_coder)

        reasoner_template = _extract_xml_block(doc_text, "reasoner_base_prompt")
        sample_prof = {"name": "Test"}
        rendered_reasoner = get_reasoner_prompt(
            job_description="JD_TEXT",
            professional_data=sample_prof,
            strategy="targeted_resume",
            target_language="pt-br",
        )
        expected_reasoner = (
            reasoner_template.replace("{job_description}", "JD_TEXT")
            .replace("{target_language}", "Brazilian Portuguese (pt-br)")
            .replace("{strategy_rules}", TARGETED_RESUME_STRATEGY.strip(), 1)
            .replace(
                "{professional_data}",
                json.dumps(sample_prof, ensure_ascii=False, default=str),
            )
        )
        self.assertEqual(rendered_reasoner, expected_reasoner)

        reasoner_cl_template = _extract_xml_block(
            doc_text, "reasoner_cover_letter_prompt"
        )
        rendered_cl_reasoner = get_reasoner_prompt(
            job_description="CL_JD_TEXT",
            professional_data=sample_prof,
            strategy="targeted_resume",
            document_type="cover_letter",
            target_language="en",
        )
        expected_cl_reasoner = (
            reasoner_cl_template.replace("{job_description}", "CL_JD_TEXT")
            .replace("{target_language}", "English (en)")
            .replace("{strategy_rules}", COVER_LETTER_STRATEGY.strip(), 1)
            .replace(
                "{professional_data}",
                json.dumps(sample_prof, ensure_ascii=False, default=str),
            )
        )
        self.assertEqual(rendered_cl_reasoner, expected_cl_reasoner)

        retry_template = _extract_xml_block(doc_text, "coder_retry_prompt")
        rendered_retry = get_coder_retry_prompt(
            broken_latex=r"\documentclass{article}",
            error_feedback="Line 12: Undefined control sequence.",
            document_type="resume",
            strategy="targeted_resume",
            target_language="fr",
            page_count=2,
        )
        expected_page_note = (
            "Current Compiled Page Count: 2 "
            "(tighten vertical spacing or trim bullet length to fit strictly on 1 page "
            "if required by the strategy)."
        )
        expected_retry = (
            retry_template.replace("{document_type}", "resume")
            .replace("{target_language}", "French (fr)")
            .replace("{profile_photo_filename}", "ProfilePhoto_light.jpg")
            .replace("{page_note}", expected_page_note)
            .replace("{error_feedback}", "Line 12: Undefined control sequence.")
            .replace("{strategy_rules}", TARGETED_RESUME_STRATEGY.strip())
            .replace("{broken_latex}", r"\documentclass{article}")
        )
        self.assertEqual(rendered_retry, expected_retry)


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
        self.assertIn("Target Language: English (en)", prompt)
        self.assertIn('{"name": "Test User"}', prompt)
        self.assertIn(
            "STRICTLY obey any `[TARGET MATCH]` cardinality caps",
            prompt,
        )
        self.assertIn("[TARGET MATCH]", prompt)
        self.assertIn("[SECONDARY ENTRY]", prompt)
        self.assertIn("ONLY the candidate's latest/highest education level", prompt)
        self.assertIn("[Why?](#why", prompt)

    def test_one_page_strategies_restrict_education_to_latest_level(self):
        """Verify 1-page resume strategies omit high-school/technical diplomas."""
        for strategy in (
            "targeted_resume",
            "networking_resume",
            "generalist_online_resume",
        ):
            rules = get_strategy_rules(strategy)
            self.assertIn("latest/highest education level", rules)
            self.assertIn("omit", rules.lower())

        coder_prompt = get_coder_prompt(
            filtered_content="Blueprint [Why?](#why \"Picked for C++\")",
            document_type="resume",
            strategy="generalist_online_resume",
        )
        self.assertIn("NEVER print them verbatim in the final LaTeX output", coder_prompt)

    def test_prompts_propagate_target_language_labels(self):
        """Verify Reasoner and Coder prompts format explicit target language labels."""
        for raw_lang, expected_label in (
            ("en", "English (en)"),
            ("fr", "French (fr)"),
            ("pt-br", "Brazilian Portuguese (pt-br)"),
            ("pt", "Brazilian Portuguese (pt-br)"),
        ):
            reasoner_prompt = get_reasoner_prompt(
                job_description="Systems Engineer",
                professional_data={"name": "Álvaro"},
                strategy="master_cv",
                target_language=raw_lang,
            )
            self.assertIn(f"Target Language: {expected_label}", reasoner_prompt)
            self.assertIn(
                f"produce the structured blueprint strictly in {expected_label}",
                reasoner_prompt,
            )
            # Non-ASCII characters preserved cleanly in UTF-8 JSON
            self.assertIn('"Álvaro"', reasoner_prompt)

            coder_prompt = get_coder_prompt(
                filtered_content="Blueprint",
                document_type="resume",
                strategy="master_cv",
                target_language=raw_lang,
            )
            self.assertIn(f"Target Language: {expected_label}", coder_prompt)
            self.assertIn(f"written strictly in {expected_label}", coder_prompt)

    def test_coder_retry_prompt_includes_feedback_and_page_context(self):
        """Verify retry prompt includes compiler errors, page note, and black-name rule."""
        prompt = get_coder_retry_prompt(
            broken_latex=r"\documentclass{article}\begin{document}\bad\end{document}",
            error_feedback="Line 1: Undefined control sequence \\bad",
            document_type="resume",
            strategy="networking_resume",
            target_language="en",
            page_count=None,
        )
        self.assertIn("Line 1: Undefined control sequence \\bad", prompt)
        self.assertIn("Current Compiled Page Count: unknown", prompt)
        self.assertIn("ProfilePhoto.jpg", prompt)
        self.assertIn(r"standard black (`\textbf{...}`)", prompt)

    def test_cover_letter_prompts_forbid_profile_photos(self):
        """Verify cover letters never receive a profile photo even if one is passed."""
        gen_prompt = get_coder_prompt(
            filtered_content="Letter points",
            document_type="cover_letter",
            strategy="targeted_resume",
            profile_photo_filename="ProfilePhoto.jpg",
            target_language="en",
        )
        self.assertIn(
            "NONE (Cover letters NEVER include a profile photo)", gen_prompt
        )
        self.assertIn("NEVER include a profile photograph", gen_prompt)

        retry_prompt = get_coder_retry_prompt(
            broken_latex=r"\documentclass{article}",
            error_feedback="Fix spacing",
            document_type="cover_letter",
            strategy="targeted_resume",
            profile_photo_filename="ProfilePhoto_light.jpg",
        )
        self.assertIn(
            "NONE (Cover letters NEVER include a profile photo)", retry_prompt
        )

    def test_coder_prompts_enforce_canonical_crimson_visual_identity(self):
        """
        Verify Coder generation and retry prompts enforce crimson RGB palette
        and layout macros.
        """
        gen_prompt = get_coder_prompt(
            filtered_content="Blueprint",
            document_type="resume",
            strategy="master_cv",
            target_language="en",
        )
        self.assertIn(r"\definecolor{primary}{RGB}{165, 39, 51}", gen_prompt)
        self.assertIn(r"\definecolor{secondary}{RGB}{211, 69, 83}", gen_prompt)
        self.assertIn(r"\definecolor{darkgray}{RGB}{85, 85, 85}", gen_prompt)
        self.assertIn(r"\makebox[\linewidth][s]", gen_prompt)
        self.assertIn(r"\includegraphics[height=1.4cm]{Signature.pdf}", gen_prompt)
        self.assertIn("NEVER use blue or arbitrary accent colors", gen_prompt)

        retry_prompt = get_coder_retry_prompt(
            broken_latex=r"\documentclass{article}",
            error_feedback="Fix margin",
        )
        self.assertIn(r"\definecolor{primary}{RGB}{165, 39, 51}", retry_prompt)

    def test_reasoner_cover_letter_prompt_builds_narrative_blueprint_not_resume(self):
        """
        Verify cover_letter Reasoner prompt requests a paragraph-by-paragraph narrative
        blueprint grounded in employer hooks rather than resume sections or [TARGET MATCH] lists.
        """
        prompt = get_reasoner_prompt(
            job_description="Quantitative Research Risk Analyst at JPMorganChase",
            professional_data={"name": "Pedro Lima"},
            strategy="targeted_resume",
            document_type="cover_letter",
            target_language="en",
        )
        self.assertIn("Cover Letter Narrative Blueprint", prompt)
        self.assertIn("Paragraph-by-Paragraph Narrative Plan", prompt)
        self.assertIn("Employer Hooks & Alignment Thesis", prompt)
        self.assertIn("[Why?](#why", prompt)
        self.assertIn("NEVER output resume sections", prompt)
        self.assertIn("NEVER emit `[TARGET MATCH]` or `[SECONDARY ENTRY]` tags", prompt)
        self.assertNotIn("Which `educations`, `experiences`, `projects`", prompt)

    def test_prompts_align_with_gold_standard_resume_and_cover_letter_rules(self):
        """Verify canonical section order, mailto header, bold rules, and dates."""
        for strat in ("targeted_resume", "networking_resume", "generalist_online_resume"):
            rules = get_strategy_rules(strat)
            self.assertIn("Professional Summary", rules)
            self.assertIn("NEVER `Professional Objective`", rules)
            self.assertIn("immediately after `Education`", rules)
            self.assertIn("use '**word**' for bold ('\\textbf{word}')", rules)
            self.assertIn("and '*word*' for italic ('\\textit{word}')", rules)
            self.assertIn("Expected: Jun 2027", rules)
            self.assertIn("abbreviated month names", rules)

        coder_resume = get_coder_prompt(
            filtered_content="Blueprint",
            document_type="resume",
            strategy="targeted_resume",
        )
        self.assertIn(r"\href{mailto:<email>}{<email>}", coder_resume)
        self.assertIn("CANDIDATEEMAILTOKEN", coder_resume)
        self.assertIn(r"\hfill\textit{\footnotesize * Additional projects", coder_resume)
        self.assertIn("Positional arguments are FIXED", coder_resume)

        cl_rules = get_strategy_rules("targeted_resume", document_type="cover_letter")
        self.assertIn("NO `fontawesome5` icons", cl_rules)
        self.assertIn("ONLY line 1 (team/department name)", cl_rules)
        self.assertIn("NEVER bare `\\today`", cl_rules)
        self.assertIn("use '**word**' for bold ('\\textbf{word}')", cl_rules)

        reasoner_resume = get_reasoner_prompt(
            job_description="Quant Analyst",
            professional_data={"name": "Pedro"},
            strategy="targeted_resume",
        )
        self.assertIn("NEVER condense, truncate, or strip `**bold**` markers", reasoner_resume)
        self.assertIn("Expected: Jun 2027", reasoner_resume)

    def test_backlog_formatting_rules_cover_all_resume_tiers(self) -> None:
        """
        Verify BACKLOG_FIXES Section 3-4 directives: Professional Summary titling and
        indentation, SEEKING headline isolation, focusAreas ban, Education start-date
        removal, unbreakable dates, YYYY \\& YYYY achievements, black topic hyperlinks,
        French bullet labels, and `\\textbar` header separators.
        """
        master = get_strategy_rules("master_cv")
        self.assertIn("NEVER bare `Summary`", master)
        self.assertIn("`Resumo Profissional` [PT-BR]", master)
        self.assertIn("NEVER include or prepend `startDate`", master)
        self.assertIn("NEVER write `Sep 2025 -- Expected: Jun 2027`", master)

        for strategy in (
            "master_cv",
            "generalist_online_resume",
            "targeted_resume",
            "networking_resume",
        ):
            rules = get_strategy_rules(strategy)
            self.assertIn(r"\frenchbsetup{StandardItemLabels=true}", rules)
            self.assertIn(r"label=\textbullet", rules)
            self.assertIn(r"\href{https://...}{\textcolor{black}{\textbf{...}}}", rules)
            self.assertIn(r"\mbox{", rules)
            self.assertIn("`en`, `fr`, `pt-br`", rules)
            self.assertIn("focusAreas", rules)

        for strategy in ("master_cv", "generalist_online_resume", "targeted_resume"):
            rules = get_strategy_rules(strategy)
            self.assertIn(r"\noindent\hspace*{1.2em}", rules)
            self.assertIn("NEVER prepend", rules)
            self.assertIn("`SEEKING ...`", rules)

        networking = get_strategy_rules("networking_resume")
        self.assertIn("NO first-line indentation tab on `networking_resume`", networking)
        self.assertIn(r"\noindent\textbf{SEEKING", networking)

        for strategy in ("master_cv", "generalist_online_resume", "targeted_resume"):
            rules = get_strategy_rules(strategy)
            self.assertIn(r"`2018 \& 2019`", rules)
            self.assertIn("NEVER `Nov 2018 -- Nov 2019`", rules)
            self.assertIn("outside `itemize`", rules)

        coder = get_coder_prompt(
            filtered_content="Blueprint",
            document_type="resume",
            strategy="master_cv",
            target_language="fr",
        )
        self.assertIn(r"\quad \textbar \quad` between every adjacent contact item", coder)
        self.assertIn(r"\textcolor{darkgray}{\mbox{#4}}", coder)
        self.assertIn(r"\frenchbsetup{StandardItemLabels=true}", coder)
        self.assertIn(r"\href{https://...}{\textcolor{black}{\textbf{...}}}", coder)
        self.assertIn("NEVER render `focusAreas` lists", coder)

        reasoner = get_reasoner_prompt(
            job_description="Generalist",
            professional_data={"name": "Pedro"},
            strategy="master_cv",
            target_language="fr",
        )
        self.assertIn("NEVER include `startDate` on `Education` entries", reasoner)
        self.assertIn("`institutionUrl`, `companyUrl`, `url`", reasoner)
        self.assertIn("year-only `YYYY & YYYY`", reasoner)
        self.assertIn("NEVER emit `focusAreas` blocks", reasoner)


if __name__ == "__main__":
    unittest.main()
