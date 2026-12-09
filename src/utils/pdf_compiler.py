"""
PDF Compiler Module

This module provides the PDFCompiler class and metadata sanitization helper
to clean, strip PDF metadata from, and compile LaTeX code into PDFs.
"""

import datetime
import os
import re
import subprocess

from src.agents.base import strip_thinking_blocks

_HYPERSAFE_HOOK = (
    r"\AtBeginDocument{\ifdefined\hypersetup"
    r"\hypersetup{pdfcreator={},pdfproducer={}}\fi}"
)

_METADATA_DIRECTIVES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (r"\pdfinfoomitdate=1", re.compile(r"\\pdfinfoomitdate\s*=\s*1\b")),
    (r"\pdfsuppressptexinfo=-1", re.compile(r"\\pdfsuppressptexinfo\s*=\s*-1\b")),
    (
        r"\ifdefined\pdftrailerid\pdftrailerid{}\fi",
        re.compile(r"\\pdftrailerid\s*\{\s*\}"),
    ),
)

_PDFCREATOR_CLEARED_RE = re.compile(r"pdfcreator\s*=\s*\{\s*\}")
_PDFPRODUCER_CLEARED_RE = re.compile(r"pdfproducer\s*=\s*\{\s*\}")


def strip_latex_metadata(latex_code: str) -> str:
    """
    Idempotently ensures deterministic PDF metadata sanitization directives
    appear immediately before `\\begin{document}` without duplicating commands
    already present in the preamble.
    """
    begin_doc_marker = r"\begin{document}"
    marker_idx = latex_code.find(begin_doc_marker)

    if marker_idx != -1:
        preamble = latex_code[:marker_idx]
        body = latex_code[marker_idx:]
    else:
        preamble = latex_code
        body = ""

    missing_lines: list[str] = []
    for directive, pattern in _METADATA_DIRECTIVES:
        if not pattern.search(preamble):
            missing_lines.append(directive)

    has_creator_cleared = bool(_PDFCREATOR_CLEARED_RE.search(preamble))
    has_producer_cleared = bool(_PDFPRODUCER_CLEARED_RE.search(preamble))
    if not (has_creator_cleared and has_producer_cleared):
        missing_lines.append(_HYPERSAFE_HOOK)

    if not missing_lines:
        return latex_code

    injection = "\n".join(missing_lines)

    if marker_idx != -1:
        separator = "" if (not preamble or preamble.endswith("\n")) else "\n"
        return f"{preamble}{separator}{injection}\n{body}"

    return f"{injection}\n{latex_code}"


class PDFCompiler:
    """
    Handles cleaning of LLM-generated LaTeX code, metadata stripping,
    and compiling it into a PDF using pdflatex.
    """

    def __init__(self, output_dir: str = "output"):
        self.output_dir = output_dir
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

    def clean_latex_code(self, raw_code: str) -> str:
        """Remove thinking blocks and markdown code fences from LLM-generated LaTeX."""
        code = strip_thinking_blocks(raw_code).strip()
        if code.startswith("```latex"):
            code = code[len("```latex"):]
        elif code.startswith("```tex"):
            code = code[len("```tex"):]
        elif code.startswith("```"):
            code = code[len("```"):]

        code = code.removesuffix("```")

        return code.strip()

    def strip_latex_metadata(self, latex_code: str) -> str:
        """Delegates to module-level `strip_latex_metadata`."""
        return strip_latex_metadata(latex_code)

    def compile(
        self,
        latex_code: str,
        document_type: str = "resume",
        language: str = "en",
        role: str = "role",
        company: str = "company",
        country: str = "country",
    ) -> str:
        """
        Saves the sanitized LaTeX code to a .tex file and compiles it into a PDF.
        Returns the path to the generated PDF on success, or an empty string on failure.
        """
        clean_code = self.strip_latex_metadata(self.clean_latex_code(latex_code))

        # Determine folder and file names based on Cloudinary spec
        folder_type = "resumes" if document_type == "resume" else "cover-letters"
        file_doc_type = "resume" if document_type == "resume" else "cover-letter"

        # Create output directory structure (e.g., output/resumes/en)
        project_dir = os.path.join(self.output_dir, folder_type, language)
        os.makedirs(project_dir, exist_ok=True)

        # Format filename: yyyy-mm-dd_hh-min-ss_role_company_country_language_documentType
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%d_%H-%M-%S"
        )
        filename_base = (
            f"{timestamp}_{role}_{company}_{country}_{language}_{file_doc_type}"
        )

        tex_filepath = os.path.join(project_dir, f"{filename_base}.tex")

        with open(tex_filepath, "w", encoding="utf-8") as f:
            f.write(clean_code)

        print(f"📄 LaTeX saved to {tex_filepath}")
        print("🔨 Compiling PDF with pdflatex...")

        try:
            # Run pdflatex
            result = subprocess.run(
                [
                    "pdflatex",
                    "-interaction=nonstopmode",
                    f"-output-directory={project_dir}",
                    tex_filepath,
                ],
                capture_output=True,
                text=True,
                check=False,
            )

            pdf_path = os.path.join(project_dir, f"{filename_base}.pdf")
            if result.returncode == 0:
                print(f"✅ PDF compiled: {pdf_path}")
                return pdf_path

            print(
                "❌ LaTeX compilation finished with errors. "
                "The PDF might still be generated but could have issues."
            )
            print("Check the logs or the generated .log file in the output directory.")
            if os.path.exists(pdf_path):
                return pdf_path
            return ""
        except FileNotFoundError:
            print(
                "❌ pdflatex not found. Please ensure LaTeX is installed on your system."
            )
            return ""
