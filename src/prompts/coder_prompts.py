"""
Module containing prompts for the Coder Agent.
"""

from src.prompts.strategy_rules import get_default_profile_photo, get_strategy_rules
from src.utils.skill_sorter import format_target_language

_NO_COVER_LETTER_PHOTO_LABEL = (
    "NONE (Cover letters NEVER include a profile photo)"
)


def _resolve_photo_asset_label(
    document_type: str,
    strategy: str,
    profile_photo_filename: str | None,
) -> str:
    if document_type == "cover_letter":
        return _NO_COVER_LETTER_PHOTO_LABEL
    if profile_photo_filename is not None:
        return profile_photo_filename
    return get_default_profile_photo(strategy, document_type) or _NO_COVER_LETTER_PHOTO_LABEL


def get_coder_prompt(
    filtered_content: str,
    document_type: str,
    strategy: str = "targeted_resume",
    profile_photo_filename: str | None = None,
    target_language: str = "en",
) -> str:
    """
    Returns the prompt used for the Coder agent to generate LaTeX.
    """
    doc_type_clean = document_type.replace("_", " ")
    strategy_text = get_strategy_rules(strategy, document_type)
    target_language_label = format_target_language(target_language)
    resolved_photo = _resolve_photo_asset_label(
        document_type, strategy, profile_photo_filename
    )

    return rf"""You are an expert LaTeX programmer.
Based on the following experience points and the Reasoner's blueprint, generate a COMPLETE,
professional, and compilable LaTeX {doc_type_clean} written strictly in {target_language_label}.
You must include the document class (e.g., \documentclass{{article}}),
preamble, and \begin{{document}} ... \end{{document}}.
Always render the candidate's full name in the document header in standard black (`\textbf{{...}}`) across all resume strategies (`master_cv`, `generalist_online_resume`, `targeted_resume`, `networking_resume`); NEVER apply `\color{{primary}}` or `\textcolor{{primary}}{{...}}` to the candidate's name (reserve `primary` exclusively for section headings, section rules, and the circular profile photo border).
Always include PDF metadata sanitization in the preamble (`\pdfinfoomitdate=1`, `\pdfsuppressptexinfo=-1`, `\ifdefined\pdftrailerid\pdftrailerid{{}}\fi`, and `\hypersetup{{pdftitle={{...}}, pdfauthor={{...}}, pdfcreator={{}}, pdfproducer={{}}}}` immediately after loading `hyperref`).
Treat internal Reasoner annotations (`[TARGET MATCH]`, `[SECONDARY ENTRY]`, and `[Why?](#why "...")` rationale tooltips) strictly as internal guidance; NEVER print them verbatim in the final LaTeX output.
Generate ONLY valid LaTeX code without any markdown formatting or explanations.

Target Language: {target_language_label}
Profile Photo Asset (use ONLY when the active strategy requires a photo): {resolved_photo}

{strategy_text}

Reasoner's Blueprint & Experience points:
{filtered_content}"""


def get_coder_retry_prompt(
    broken_latex: str,
    error_feedback: str,
    document_type: str = "resume",
    strategy: str = "targeted_resume",
    profile_photo_filename: str | None = None,
    target_language: str = "en",
    page_count: int | None = None,
) -> str:
    """
    Returns the prompt used to repair LaTeX compile errors or page overflows.
    """
    doc_type_clean = document_type.replace("_", " ")
    strategy_text = get_strategy_rules(strategy, document_type)
    target_language_label = format_target_language(target_language)
    resolved_photo = _resolve_photo_asset_label(
        document_type, strategy, profile_photo_filename
    )

    page_note = (
        f"Current Compiled Page Count: {page_count} "
        "(tighten vertical spacing or trim bullet length to fit strictly on 1 page if required by the strategy)."
        if page_count is not None
        else "Current Compiled Page Count: unknown (compilation failed before producing a valid PDF)."
    )

    return rf"""You are an expert LaTeX programmer repairing a generated LaTeX {doc_type_clean} written strictly in {target_language_label}.
Fix every reported compilation error, layout problem, or user-requested correction below without inventing candidate facts or breaking the active strategy constraints.
Always keep the candidate's full name in standard black (`\textbf{{...}}`) and preserve all PDF metadata sanitization directives (`\pdfinfoomitdate=1`, `\pdfsuppressptexinfo=-1`, `\ifdefined\pdftrailerid\pdftrailerid{{}}\fi`, and `\hypersetup{{...pdfcreator={{}}, pdfproducer={{}}}}`).
Generate ONLY complete, valid, compilable LaTeX code without any markdown formatting or explanations.

Target Language: {target_language_label}
Profile Photo Asset (use ONLY when the active strategy requires a photo): {resolved_photo}
{page_note}

Feedback & Compiler Errors to Fix:
{error_feedback}

Active Strategy Rules:
{strategy_text}

Current LaTeX Source to Repair:
{broken_latex}"""
