"""
Privacy and data minimization helpers applied before LLM invocation.
"""

import copy
import re
from collections.abc import Callable
from typing import Any

from src.utils.skill_sorter import (
    normalize_language_code,
    sort_professional_skills_and_languages,
)

METROPOLITAN_LOCATION_BY_LANG: dict[str, str] = {
    "en": "Paris Area, France",
    "fr": "Région parisienne, France",
    "pt": "Região de Paris, França",
    "pt-br": "Região de Paris, França",
}

_KNOWN_LOCALE_KEYS: frozenset[str] = frozenset(
    {
        "en",
        "en-us",
        "en-gb",
        "fr",
        "fr-fr",
        "pt",
        "pt-br",
        "pt-pt",
        "es",
        "de",
        "it",
    }
)

_GRANULAR_PARIS_COMMUNES_RE = re.compile(
    r"\b(gif-sur-yvette|palaiseau|orsay|saclay|bures-sur-yvette|massy)\b",
    re.IGNORECASE,
)

_FRANCE_SUFFIX_RE = re.compile(r",\s*(france|fran[çc]a)\s*$", re.IGNORECASE)


def _is_portuguese_lang(lang: str) -> bool:
    return lang.lower().startswith("pt")


def _is_localized_value(value: Any) -> bool:
    if value is None or isinstance(value, str):
        return True
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_localized_mapping(obj: Any) -> bool:
    """
    Detect LocalizedString (`dict[locale, str]`) or LocalizedArray (`dict[locale, list[str]]`)
    mappings without matching non-localized objects such as `contact`, `timeline`, or `metadata`.
    """
    if not isinstance(obj, dict) or not obj:
        return False
    normalized_keys = {str(k).strip().lower().replace("_", "-") for k in obj}
    if not normalized_keys.issubset(_KNOWN_LOCALE_KEYS):
        return False
    return all(_is_localized_value(v) for v in obj.values())


def _has_non_empty_localized_value(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return len(value) > 0
    return False


def _select_localized_entry(
    mapping: dict[str, Any], target_language: str
) -> dict[str, Any]:
    """
    Retain only the single locale entry matching `target_language` (with safe
    fallback to base language or `en` when the target translation is missing or empty).
    """
    lowered_to_orig: dict[str, str] = {
        str(k).strip().lower().replace("_", "-"): str(k) for k in mapping
    }
    normalized = normalize_language_code(target_language)
    candidates: list[str] = [normalized]
    if normalized == "pt-br":
        candidates.append("pt")
    elif "-" in normalized:
        candidates.append(normalized.split("-", 1)[0])
    if "en" not in candidates:
        candidates.append("en")

    for candidate in candidates:
        orig_key = lowered_to_orig.get(candidate)
        if orig_key is not None and _has_non_empty_localized_value(mapping[orig_key]):
            return {orig_key: copy.deepcopy(mapping[orig_key])}

    for candidate in candidates:
        orig_key = lowered_to_orig.get(candidate)
        if orig_key is not None and mapping[orig_key] is not None:
            return {orig_key: copy.deepcopy(mapping[orig_key])}

    for orig_key, val in mapping.items():
        if _has_non_empty_localized_value(val):
            return {str(orig_key): copy.deepcopy(val)}

    first_key = next(iter(mapping))
    return {str(first_key): copy.deepcopy(mapping[first_key])}


def prune_non_target_languages(data: Any, target_language: str) -> Any:
    """
    Recursively prune all non-target locale entries from `LocalizedString` and
    `LocalizedArray` dicts while preserving the single-key localized schema.
    """
    if _is_localized_mapping(data):
        return _select_localized_entry(data, target_language)
    if isinstance(data, dict):
        return {
            key: prune_non_target_languages(value, target_language)
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [prune_non_target_languages(item, target_language) for item in data]
    return data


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
    *,
    prune_other_languages: bool = True,
) -> dict[str, Any]:
    """
    Returns a deep copy of professional_data sanitized for the active strategy.

    When `target_language` is provided:
    - Sorts `skills`, `languages`, and experience/project `techStackRefs` in strict
      case-insensitive, accent-aware alphabetical order in the target language across
      all strategies.
    - Prunes non-target language translations from `LocalizedString` and
      `LocalizedArray` fields (when `prune_other_languages=True`) to cut prompt token
      usage and prevent cross-language leakage.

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

    if strategy == "generalist_online_resume":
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

    if target_language and prune_other_languages:
        sanitized = prune_non_target_languages(sanitized, target_language)

    return sanitized
