"""
Target-language alphabetical sorting helpers for skills, techStackRefs, and spoken languages.
"""

import copy
import unicodedata
from collections.abc import Iterable
from typing import Any

_LIGATURE_MAP: dict[str, str] = {
    "œ": "oe",
    "æ": "ae",
}

_LANGUAGE_LABELS: dict[str, str] = {
    "en": "English (en)",
    "fr": "French (fr)",
    "pt-br": "Brazilian Portuguese (pt-br)",
}


def normalize_language_code(target_language: str) -> str:
    """Normalizes language codes (e.g., 'pt', 'pt_BR', 'PT-BR' -> 'pt-br')."""
    code = target_language.strip().lower().replace("_", "-")
    if code in ("pt", "pt-br"):
        return "pt-br"
    return code


def format_target_language(target_language: str) -> str:
    """Formats a language code into an explicit display label for LLM prompts."""
    normalized = normalize_language_code(target_language)
    return _LANGUAGE_LABELS.get(normalized, normalized)


def get_localized_text(value: Any, target_language: str) -> str:
    """
    Extracts the localized string matching target_language from a LocalizedString dict,
    or returns the string directly if value is already a plain string.
    """
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict):
        return ""

    lowered_map: dict[str, str] = {
        str(k).strip().lower().replace("_", "-"): v.strip()
        for k, v in value.items()
        if isinstance(v, str) and v.strip()
    }
    if not lowered_map:
        return ""

    normalized = normalize_language_code(target_language)
    candidates: list[str] = [normalized]
    if normalized == "pt-br":
        candidates.append("pt")
    elif "-" in normalized:
        candidates.append(normalized.split("-", 1)[0])
    candidates.append("en")

    for key in candidates:
        if key in lowered_map:
            return lowered_map[key]

    return next(iter(lowered_map.values()))


def localized_sort_key(text: str) -> tuple[str, str, str]:
    """
    Builds an accent-aware, case-insensitive alphabetical sort key using NFKD
    normalization so diacritics (e.g., 'Á', 'É', 'Ç', 'ê') sort alongside their
    base letters in the target language while preserving deterministic tie-breaking.
    """
    cleaned = text.strip()
    normalized = unicodedata.normalize("NFKD", cleaned)
    base_chars = [ch for ch in normalized if not unicodedata.combining(ch)]
    base_folded = "".join(base_chars).casefold()
    for ligature, expansion in _LIGATURE_MAP.items():
        if ligature in base_folded:
            base_folded = base_folded.replace(ligature, expansion)
    return (base_folded, normalized.casefold(), cleaned)


def _is_soft_skill_category(category: Any) -> bool:
    return isinstance(category, str) and "soft" in category.lower()


def _skill_group_key(skill: dict[str, Any]) -> tuple[str, str]:
    raw_cat = skill.get("category")
    raw_sub = skill.get("subCategory")
    cat = raw_cat.strip().lower() if isinstance(raw_cat, str) else ""
    sub = raw_sub.strip().lower() if isinstance(raw_sub, str) else ""
    return (cat, sub)


def sort_skills(
    skills: Iterable[dict[str, Any]],
    target_language: str,
) -> list[dict[str, Any]]:
    """
    Sorts skill documents with Hard Skills preceding Soft Skills, grouping entries
    by (category, subCategory) in encounter order and sorting each group in strict
    case-insensitive, accent-aware alphabetical order in target_language.
    """
    skill_list = [s for s in skills if isinstance(s, dict)]
    group_order: dict[tuple[str, str], int] = {}
    for skill in skill_list:
        group = _skill_group_key(skill)
        if group not in group_order:
            group_order[group] = len(group_order)

    return sorted(
        skill_list,
        key=lambda skill: (
            1 if _is_soft_skill_category(skill.get("category")) else 0,
            group_order[_skill_group_key(skill)],
            localized_sort_key(
                get_localized_text(skill.get("name"), target_language)
            ),
        ),
    )


def sort_spoken_languages(
    languages: Iterable[Any],
    target_language: str,
) -> list[Any]:
    """
    Sorts spoken language entries in strict case-insensitive, accent-aware
    alphabetical order in target_language.
    """

    def _entry_key(entry: Any) -> tuple[str, str, str]:
        if isinstance(entry, dict):
            raw_label = entry.get("language")
            if raw_label is None:
                raw_label = entry.get("name")
            return localized_sort_key(get_localized_text(raw_label, target_language))
        return localized_sort_key(get_localized_text(entry, target_language))

    return sorted(languages, key=_entry_key)


def sort_tech_stack_refs(
    tech_stack_refs: Iterable[Any],
    skills_by_id: dict[str, dict[str, Any]],
    target_language: str,
) -> list[Any]:
    """
    Sorts a list of `techStackRefs` (skill IDs, embedded skill dicts, or raw strings)
    so Hard Skills precede Soft Skills and entries within each group are sorted in
    strict case-insensitive, accent-aware alphabetical order in target_language.
    """

    def _ref_key(ref: Any) -> tuple[int, tuple[str, str, str]]:
        if isinstance(ref, dict):
            is_soft = 1 if _is_soft_skill_category(ref.get("category")) else 0
            label = get_localized_text(ref.get("name"), target_language)
            return (is_soft, localized_sort_key(label))

        skill = skills_by_id.get(str(ref))
        if skill is not None:
            is_soft = 1 if _is_soft_skill_category(skill.get("category")) else 0
            label = get_localized_text(skill.get("name"), target_language)
            return (is_soft, localized_sort_key(label))

        return (0, localized_sort_key(str(ref)))

    return sorted(tech_stack_refs, key=_ref_key)


def sort_professional_skills_and_languages(
    professional_data: dict[str, Any],
    target_language: str,
) -> dict[str, Any]:
    """
    Returns a deep copy of professional_data with `skills`, `languages`, and all
    experience/project `techStackRefs` sorted alphabetically in target_language.
    """
    sorted_data: dict[str, Any] = copy.deepcopy(professional_data)

    raw_skills = sorted_data.get("skills")
    skills_by_id: dict[str, dict[str, Any]] = {}
    if isinstance(raw_skills, list):
        sorted_skills = sort_skills(raw_skills, target_language)
        sorted_data["skills"] = sorted_skills
        for skill in sorted_skills:
            if "_id" in skill:
                skills_by_id[str(skill["_id"])] = skill

    raw_languages = sorted_data.get("languages")
    if isinstance(raw_languages, list):
        sorted_data["languages"] = sort_spoken_languages(
            raw_languages, target_language
        )

    for section in ("experiences", "projects"):
        entries = sorted_data.get(section)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("techStackRefs"), list):
                entry["techStackRefs"] = sort_tech_stack_refs(
                    entry["techStackRefs"], skills_by_id, target_language
                )

    return sorted_data
