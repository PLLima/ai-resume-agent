"""
Unit tests for pre-LLM data sanitization and PDF metadata stripping.
"""

import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from src.utils.data_sanitizer import sanitize_professional_data
from src.utils.pdf_compiler import PDFCompiler, strip_latex_metadata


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


if __name__ == "__main__":
    unittest.main()
