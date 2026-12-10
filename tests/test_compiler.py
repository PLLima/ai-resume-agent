"""
Unit tests for pre-LLM data sanitization and PDF metadata stripping.
"""

import copy
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from src.utils.data_sanitizer import (
    compact_professional_data_for_llm,
    normalize_emphasis_markers,
    prune_non_target_languages,
    sanitize_professional_data,
)
from src.utils.pdf_compiler import (
    LatexDiagnostic,
    PDFCompiler,
    find_referenced_latex_assets,
    get_pdf_page_count,
    is_single_page_strategy,
    parse_pdflatex_diagnostics,
    slugify_filename_segment,
    strip_latex_metadata,
)
from src.utils.skill_sorter import (
    sort_skills,
    sort_spoken_languages,
)


class TestDataSanitizer(unittest.TestCase):
    """Test cases for defense-in-depth professional data sanitization."""

    def setUp(self):
        self.sample_data = {
            "_id": "prof-123",
            "name": "Pedro Lima",
            "contact": {
                "email": "contact@pllima.com",
                "phone": "+33 6 00 00 00 00",
                "website": "https://pllima.com",
                "linkedin": "https://linkedin.com/in/pllima",
                "github": "https://github.com/pllima",
            },
            "location": {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
            "education": [
                {
                    "institution": {"en": "CentraleSupélec"},
                    "country": {"en": "France", "fr": "France", "pt-br": "França"},
                    "location": {
                        "en": "Gif-sur-Yvette, France",
                        "fr": "Gif-sur-Yvette, France",
                        "pt-br": "Gif-sur-Yvette, França",
                    },
                }
            ],
            "experiences": [
                {
                    "company": {"en": "Research Lab"},
                    "location": {
                        "en": "Gif-sur-Yvette, France",
                        "fr": "Gif-sur-Yvette, France",
                        "pt-br": "Gif-sur-Yvette, França",
                    },
                },
                {
                    "company": {"en": "UFRGS Lab"},
                    "location": {
                        "en": "Porto Alegre, Brazil",
                        "pt-br": "Porto Alegre, Brasil",
                    },
                },
            ],
        }

    def test_generalist_online_resume_strips_phone_and_generalizes_locations(self):
        """Verify public strategy removes phone without mutating source data."""
        original_snapshot = copy.deepcopy(self.sample_data)

        sanitized = sanitize_professional_data(
            self.sample_data, "generalist_online_resume"
        )

        # Source object must remain untouched
        self.assertEqual(self.sample_data, original_snapshot)
        self.assertIn("phone", self.sample_data["contact"])

        # Phone must be removed; public channels preserved
        self.assertNotIn("phone", sanitized["contact"])
        self.assertEqual(sanitized["contact"]["email"], "contact@pllima.com")
        self.assertEqual(sanitized["contact"]["website"], "https://pllima.com")
        self.assertEqual(
            sanitized["contact"]["linkedin"], "https://linkedin.com/in/pllima"
        )
        self.assertEqual(sanitized["contact"]["github"], "https://github.com/pllima")

        # Header location remains metropolitan
        self.assertEqual(
            sanitized["location"],
            {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
        )

        # French institution locations are reduced to country level
        self.assertEqual(
            sanitized["education"][0]["location"],
            {"en": "France", "fr": "France", "pt-br": "França"},
        )
        self.assertEqual(
            sanitized["experiences"][0]["location"],
            {"en": "France", "fr": "France", "pt-br": "França"},
        )
        # Non-French locations remain intact
        self.assertEqual(
            sanitized["experiences"][1]["location"],
            {"en": "Porto Alegre, Brazil", "pt-br": "Porto Alegre, Brasil"},
        )

    def test_generalist_online_normalizes_granular_header_commune(self):
        """Verify granular commune in header location is generalized to metropolitan."""
        granular_data = copy.deepcopy(self.sample_data)
        granular_data["location"] = {
            "en": "Gif-sur-Yvette, France",
            "fr": "Gif-sur-Yvette, France",
            "pt-br": "Gif-sur-Yvette, França",
        }

        sanitized = sanitize_professional_data(
            granular_data, "generalist_online_resume"
        )

        self.assertEqual(
            sanitized["location"],
            {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
        )

    def test_non_public_strategies_preserve_phone_without_mutating_source(self):
        """Verify private/targeted strategies retain contact phone intact."""
        for strategy in ("master_cv", "targeted_resume", "networking_resume"):
            sanitized = sanitize_professional_data(self.sample_data, strategy)
            self.assertEqual(sanitized["contact"]["phone"], "+33 6 00 00 00 00")
            self.assertIsNot(sanitized, self.sample_data)
            self.assertIsNot(sanitized["contact"], self.sample_data["contact"])

    def test_prune_non_target_languages_retains_only_target_locale_and_schema(self):
        """Verify LocalizedString and LocalizedArray fields prune unused locales safely."""
        payload = copy.deepcopy(self.sample_data)
        payload["experiences"][0]["detailedDescription"] = {
            "en": ["Built embedded Linux pipeline."],
            "fr": ["Conception d'un pipeline Linux embarqué."],
            "pt-br": ["Projetei um pipeline Linux embarcado."],
        }
        payload["education"][0]["highlights"] = {
            "en": [],
            "fr": [],
            "pt-br": [],
        }

        pruned_fr = sanitize_professional_data(
            payload, "generalist_online_resume", target_language="fr"
        )
        # Non-localized fields stay intact (minus phone for generalist_online_resume)
        self.assertNotIn("phone", pruned_fr["contact"])
        self.assertEqual(pruned_fr["contact"]["email"], "contact@pllima.com")
        # Only French remains on localized strings and arrays
        self.assertEqual(pruned_fr["location"], {"fr": "Région parisienne, France"})
        self.assertEqual(pruned_fr["education"][0]["location"], {"fr": "France"})
        self.assertEqual(pruned_fr["education"][0]["highlights"], {"fr": []})
        self.assertEqual(
            pruned_fr["experiences"][0]["detailedDescription"],
            {"fr": ["Conception d'un pipeline Linux embarqué."]},
        )
        # Missing French translation falls back cleanly to English
        self.assertEqual(
            pruned_fr["experiences"][1]["location"],
            {"en": "Porto Alegre, Brazil"},
        )

        # Direct helper handles pt -> pt-br normalization and skips empty values
        direct = prune_non_target_languages(
            {
                "title": {"en": "Engineer", "fr": "", "pt-br": "Engenheiro"},
                "metadata": {"ongoing": True, "type": "degree"},
            },
            target_language="pt",
        )
        self.assertEqual(direct["title"], {"pt-br": "Engenheiro"})
        self.assertEqual(direct["metadata"], {"ongoing": True, "type": "degree"})

        # Empty target translation falls back to non-empty English
        fallback = prune_non_target_languages(
            {"title": {"en": "Engineer", "fr": "   "}},
            target_language="fr",
        )
        self.assertEqual(fallback["title"], {"en": "Engineer"})

    def test_normalize_emphasis_markers_converts_db_single_asterisk_bold(self):
        """Verify MongoDB *bold* prose spans normalize idempotently to **bold**."""
        sample = {
            "contact": {"email": "contact@pllima.com", "github": "github.com/PLLima"},
            "education": [
                {
                    "resumeDescription": {
                        "en": (
                            "Grade: *9.808/10.0* (GPA 3.927/4.0). Admitted via "
                            "*(5 to 8 candidates per available spot)*."
                        )
                    }
                }
            ],
            "projects": [
                {
                    "briefDescription": {
                        "en": "Built an *XGBoost* model with **0.18266 Brier Score**."
                    }
                }
            ],
        }
        normalized = normalize_emphasis_markers(sample)
        self.assertEqual(
            normalized["education"][0]["resumeDescription"]["en"],
            "Grade: **9.808/10.0** (GPA 3.927/4.0). Admitted via "
            "**(5 to 8 candidates per available spot)**.",
        )
        self.assertEqual(
            normalized["projects"][0]["briefDescription"]["en"],
            "Built an **XGBoost** model with **0.18266 Brier Score**.",
        )
        # Idempotent on second pass
        self.assertEqual(normalize_emphasis_markers(normalized), normalized)

    def test_compact_professional_data_resolves_skills_and_scopes_one_page_fields(self):
        """Verify LLM payload compaction resolves skill ObjectIds and strips unused bloat."""
        skill_id_cpp = "6a99809a7fc8019f7155bd91"
        skill_id_soft = "6a99809a7fc8019f7155bd92"
        rich = {
            "_id": "prof-1",
            "name": "Pedro Lima",
            "skills": [
                {
                    "_id": skill_id_cpp,
                    "category": "hard_skill",
                    "subCategory": "Languages",
                    "name": {"en": "C++"},
                    "metadata": {"displayOrder": 1},
                },
                {
                    "_id": skill_id_soft,
                    "category": "soft_skill",
                    "subCategory": "Soft Skills",
                    "name": {"en": "Teamwork"},
                },
            ],
            "education": [
                {
                    "_id": "edu-1",
                    "institution": {"en": "CentraleSupélec"},
                    "metadata": {"ongoing": True},
                    "resumeDescription": {"en": "Awarded *BRAFITEC*."},
                    "detailedDescription": {"en": ["Long archival bullet."]},
                },
                {
                    "_id": "edu-old",
                    "institution": {"en": "High School"},
                    "metadata": {"ongoing": False},
                    "resumeDescription": {"en": "Old diploma."},
                },
            ],
            "projects": [
                {
                    "_id": "proj-1",
                    "name": {"en": "3D Engine"},
                    "briefDescription": {"en": "Built in *C++*."},
                    "detailedDescription": {"en": ["Detailed bullet 1."]},
                    "techStackRefs": [skill_id_cpp, skill_id_soft],
                }
            ],
            "achievements": [{"_id": "ach-1", "event": {"en": "Hackathon"}}],
        }
        san = sanitize_professional_data(rich, "networking_resume", target_language="en")
        comp = compact_professional_data_for_llm(san, "networking_resume")

        self.assertNotIn("_id", comp)
        self.assertEqual(comp["skills"], {"Languages": ["C++"], "Soft Skills": ["Teamwork"]})
        self.assertEqual(len(comp["education"]), 1)
        self.assertEqual(comp["education"][0]["institution"], "CentraleSupélec")
        self.assertEqual(comp["education"][0]["resumeDescription"], "Awarded **BRAFITEC**.")
        self.assertNotIn("detailedDescription", comp["education"][0])
        self.assertEqual(comp["projects"][0]["techStackRefs"], ["C++", "Teamwork"])
        self.assertNotIn("detailedDescription", comp["projects"][0])
        self.assertNotIn("achievements", comp)

        # Targeted resume omits soft skills and retains detailedDescription for TARGET MATCH
        comp_targeted = compact_professional_data_for_llm(
            sanitize_professional_data(rich, "targeted_resume", target_language="en"),
            "targeted_resume",
        )
        self.assertEqual(comp_targeted["skills"], {"Languages": ["C++"]})
        self.assertEqual(comp_targeted["projects"][0]["techStackRefs"], ["C++"])
        self.assertIn("detailedDescription", comp_targeted["projects"][0])


class TestPDFMetadataSanitization(unittest.TestCase):
    """Test cases for deterministic LaTeX PDF metadata stripping."""

    def test_injects_all_directives_without_hyperref(self):
        """Verify metadata directives are injected safely for docs omitting hyperref."""
        minimal_tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Hello world.\n"
            "\\end{document}\n"
        )

        result = strip_latex_metadata(minimal_tex)

        expected_directives = [
            r"\pdfinfoomitdate=1",
            r"\pdfsuppressptexinfo=-1",
            r"\ifdefined\pdftrailerid\pdftrailerid{}\fi",
            (
                r"\AtBeginDocument{\ifdefined\hypersetup"
                r"\hypersetup{pdfcreator={},pdfproducer={}}\fi}"
            ),
        ]
        begin_idx = result.index(r"\begin{document}")
        for directive in expected_directives:
            self.assertIn(directive, result)
            self.assertLess(result.index(directive), begin_idx)

    def test_idempotency_no_duplicate_directives(self):
        """Verify running strip_latex_metadata repeatedly does not duplicate commands."""
        minimal_tex = (
            "\\documentclass{article}\n"
            "\\usepackage{hyperref}\n"
            "\\begin{document}\n"
            "Body\n"
            "\\end{document}\n"
        )

        first_pass = strip_latex_metadata(minimal_tex)
        second_pass = strip_latex_metadata(first_pass)

        self.assertEqual(first_pass, second_pass)
        self.assertEqual(second_pass.count(r"\pdfinfoomitdate=1"), 1)
        self.assertEqual(second_pass.count(r"\pdfsuppressptexinfo=-1"), 1)
        self.assertEqual(second_pass.count(r"\pdftrailerid{}"), 1)
        self.assertEqual(second_pass.count("pdfcreator={}"), 1)

    def test_does_not_duplicate_existing_preamble_primitives(self):
        """Verify already-sanitized preambles are left completely untouched."""
        pre_sanitized_tex = (
            "\\documentclass{article}\n"
            "\\usepackage{hyperref}\n"
            "\\pdfinfoomitdate=1\n"
            "\\pdfsuppressptexinfo=-1\n"
            "\\ifdefined\\pdftrailerid\\pdftrailerid{}\\fi\n"
            "\\hypersetup{pdftitle={CV}, pdfauthor={Pedro}, "
            "pdfcreator={}, pdfproducer={}}\n"
            "\\begin{document}\n"
            "Body\n"
            "\\end{document}\n"
        )

        result = strip_latex_metadata(pre_sanitized_tex)
        self.assertEqual(result, pre_sanitized_tex)

    def test_injects_only_missing_directives(self):
        """Verify partial preambles receive only missing directives."""
        partial_tex = (
            "\\documentclass{article}\n"
            "\\usepackage{hyperref}\n"
            "\\pdfinfoomitdate=1\n"
            "\\hypersetup{colorlinks=true}\n"
            "\\begin{document}\n"
            "Body\n"
            "\\end{document}\n"
        )

        result = strip_latex_metadata(partial_tex)
        self.assertEqual(result.count(r"\pdfinfoomitdate=1"), 1)
        self.assertIn(r"\pdfsuppressptexinfo=-1", result)
        self.assertIn(r"\ifdefined\pdftrailerid\pdftrailerid{}\fi", result)
        self.assertIn(
            r"\AtBeginDocument{\ifdefined\hypersetup"
            r"\hypersetup{pdfcreator={},pdfproducer={}}\fi}",
            result,
        )

    def test_compiler_writes_sanitized_tex_file(self):
        """Verify PDFCompiler.compile() persists sanitized LaTeX before calling pdflatex."""
        raw_latex = (
            "```latex\n"
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Test\n"
            "\\end{document}\n"
            "```"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            compiler = PDFCompiler(output_dir=tmp_dir)
            mock_result = MagicMock(returncode=0)
            with patch(
                "src.utils.pdf_compiler.subprocess.run", return_value=mock_result
            ) as mock_run:
                compiler.compile(raw_latex, document_type="resume", language="en")
                mock_run.assert_called_once()

            tex_files = list(Path(tmp_dir).rglob("*.tex"))
            self.assertEqual(len(tex_files), 1)
            written_tex = tex_files[0].read_text(encoding="utf-8")
            self.assertIn(r"\pdfinfoomitdate=1", written_tex)
            self.assertIn(r"\pdfsuppressptexinfo=-1", written_tex)
            self.assertIn(r"\ifdefined\pdftrailerid\pdftrailerid{}\fi", written_tex)
            self.assertIn(
                r"\AtBeginDocument{\ifdefined\hypersetup"
                r"\hypersetup{pdfcreator={},pdfproducer={}}\fi}",
                written_tex,
            )

    def test_clean_latex_code_strips_thinking_blocks_and_fences(self):
        """Verify PDFCompiler removes inline <think> blocks and markdown fences."""
        compiler = PDFCompiler()
        raw = (
            "<think>\nLet me plan the LaTeX margins carefully...\n</think>\n"
            "```latex\n"
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Clean CV\n"
            "\\end{document}\n"
            "```"
        )
        cleaned = compiler.clean_latex_code(raw)
        self.assertNotIn("<think>", cleaned)
        self.assertNotIn("plan the LaTeX margins", cleaned)
        self.assertTrue(cleaned.startswith(r"\documentclass{article}"))
        self.assertTrue(cleaned.endswith(r"\end{document}"))

    def test_parse_pdflatex_diagnostics_extracts_errors_and_line_numbers(self):
        """Verify standard TeX `!` errors and file:line errors are parsed cleanly."""
        sample_log = (
            "This is pdfTeX, Version 3.141592653\n"
            "! Undefined control sequence.\n"
            "l.42 \\badmacro{foo}\n"
            "                  bar\n"
            "! LaTeX Error: Environment foo undefined.\n"
            "l.55 \\begin{foo}\n"
            "./resume.tex:77: Missing $ inserted.\n"
        )
        diagnostics = parse_pdflatex_diagnostics(sample_log)
        self.assertEqual(
            diagnostics,
            [
                LatexDiagnostic(
                    message="Undefined control sequence.",
                    line=42,
                    severity="error",
                ),
                LatexDiagnostic(
                    message="LaTeX Error: Environment foo undefined.",
                    line=55,
                    severity="error",
                ),
                LatexDiagnostic(
                    message="Missing $ inserted.",
                    line=77,
                    severity="error",
                ),
            ],
        )

    def test_is_single_page_strategy_rules(self):
        """Verify master_cv allows multiple pages while all other tiers cap at 1 page."""
        self.assertFalse(is_single_page_strategy("master_cv", "resume"))
        for strategy in (
            "targeted_resume",
            "networking_resume",
            "generalist_online_resume",
        ):
            self.assertTrue(is_single_page_strategy(strategy, "resume"))
        self.assertTrue(is_single_page_strategy("master_cv", "cover_letter"))

    def test_compile_detailed_counts_pages_and_flags_overflow_with_real_pdflatex(self):
        """Verify real pdflatex compilation reports page count and flags 1-page overflow."""
        two_page_tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Page 1 content.\n"
            "\\newpage\n"
            "Page 2 content.\n"
            "\\end{document}\n"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            compiler = PDFCompiler(output_dir=tmp_dir)
            targeted_result = compiler.compile_detailed(
                two_page_tex,
                document_type="resume",
                language="en",
                strategy="targeted_resume",
            )
            self.assertTrue(targeted_result.success)
            self.assertEqual(targeted_result.page_count, 2)
            self.assertTrue(targeted_result.page_overflow)
            self.assertEqual(targeted_result.diagnostics, ())
            self.assertEqual(get_pdf_page_count(targeted_result.pdf_path), 2)

            master_result = compiler.compile_detailed(
                two_page_tex,
                document_type="resume",
                language="en",
                strategy="master_cv",
            )
            self.assertTrue(master_result.success)
            self.assertEqual(master_result.page_count, 2)
            self.assertFalse(master_result.page_overflow)

    def test_compile_detailed_handles_missing_pdflatex_gracefully(self):
        """Verify missing pdflatex returns structured diagnostic without raising."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            compiler = PDFCompiler(output_dir=tmp_dir)
            with patch(
                "src.utils.pdf_compiler.subprocess.run",
                side_effect=FileNotFoundError(),
            ):
                result = compiler.compile_detailed(
                    r"\documentclass{article}\begin{document}Hi\end{document}",
                    strategy="targeted_resume",
                )
            self.assertFalse(result.success)
            self.assertEqual(result.pdf_path, "")
            self.assertEqual(len(result.diagnostics), 1)
            self.assertIn("pdflatex not found", result.diagnostics[0].message)

    def test_slugify_filename_segment_handles_slashes_spaces_and_accents(self):
        """
        Regression test: French job titles with slashes (e.g. 'Stage - Data Scientist H/F')
        must slugify into flat ASCII segments so compile_detailed never raises FileNotFoundError.
        """
        self.assertEqual(
            slugify_filename_segment("Stage - Data Scientist H/F", "role"),
            "stage-data-scientist-h-f",
        )
        self.assertEqual(
            slugify_filename_segment("États-Unis / Île-de-France", "country"),
            "etats-unis-ile-de-france",
        )
        self.assertEqual(slugify_filename_segment("///", "fallback"), "fallback")

        with tempfile.TemporaryDirectory() as tmp_dir:
            compiler = PDFCompiler(output_dir=tmp_dir)
            result = compiler.compile_detailed(
                r"\documentclass{article}\begin{document}BNP Paribas\end{document}",
                document_type="resume",
                language="fr",
                role="Stage - Data Scientist H/F",
                company="BNP Paribas",
                country="France",
                strategy="targeted_resume",
            )
            self.assertTrue(result.success)
            self.assertIn("stage-data-scientist-h-f_bnp-paribas_france_fr_resume", result.pdf_path)
            self.assertNotIn("H/F", result.pdf_path)

    def test_compiler_hydrates_and_resolves_assets_via_texinputs_with_real_pdflatex(
        self,
    ) -> None:
        """
        Verify PDFCompiler invokes asset_hydrator for referenced ProfilePhoto/Signature
        files and compiles cleanly via TEXINPUTS with real pdflatex.
        """
        tex_with_photo = (
            "\\documentclass{article}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "\\includegraphics[width=2cm]{ProfilePhoto_light.jpg}\n"
            "\\end{document}\n"
        )
        self.assertEqual(
            find_referenced_latex_assets(tex_with_photo),
            ("ProfilePhoto_light.jpg",),
        )

        hydrated_calls: list[list[str]] = []

        def _fake_hydrator(names: Sequence[str], target_dir: str) -> None:
            hydrated_calls.append(list(names))
            Path(target_dir).mkdir(parents=True, exist_ok=True)
            img_path = Path(target_dir) / "ProfilePhoto_light.jpg"
            Image.new("RGB", (32, 32), color=(165, 39, 51)).save(img_path, format="JPEG")

        with (
            tempfile.TemporaryDirectory() as tmp_out,
            tempfile.TemporaryDirectory() as tmp_assets,
        ):
            compiler = PDFCompiler(
                output_dir=tmp_out,
                assets_dir=tmp_assets,
                asset_hydrator=_fake_hydrator,
            )
            result = compiler.compile_detailed(
                tex_with_photo,
                document_type="resume",
                language="fr",
                role="data-scientist",
                company="bnp-paribas",
                country="france",
                strategy="targeted_resume",
            )
            self.assertEqual(hydrated_calls, [["ProfilePhoto_light.jpg"]])
            self.assertTrue(result.success, msg=result.log_output)
            self.assertEqual(result.diagnostics, ())
            self.assertEqual(result.page_count, 1)


class TestSkillAndLanguageSorting(unittest.TestCase):
    """Test cases for target-language NFKD alphabetical sorting of skills and languages."""

    def setUp(self):
        self.core_competencies = [
            {
                "_id": "skill-rdb",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Relational Databases",
                    "fr": "Bases de données relationnelles",
                    "pt-br": "Bancos de Dados Relacionais",
                },
            },
            {
                "_id": "skill-arch",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Systems Architecture",
                    "fr": "Architecture de systèmes",
                    "pt-br": "Arquitetura de Sistemas",
                },
            },
            {
                "_id": "skill-ml",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Machine Learning",
                    "fr": "Apprentissage automatique",
                    "pt-br": "Aprendizado de Máquina",
                },
            },
            {
                "_id": "skill-la",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Linear Algebra",
                    "fr": "Algèbre linéaire",
                    "pt-br": "Álgebra Linear",
                },
            },
            {
                "_id": "skill-elec",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Digital Electronics",
                    "fr": "Électronique numérique",
                    "pt-br": "Eletrônica Digital",
                },
            },
            {
                "_id": "skill-se",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Software Engineering",
                    "fr": "Génie logiciel",
                    "pt-br": "Engenharia de Software",
                },
            },
            {
                "_id": "skill-da",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Data Analysis",
                    "fr": "Analyse de données",
                    "pt-br": "Análise de Dados",
                },
            },
        ]
        self.spoken_languages = [
            {
                "language": {
                    "en": "Portuguese",
                    "fr": "portugais",
                    "pt-br": "Português",
                },
                "level": {"en": "Native", "fr": "Langue maternelle", "pt-br": "Nativo"},
            },
            {
                "language": {
                    "en": "English",
                    "fr": "anglais",
                    "pt-br": "Inglês",
                },
                "level": {"en": "C2", "fr": "C2", "pt-br": "C2"},
            },
            {
                "language": {
                    "en": "French",
                    "fr": "français",
                    "pt-br": "Francês",
                },
                "level": {"en": "C1", "fr": "C1", "pt-br": "C1"},
            },
        ]

    def test_programming_languages_ordering_across_locales(self):
        """Verify C, C#, C++ ordering across EN, FR, and PT-BR."""
        prog_skills = [
            {
                "_id": "lang-cpp",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C++", "fr": "C++", "pt-br": "C++"},
            },
            {
                "_id": "lang-py",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "Python", "fr": "Python", "pt-br": "Python"},
            },
            {
                "_id": "lang-cs",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C#", "fr": "C#", "pt-br": "C#"},
            },
            {
                "_id": "lang-c",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C", "fr": "C", "pt-br": "C"},
            },
        ]
        for lang in ("en", "fr", "pt-br"):
            ordered = [s["name"][lang] for s in sort_skills(prog_skills, lang)]
            self.assertEqual(ordered, ["C", "C#", "C++", "Python"])

    def test_spoken_languages_target_language_sorting_and_diacritics(self):
        """Verify spoken languages sort alphabetically in EN, FR, and PT-BR."""
        en_ordered = [
            item["language"]["en"]
            for item in sort_spoken_languages(self.spoken_languages, "en")
        ]
        self.assertEqual(en_ordered, ["English", "French", "Portuguese"])

        fr_ordered = [
            item["language"]["fr"]
            for item in sort_spoken_languages(self.spoken_languages, "fr")
        ]
        self.assertEqual(fr_ordered, ["anglais", "français", "portugais"])

        for pt_code in ("pt-br", "pt"):
            pt_ordered = [
                item["language"]["pt-br"]
                for item in sort_spoken_languages(self.spoken_languages, pt_code)
            ]
            self.assertEqual(pt_ordered, ["Francês", "Inglês", "Português"])

        diacritic_languages = [
            {"language": {"pt-br": "Árabe"}},
            {"language": {"pt-br": "Espanhol"}},
            {"language": {"pt-br": "Alemão"}},
            {"language": {"pt-br": "Francês"}},
        ]
        self.assertEqual(
            [
                item["language"]["pt-br"]
                for item in sort_spoken_languages(diacritic_languages, "pt-br")
            ],
            ["Alemão", "Árabe", "Espanhol", "Francês"],
        )

    def test_core_competencies_target_language_sorting_with_diacritics(self):
        """Verify skills sort by localized name with accent-aware NFKD collation."""
        en_names = [
            s["name"]["en"] for s in sort_skills(self.core_competencies, "en")
        ]
        self.assertEqual(
            en_names,
            [
                "Data Analysis",
                "Digital Electronics",
                "Linear Algebra",
                "Machine Learning",
                "Relational Databases",
                "Software Engineering",
                "Systems Architecture",
            ],
        )

        fr_names = [
            s["name"]["fr"] for s in sort_skills(self.core_competencies, "fr")
        ]
        self.assertEqual(
            fr_names,
            [
                "Algèbre linéaire",
                "Analyse de données",
                "Apprentissage automatique",
                "Architecture de systèmes",
                "Bases de données relationnelles",
                "Électronique numérique",
                "Génie logiciel",
            ],
        )

        pt_names = [
            s["name"]["pt-br"] for s in sort_skills(self.core_competencies, "pt-br")
        ]
        self.assertEqual(
            pt_names,
            [
                "Álgebra Linear",
                "Análise de Dados",
                "Aprendizado de Máquina",
                "Arquitetura de Sistemas",
                "Bancos de Dados Relacionais",
                "Eletrônica Digital",
                "Engenharia de Software",
            ],
        )

        # Verify French ligature handling ('Œ' -> 'oe')
        ligature_skills = [
            {"name": {"fr": "Optimisation"}},
            {"name": {"fr": "Œuvre ouverte"}},
            {"name": {"fr": "Objet distribué"}},
        ]
        self.assertEqual(
            [s["name"]["fr"] for s in sort_skills(ligature_skills, "fr")],
            ["Objet distribué", "Œuvre ouverte", "Optimisation"],
        )

    def test_sanitize_sorts_skills_languages_and_tech_stack_refs_in_target_language(
        self,
    ):
        """Verify pre-LLM sanitizer sorts skills, languages, and techStackRefs by locale."""
        soft_skill_a = {
            "_id": "skill-comm",
            "category": "Soft Skill",
            "subCategory": "Interpersonal",
            "name": {
                "en": "Teamwork",
                "fr": "Travail d'équipe",
                "pt-br": "Trabalho em Equipe",
            },
        }
        soft_skill_b = {
            "_id": "skill-lead",
            "category": "Soft Skill",
            "subCategory": "Interpersonal",
            "name": {
                "en": "Analytical Thinking",
                "fr": "Esprit d'analyse",
                "pt-br": "Análise Crítica",
            },
        }
        payload = {
            "_id": "prof-1",
            "contact": {"email": "contact@pllima.com", "phone": "+33 6 00 00 00 00"},
            "skills": [
                soft_skill_a,
                self.core_competencies[0],  # Relational Databases
                self.core_competencies[1],  # Systems Architecture
                self.core_competencies[2],  # Machine Learning
                soft_skill_b,
            ],
            "languages": copy.deepcopy(self.spoken_languages),
            "experiences": [
                {
                    "title": {"en": "Engineer"},
                    "techStackRefs": [
                        "skill-comm",
                        "skill-rdb",
                        "skill-arch",
                        "skill-lead",
                        "skill-ml",
                    ],
                }
            ],
            "projects": [
                {
                    "name": {"en": "Platform"},
                    "techStackRefs": ["skill-rdb", "skill-arch", "skill-ml"],
                }
            ],
        }
        original_snapshot = copy.deepcopy(payload)

        sanitized_fr = sanitize_professional_data(
            payload, "master_cv", target_language="fr"
        )
        self.assertEqual(payload, original_snapshot)

        # Hard skills precede soft skills; sorted in French (not English)
        self.assertEqual(
            [s["_id"] for s in sanitized_fr["skills"]],
            ["skill-ml", "skill-arch", "skill-rdb", "skill-lead", "skill-comm"],
        )
        self.assertEqual(
            sanitized_fr["experiences"][0]["techStackRefs"],
            ["skill-ml", "skill-arch", "skill-rdb", "skill-lead", "skill-comm"],
        )
        self.assertEqual(
            sanitized_fr["projects"][0]["techStackRefs"],
            ["skill-ml", "skill-arch", "skill-rdb"],
        )
        # Verify non-target locales were pruned while preserving target locale keys
        self.assertEqual(
            [list(item["language"].keys()) for item in sanitized_fr["languages"]],
            [["fr"], ["fr"], ["fr"]],
        )
        self.assertEqual(
            [item["language"]["fr"] for item in sanitized_fr["languages"]],
            ["anglais", "français", "portugais"],
        )

        # English order differs: Machine Learning < Relational Databases < Systems Architecture
        sanitized_en = sanitize_professional_data(
            payload, "generalist_online_resume", target_language="en"
        )
        self.assertNotIn("phone", sanitized_en["contact"])
        self.assertEqual(
            sanitized_en["projects"][0]["techStackRefs"],
            ["skill-ml", "skill-rdb", "skill-arch"],
        )
        self.assertEqual(
            [list(item["language"].keys()) for item in sanitized_en["languages"]],
            [["en"], ["en"], ["en"]],
        )
        self.assertEqual(
            [item["language"]["en"] for item in sanitized_en["languages"]],
            ["English", "French", "Portuguese"],
        )


if __name__ == "__main__":
    unittest.main()
