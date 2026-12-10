"""
Module containing prompts for the Reasoner Agent.
"""

import json
from typing import Any

from src.prompts.strategy_rules import get_strategy_rules
from src.utils.skill_sorter import format_target_language


def get_reasoner_prompt(
    job_description: str,
    professional_data: dict[str, Any],
    strategy: str = "targeted_resume",
    document_type: str = "resume",
    target_language: str = "en",
) -> str:
    """
    Returns the prompt used for the Reasoner agent.
    """
    strategy_text = get_strategy_rules(strategy, document_type)
    target_language_label = format_target_language(target_language)
    serialized_data = json.dumps(professional_data, ensure_ascii=False, default=str)

    if document_type == "cover_letter":
        return f"""You are an Executive Career Strategist and Hiring Specialist designing a tailored Cover Letter.
Target Document Type: Cover Letter (strictly 1-page narrative business letter — NEVER a resume)
Target Language: {target_language_label}
Here is the job description and employer context: '{job_description}'.

{strategy_text}

Here is the candidate's professional data (JSON format):
{serialized_data}

Analyze the candidate's profile against the job description and employer web brief, and produce a structured Cover Letter Narrative Blueprint strictly in {target_language_label}. Output clean Markdown detailing:
1. **Letter Framing & Recipient Block:** Target role (and Job ID if present), specific hiring team/office address, localized formal salutation, cultural register/tone calibrated to the employer archetype, and concise candidate positioning (double-degree milestones, language fluency, work authorization, and availability window).
2. **Employer Hooks & Alignment Thesis:** 2 to 4 concrete technical, product, platform, or business hooks drawn from the job description and company web brief, mapped directly to the candidate's core value thesis.
3. **Paragraph-by-Paragraph Narrative Plan (Paragraphs 1 to 5):** For EACH planned paragraph (Paragraph 1: Opening Hook & Positioning, Paragraph 2: Core Technical Proof, Paragraph 3: Collaboration/Delivery & Breadth, Paragraph 4: Company-Specific Motivation, Paragraph 5: Concise Closing & Sign-Off), specify:
 - The core narrative angle and key message.
 - Which 2 to 3 verified projects, experiences, or coursework facts (with exact metrics from the candidate JSON) will serve as concrete proof points — staying consistent with any reference resume without copying resume bullet structure.
 - Specific anchor phrases to mark in standard Markdown `**bold**` (target role, availability window, flagship project names, key stack/metrics, and leadership roles) plus domain terminology to weave naturally into prose.
4. **Hover-Tooltip Rationales (Mandatory):** Directly after EACH employer hook and EACH planned paragraph heading/story choice, attach a concise hover-tooltip rationale using standard Markdown link-title syntax: `[Why?](#why "1-2 concise sentences explaining why this hook, story, or wording angle maximizes impact for this employer")`.
5. **Strict Non-Resume Boundaries:** NEVER output resume sections (`Education`, `Skills & Languages`, `Projects`, `Experience`, `Achievements`), NEVER emit `[TARGET MATCH]` or `[SECONDARY ENTRY]` tags, NEVER include a profile photo or `Interests` section, and write clean Markdown without raw LaTeX math symbols like `$\\rightarrow$` (use `->` or Unicode `→`)."""

    return f"""You are an HR Specialist.
Target Language: {target_language_label}
Here is the job description: '{job_description}'.

{strategy_text}

Here is the candidate's professional data (JSON format):
{serialized_data}

Analyze the data against the job description and produce the structured blueprint strictly in {target_language_label}. Output a structured Markdown blueprint detailing:
1. Which `educations`, `experiences`, `projects`, `volunteering`, and `achievements` entries to include. For all 1-page resumes (`targeted_resume`, `networking_resume`, `generalist_online_resume`), include ONLY the candidate's latest/highest education level — specifically the ongoing university/higher-education degree(s) (max 2 entries) — and OMIT earlier secondary/high-school or technical-high-school diplomas to preserve vertical space. Include all education entries ONLY for `master_cv`.
2. For EACH included entry, you MUST explicitly tag it with either:
 - [TARGET MATCH]: If the entry directly addresses core technical/business requirements of the job description.
 - [SECONDARY ENTRY]: If the entry is included for background, timeline continuity, or supplementary soft skills.
3. STRICTLY obey any `[TARGET MATCH]` cardinality caps, canonical section ordering (`Professional Summary` across ALL resume tiers including `master_cv` — NEVER bare `Summary` or `Professional Objective`, NEVER prepend `SEEKING ...` headlines outside `networking_resume`, and NEVER emit `focusAreas` blocks), tailored skills filtering (select role-relevant hard skills rather than dumping every unrelated skill on targeted/networking resumes), and total entry limits specified in `{{strategy_rules}}` (for example, Continental Standard `targeted_resume` allows AT MOST 1 `[TARGET MATCH]` entry across all projects and experiences to guarantee a strict 1-page fit).
4. **Verbatim Descriptions, Emphasis, Verified URLs & Abbreviated Dates (CRITICAL):** Copy the COMPLETE, unabridged wording, every standard Markdown `**bold**` / `*italic*` marker (`resumeDescription`, `briefDescription`, `detailedDescription`, `highlights`, `i18n_strings.about`), and every verified entry URL (`institutionUrl`, `companyUrl`, `url`, `organizationUrl`, `link`) from the candidate JSON into the blueprint across ALL resume tiers and languages (`en`, `fr`, `pt-br`) — NEVER condense, truncate, or strip `**bold**` markers or verified URLs. Always format resume dates using abbreviated months (`Jan`, `Feb`, `Mar`, `Apr`, `May`, `Jun`, `Jul`, `Aug`, `Sep`, `Oct`, `Nov`, `Dec` in EN; localized abbreviations in FR/PT-BR) with en-dashes (`--` / `–`), e.g., `Expected: Jun 2027`, `Oct 2024 – Jan 2025`; NEVER include `startDate` on `Education` entries (even on `master_cv`), and format multi-date achievements strictly as year-only `YYYY & YYYY` (e.g., `2018 & 2019`, NEVER `Nov 2018 – Nov 2019`).
5. For EACH included resume/CV entry across ALL strategies (including `master_cv`, where the tooltip explains the entry's core positioning or archival ordering significance) — and for EACH planned cover-letter paragraph or framing choice — you MUST attach a concise hover-tooltip rationale directly after the item title using standard Markdown link-title syntax: `[Why?](#why "1-2 concise sentences explaining why this entry or wording angle was chosen over alternatives")`. Write clean Markdown without raw LaTeX math symbols like `$\\rightarrow$` (use `->` or Unicode `→`), and avoid repeating the rationale as a separate sub-bullet when the tooltip already states it."""
