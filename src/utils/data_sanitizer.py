"""
Privacy and data minimization helpers applied before LLM invocation.
"""

import copy
import re
from collections.abc import Callable
from typing import Any

from src.utils.skill_sorter import sort_professional_skills_and_languages

METROPOLITAN_LOCATION_BY_LANG: dict[str, str] = {
    "en": "Paris Area, France",
    "fr": "Région parisienne, France",
    "pt": "Região de Paris, França",
    "pt-br": "Região de Paris, França",
}

_GRANULAR_PARIS_COMMUNES_RE = re.compile(
    r"\b(gif-sur-yvette|palaiseau|orsay|saclay|bures-sur-yvette|massy)\b",
    re.IGNORECASE,
)

_FRANCE_SUFFIX_RE = re.compile(r",\s*(france|fran[çc]a)\s*$", re.IGNORECASE)


def _is_portuguese_lang(lang: str) -> bool:
    return lang.lower().startswith("pt")


def _generalize_institution_location(value: str, lang: str) -> str:
    """Reduce French city/commune institution locations to country level."""
    if _FRANCE_SUFFIX_RE.search(value) or _GRANULAR_PARIS_COMMUNES_RE.search(value):
        if _is_portuguese_lang(lang) or "frança" in value.lower():
            return "França"
        return "France"
    return value


def _generalize_header_location(value: str, lang: str) -> str:
    """Ensure header location uses metropolitan granularity rather than a commune."""
    if _GRANULAR_PARIS_COMMUNES_RE.search(value):
        lang_key = lang.lower()
        if lang_key in METROPOLITAN_LOCATION_BY_LANG:
            return METROPOLITAN_LOCATION_BY_LANG[lang_key]
        if _is_portuguese_lang(lang_key) or "frança" in value.lower():
            return METROPOLITAN_LOCATION_BY_LANG["pt-br"]
        return METROPOLITAN_LOCATION_BY_LANG["en"]
    return value


def _sanitize_localized_value(
    loc: Any,
    normalizer: Callable[[str, str], str],
) -> Any:
    if isinstance(loc, dict):
        return {
            lang: normalizer(val, lang) if isinstance(val, str) else val
            for lang, val in loc.items()
        }
    if isinstance(loc, str):
        return normalizer(loc, "en")
    return loc


def sanitize_professional_data(
    professional_data: dict[str, Any],
    strategy: str,
    target_language: str | None = None,
) -> dict[str, Any]:
    """
    Returns a deep copy of professional_data sanitized for the active strategy.

    When `target_language` is provided, sorts `skills`, `languages`, and
    experience/project `techStackRefs` in strict case-insensitive, accent-aware
    alphabetical order in the target language across all strategies.

    For `generalist_online_resume` (public portfolio download):
    - Strips `contact["phone"]` so the LLM never receives the phone number.
    - Keeps header `location` at metropolitan granularity
      (`Paris Area, France` / `Région parisienne, France` / `Região de Paris, França`).
    - Keeps French institution/organization locations in `education`, `experiences`,
      and `volunteering` at country level (`France` / `França`).

    For all other strategies (`master_cv`, `targeted_resume`, `networking_resume`),
    retains all contact and location fields intact.
    """
    if target_language:
        sanitized: dict[str, Any] = sort_professional_skills_and_languages(
            professional_data, target_language
        )
    else:
        sanitized = copy.deepcopy(professional_data)

    if strategy != "generalist_online_resume":
        return sanitized

    contact = sanitized.get("contact")
    if isinstance(contact, dict):
        contact.pop("phone", None)

    if "location" in sanitized:
        sanitized["location"] = _sanitize_localized_value(
            sanitized["location"], _generalize_header_location
        )

    for edu in sanitized.get("education", []):
        if not isinstance(edu, dict):
            continue
        if "country" in edu:
            edu["country"] = _sanitize_localized_value(
                edu["country"], _generalize_institution_location
            )
        if "location" in edu:
            if isinstance(edu.get("country"), dict):
                edu["location"] = copy.deepcopy(edu["country"])
            else:
                edu["location"] = _sanitize_localized_value(
                    edu["location"], _generalize_institution_location
                )

    for section in ("experiences", "volunteering"):
        for entry in sanitized.get(section, []):
            if isinstance(entry, dict) and "location" in entry:
                entry["location"] = _sanitize_localized_value(
                    entry["location"], _generalize_institution_location
                )

    return sanitized
