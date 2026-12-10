"""
Unit tests for deterministic PDF metadata stripping, LaTeX cleaning, error parsing,
asset hydration, and pdflatex compilation.
"""

import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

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


if __name__ == "__main__":
    unittest.main()
