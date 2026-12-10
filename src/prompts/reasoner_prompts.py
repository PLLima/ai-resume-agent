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
3. STRICTLY obey any `[TARGET MATCH]` cardinality caps and total entry limits specified in `{{strategy_rules}}` (for example, Continental Standard `targeted_resume` allows AT MOST 1 `[TARGET MATCH]` entry across all projects and experiences to guarantee a strict 1-page fit).
4. For EACH included resume/CV entry across ALL strategies (including `master_cv`, where the tooltip explains the entry's core positioning or archival ordering significance) — and for EACH planned cover-letter paragraph or framing choice — you MUST attach a concise hover-tooltip rationale directly after the item title using standard Markdown link-title syntax: `[Why?](#why "1-2 concise sentences explaining why this entry or wording angle was chosen over alternatives")`. Write clean Markdown without raw LaTeX math symbols like `$\\rightarrow$` (use `->` or Unicode `→`), and avoid repeating the rationale as a separate sub-bullet when the tooltip already states it."""
