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

Analyze the data against the job description and produce the structured blueprint strictly in {target_language_label}. Output a structured blueprint detailing:
1. Which `educations`, `experiences`, `projects`, `volunteering`, and `achievements` entries to include. By default, include the highest level of completed education and ongoing ones. Limit to 2-3 educations maximum, prioritizing the two best ones.
2. For EACH included entry, you MUST explicitly tag it with either:
 - [TARGET MATCH]: If the entry directly addresses core technical/business requirements of the job description.
 - [SECONDARY ENTRY]: If the entry is included for background, timeline continuity, or supplementary soft skills.
3. STRICTLY obey any `[TARGET MATCH]` cardinality caps and total entry limits specified in `{{strategy_rules}}` (for example, Continental Standard `targeted_resume` allows AT MOST 1 `[TARGET MATCH]` entry across all projects and experiences to guarantee a strict 1-page fit)."""
