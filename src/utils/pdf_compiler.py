"""
PDF Compiler Module

This module provides the PDFCompiler class, structured compile diagnostics,
page-count verification, and metadata sanitization helpers for LaTeX PDFs.
"""

import datetime
import logging
import os
import re
import subprocess
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from src.agents.base import strip_thinking_blocks
from src.config import Config

logger = logging.getLogger(__name__)

MANAGED_LATEX_ASSET_FILENAMES: tuple[str, ...] = (
    "ProfilePhoto.jpg",
    "ProfilePhoto_light.jpg",
    "Signature.pdf",
)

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
_LINE_REF_RE = re.compile(r"^l\.(\d+)\b")
_FILE_LINE_ERROR_RE = re.compile(r"^[^:\s][^:]*:(\d+):\s*(.+)$")
_PDFINFO_PAGES_RE = re.compile(r"^Pages:\s*(\d+)\s*$", re.MULTILINE)
_PDF_PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?!s)\b")
_NON_SLUG_CHARS_RE = re.compile(r"[^a-z0-9]+")


def slugify_filename_segment(
    value: str, fallback: str = "item", *, max_length: int = 64
) -> str:
    """
    Convert arbitrary user-supplied metadata (e.g. 'Stage - Data Scientist H/F',
    'BNP Paribas', 'États-Unis') into an ASCII lowercase hyphenated slug safe for
    all OS filesystems, `pdflatex`, and `def-cloudinary-structure.md` filenames.
    """
    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_only = "".join(
        ch for ch in normalized if not unicodedata.combining(ch)
    ).lower()
    slug = _NON_SLUG_CHARS_RE.sub("-", ascii_only).strip("-")
    if max_length > 0 and len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    return slug or fallback


@dataclass(frozen=True)
class LatexDiagnostic:
    """Represents a single parsed error or warning from pdflatex output."""

    message: str
    line: int | None = None
    severity: str = "error"


@dataclass(frozen=True)
class CompileResult:
    """Structured outcome of a LaTeX compilation attempt."""

    success: bool
    pdf_path: str
    tex_path: str
    sanitized_latex: str
    log_output: str
    diagnostics: tuple[LatexDiagnostic, ...]
    page_count: int | None
    page_overflow: bool


def is_single_page_strategy(strategy: str, document_type: str = "resume") -> bool:
    """Return True if the active strategy enforces a strict 1-page ceiling."""
    if document_type == "cover_letter":
        return True
    return strategy != "master_cv"


def parse_pdflatex_diagnostics(log_text: str) -> list[LatexDiagnostic]:
    """
    Extract structured error diagnostics (message + line number when available)
    from `pdflatex` stdout/log output.
    """
    diagnostics: list[LatexDiagnostic] = []
    lines = log_text.splitlines()
    idx = 0
    total = len(lines)

    while idx < total:
        stripped = lines[idx].strip()

        if stripped.startswith("!"):
            message = stripped.lstrip("!").strip()
            line_number: int | None = None
            lookahead = idx + 1
            while lookahead < min(total, idx + 8):
                candidate = lines[lookahead].strip()
                if candidate.startswith("!"):
                    break
                line_match = _LINE_REF_RE.match(candidate)
                if line_match:
                    line_number = int(line_match.group(1))
                    break
                lookahead += 1

            if message:
                diagnostics.append(
                    LatexDiagnostic(
                        message=message,
                        line=line_number,
                        severity="error",
                    )
                )
        else:
            file_line_match = _FILE_LINE_ERROR_RE.match(stripped)
            if file_line_match and ".tex:" in stripped:
                diagnostics.append(
                    LatexDiagnostic(
                        message=file_line_match.group(2).strip(),
                        line=int(file_line_match.group(1)),
                        severity="error",
                    )
                )

        idx += 1

    return diagnostics


def get_pdf_page_count(pdf_path: str) -> int | None:
    """
    Determine the page count of a compiled PDF using `pdfinfo`, falling back
    to a lightweight binary `/Type /Page` scan when `pdfinfo` is unavailable.
    """
    if not pdf_path or not os.path.exists(pdf_path):
        return None

    try:
        info = subprocess.run(
            ["pdfinfo", pdf_path],
            capture_output=True,
            text=True,
            check=False,
        )
        if info.returncode == 0:
            match = _PDFINFO_PAGES_RE.search(info.stdout)
            if match:
                return int(match.group(1))
    except FileNotFoundError:
        pass

    try:
        with open(pdf_path, "rb") as pdf_file:
            raw_bytes = pdf_file.read()
        matches = _PDF_PAGE_OBJ_RE.findall(raw_bytes)
        return len(matches) if matches else None
    except OSError:
        return None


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


def find_referenced_latex_assets(latex_code: str) -> tuple[str, ...]:
    """Return any managed profile/signature asset filenames referenced in LaTeX source."""
    return tuple(
        name for name in MANAGED_LATEX_ASSET_FILENAMES if name in latex_code
    )


class PDFCompiler:
    """
    Handles cleaning of LLM-generated LaTeX code, metadata stripping,
    Cloudinary/local asset resolution, and compiling into a PDF using pdflatex.
    """

    def __init__(
        self,
        output_dir: str = "output",
        *,
        assets_dir: str | None = None,
        asset_hydrator: Callable[[Sequence[str], str], Any] | None = None,
    ):
        self.output_dir = output_dir
        self.assets_dir = (
            assets_dir if assets_dir is not None else Config.LATEX_ASSETS_DIR
        )
        self._asset_hydrator = asset_hydrator
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

    def _ensure_referenced_assets(self, latex_code: str, project_dir: str) -> None:
        referenced = find_referenced_latex_assets(latex_code)
        if not referenced or self._asset_hydrator is None:
            return
        missing = [
            name
            for name in referenced
            if not any(
                os.path.exists(os.path.join(candidate_dir, name))
                for candidate_dir in (self.assets_dir, project_dir, os.getcwd())
                if candidate_dir
            )
        ]
        if not missing:
            return
        try:
            self._asset_hydrator(missing, self.assets_dir)
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.warning("Unable to hydrate LaTeX assets %s: %s", missing, exc)

    def _build_pdflatex_env(self, project_dir: str) -> dict[str, str]:
        env = os.environ.copy()
        search_dirs: list[str] = []
        if self.assets_dir:
            search_dirs.append(os.path.abspath(self.assets_dir))
        search_dirs.append(os.path.abspath(project_dir))
        existing = env.get("TEXINPUTS", "")
        prefix = os.pathsep.join(search_dirs)
        env["TEXINPUTS"] = f"{prefix}{os.pathsep}{existing}{os.pathsep}"
        return env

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

    def compile_detailed(
        self,
        latex_code: str,
        document_type: str = "resume",
        language: str = "en",
        role: str = "role",
        company: str = "company",
        country: str = "country",
        strategy: str = "targeted_resume",
    ) -> CompileResult:
        """
        Save sanitized LaTeX to `.tex`, run `pdflatex`, parse diagnostics, and
        verify PDF page count against the active strategy ceiling.
        """
        clean_code = self.strip_latex_metadata(self.clean_latex_code(latex_code))

        folder_type = "resumes" if document_type == "resume" else "cover-letters"
        file_doc_type = "resume" if document_type == "resume" else "cover-letter"

        safe_lang = slugify_filename_segment(language, "en", max_length=16)
        safe_role = slugify_filename_segment(role, "role")
        safe_company = slugify_filename_segment(company, "company")
        safe_country = slugify_filename_segment(country, "country")

        project_dir = os.path.join(self.output_dir, folder_type, safe_lang)
        os.makedirs(project_dir, exist_ok=True)

        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%d_%H-%M-%S"
        )
        filename_base = (
            f"{timestamp}_{safe_role}_{safe_company}_{safe_country}_"
            f"{safe_lang}_{file_doc_type}"
        )

        tex_filepath = os.path.join(project_dir, f"{filename_base}.tex")
        pdf_path = os.path.join(project_dir, f"{filename_base}.pdf")

        with open(tex_filepath, "w", encoding="utf-8") as f:
            f.write(clean_code)

        self._ensure_referenced_assets(clean_code, project_dir)
        compile_env = self._build_pdflatex_env(project_dir)

        print(f"📄 LaTeX saved to {tex_filepath}")
        print("🔨 Compiling PDF with pdflatex...")

        try:
            result = subprocess.run(
                [
                    "pdflatex",
                    "-interaction=nonstopmode",
                    f"-output-directory={project_dir}",
                    tex_filepath,
                ],
                capture_output=True,
                text=True,
                env=compile_env,
                check=False,
            )
        except FileNotFoundError:
            error_msg = (
                "pdflatex not found. Please ensure LaTeX is installed on your system."
            )
            print(f"❌ {error_msg}")
            return CompileResult(
                success=False,
                pdf_path="",
                tex_path=tex_filepath,
                sanitized_latex=clean_code,
                log_output=error_msg,
                diagnostics=(LatexDiagnostic(message=error_msg, severity="error"),),
                page_count=None,
                page_overflow=False,
            )

        stdout = result.stdout if isinstance(result.stdout, str) else ""
        stderr = result.stderr if isinstance(result.stderr, str) else ""
        combined_log = "\n".join(part for part in (stdout, stderr) if part).strip()
        diagnostics = tuple(parse_pdflatex_diagnostics(combined_log))
        pdf_exists = os.path.exists(pdf_path)
        page_count = get_pdf_page_count(pdf_path) if pdf_exists else None
        single_page_limit = is_single_page_strategy(strategy, document_type)
        page_overflow = bool(
            single_page_limit and page_count is not None and page_count > 1
        )

        if result.returncode == 0:
            print(f"✅ PDF compiled: {pdf_path}")
            return CompileResult(
                success=True,
                pdf_path=pdf_path,
                tex_path=tex_filepath,
                sanitized_latex=clean_code,
                log_output=combined_log,
                diagnostics=diagnostics,
                page_count=page_count,
                page_overflow=page_overflow,
            )

        print(
            "❌ LaTeX compilation finished with errors. "
            "The PDF might still be generated but could have issues."
        )
        print("Check the logs or the generated .log file in the output directory.")
        return CompileResult(
            success=False,
            pdf_path=pdf_path if pdf_exists else "",
            tex_path=tex_filepath,
            sanitized_latex=clean_code,
            log_output=combined_log,
            diagnostics=diagnostics,
            page_count=page_count,
            page_overflow=page_overflow,
        )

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
        result = self.compile_detailed(
            latex_code=latex_code,
            document_type=document_type,
            language=language,
            role=role,
            company=company,
            country=country,
        )
        return result.pdf_path
