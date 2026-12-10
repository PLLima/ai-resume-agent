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
You must include the document class (`\documentclass[10pt, letterpaper]{{article}}`),
preamble, and \begin{{document}} ... \end{{document}}.
Always enforce the candidate's canonical visual identity:
- Exact color palette: `\definecolor{{primary}}{{RGB}}{{165, 39, 51}}`, `\definecolor{{secondary}}{{RGB}}{{211, 69, 83}}`, `\definecolor{{darkgray}}{{RGB}}{{85, 85, 85}}` (NEVER use blue or arbitrary accent colors), with `\usepackage[colorlinks=true, urlcolor=secondary, pdfborder={{0 0 0}}]{{hyperref}}`.
- Section headings (resumes): `\titleformat{{\section}}{{\large\bfseries\color{{primary}}}}{{}}{{0em}}{{\MakeUppercase}}[\color{{primary}}\titlerule]` and `\setlength{{\emergencystretch}}{{2em}}` (or `1.5em` on 1-page resumes) with `\newcommand{{\resumeExperience}}[4]{{\par\vspace{{0.7mm}}\noindent\makebox[\linewidth][s]{{\textbf{{#1}} \hfill \textcolor{{darkgray}}{{#2}}}}\par\noindent\makebox[\linewidth][s]{{\textit{{#3}} \hfill \textcolor{{darkgray}}{{#4}}}}\par}}` (using `1.5mm` on `master_cv`). Positional arguments are FIXED: `#1` = Institution/Company (**bold** left), `#2` = Location (gray right), `#3` = Degree/Role (*italic* left), `#4` = Abbreviated Dates (gray right) — NEVER swap Location and Dates or put Role before Company.
- Candidate header: Always render the candidate's full name in the document header in standard black (`\textbf{{...}}`) across all resume strategies (`master_cv`, `generalist_online_resume`, `targeted_resume`, `networking_resume`) and cover letters; NEVER apply `\color{{primary}}` or `\textcolor{{primary}}{{...}}` to the candidate's name (reserve `primary` exclusively for section headings, section rules, and the circular profile photo border). Copy every contact detail verbatim from `Verified Candidate Header Metadata` — ALWAYS wrap the candidate email (even if tokenized as `CANDIDATEEMAILTOKEN`) in `\href{{mailto:<email>}}{{<email>}}`, and ALWAYS wrap LinkedIn, GitHub, and website in `\href{{https://...}}{{<clean-domain-path>}}`.
- Photo-bearing resumes (Continental / Master CV): Use a side-by-side minipage split (`0.75\textwidth` / `0.25\textwidth`, or `0.78\textwidth` / `0.22\textwidth` for 1-page Continental) separated by `\hfill`, placing `{{\Huge \textbf{{...}}}}` (or `\huge` on 1-page) + `\usepackage{{fontawesome5}}` contact icons (`\faMapMarker*`, `\faPhone`, `\faEnvelope`, `\faGlobe`, `\faLinkedin`, `\faGithub`) in `\textcolor{{darkgray}}{{...}}` on the left, and a right-aligned TikZ circular clipped photo (`\node[circle, draw=primary, line width=1.5pt, minimum size=2.4cm, path picture={{\node at (path picture bounding box.center) {{\includegraphics[width=2.4cm, keepaspectratio]{{<photo>}}}};}}] {{}};`, or `2.1cm` on 1-page Continental) on the right so it never overflows the margin.
- Photo-free resumes (Anglo-Saxon): Use a clean 2-line centered header WITHOUT FontAwesome icons (`{{\centering {{\huge \textbf{{...}}}} \\ \vspace{{1mm}} \textcolor{{darkgray}}{{<Location> \quad \textbar \quad <Phone> \quad \textbar \quad \href{{mailto:<email>}}{{<email>}}}} \\ \textcolor{{darkgray}}{{\href{{https://...}}{{linkedin.com/in/...}} \quad \textbar \quad \href{{https://...}}{{github.com/...}} \quad \textbar \quad \href{{https://...}}{{pllima.com}}}}\par}}`, omitting `<Phone>` on `generalist_online_resume`). NEVER cram all 6 contact items onto a single wrapping line.
- Cover letters: Use `left=1in, top=0.6in, right=1in, bottom=0.6in`, `\setlength{{\parindent}}{{0pt}}`, `\setlength{{\parskip}}{{0.8em}}`, `\pagestyle{{empty}}`, the exact same clean 2-line centered black-name header WITHOUT `fontawesome5` icons + `\vspace{{-2mm}}\textcolor{{primary}}{{\hrule}}\vspace{{6mm}}`, the explicit localized full date from `Verified Candidate Header Metadata` (NEVER bare `\today`), `\vspace{{3mm}}`, recipient block with ONLY line 1 (team/department) in `\textbf{{...}}` and company/city lines regular weight, `\vspace{{3mm}}`, salutation, 5 well-paced paragraphs with selective `\textbf{{...}}` anchors and en-dashes `--` (NEVER `---`), closing salutation, `\vspace{{1mm}}\includegraphics[height=1.4cm]{{Signature.pdf}}`, and printed full name.
- Emphasis, Verbatim Preservation & Right-Aligned GitHub Note: Translate standard Markdown `**bold**` strictly to `\textbf{{...}}` and `*italic*` strictly to `\textit{{...}}` (NEVER print raw `*` or drop bold emphasis from Education, Projects, Experience, Summary, or Cover Letter prose). Render the complete, unabridged bullet sentences from the blueprint without truncating metrics or qualifiers. On `targeted_resume` and `generalist_online_resume`, right-align the Projects GitHub note via `\par\vspace{{0.5mm}}\noindent\hfill\textit{{\footnotesize * Additional projects and full source codes are available on my \href{{https://github.com/PLLima/}}{{GitHub profile}}.}}\par\vspace{{-1mm}}` (localized in FR/PT-BR).
- Managed Cloudinary assets (`ProfilePhoto.jpg`, `ProfilePhoto_light.jpg`, `Signature.pdf`) are automatically hydrated into the `pdflatex` search path; always reference these exact bare filenames with `\includegraphics` (never relative directory prefixes).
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
Always preserve the canonical crimson visual identity (`\definecolor{{primary}}{{RGB}}{{165, 39, 51}}`, `\definecolor{{secondary}}{{RGB}}{{211, 69, 83}}`, `\definecolor{{darkgray}}{{RGB}}{{85, 85, 85}}`), keep the candidate's full name in standard black (`\textbf{{...}}`), reference bare synced asset filenames (`ProfilePhoto.jpg`, `ProfilePhoto_light.jpg`, `Signature.pdf`), and preserve all PDF metadata sanitization directives (`\pdfinfoomitdate=1`, `\pdfsuppressptexinfo=-1`, `\ifdefined\pdftrailerid\pdftrailerid{{}}\fi`, and `\hypersetup{{...pdfcreator={{}}, pdfproducer={{}}}}`).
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
