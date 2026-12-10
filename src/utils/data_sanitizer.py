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

# MongoDB prose fields store bold spans as single-asterisk `*phrase*` (0 `**` in DB).
# Normalize to standard Markdown `**phrase**` so Stage 1 Markdown rendering and
# Stage 2 LaTeX emphasis (`**bold**` -> `\textbf{}`, `*italic*` -> `\textit{}`) align.
_PROSE_EMPHASIS_FIELDS: frozenset[str] = frozenset(
    {
        "resumeDescription",
        "briefDescription",
        "detailedDescription",
        "highlights",
        "summary",
        "description",
        "about",
        "tagline",
    }
)
_DB_SINGLE_ASTERISK_BOLD_RE = re.compile(
    r"(?<!\*)\*(?!\s|\*)([^*\n]+?)(?<!\s)\*(?!\*)"
)
_YEAR_PREFIX_RE = re.compile(r"^(\d{4})")
_INTERNAL_DB_KEYS: frozenset[str] = frozenset(
    {
        "_id",
        "displayOrder",
        "showOnWebsite",
        "priorityScore",
        "displayTitle",
        "linkText",
        "createdAt",
        "updatedAt",
        "__v",
    }
)
_SKILL_SUBCATEGORY_ORDER: tuple[str, ...] = (
    "Languages",
    "Frameworks & Libraries",
    "Tools & Environments",
    "Core Competencies",
    "Soft Skills",
)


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


def _normalize_single_asterisk_bold(text: str) -> str:
    """Convert MongoDB `*phrase*` bold markers into standard Markdown `**phrase**`."""
    return _DB_SINGLE_ASTERISK_BOLD_RE.sub(r"**\1**", text)


def _normalize_prose_value(value: Any) -> Any:
    if isinstance(value, str):
        return _normalize_single_asterisk_bold(value)
    if isinstance(value, list):
        return [_normalize_prose_value(item) for item in value]
    if isinstance(value, dict):
        return {k: _normalize_prose_value(v) for k, v in value.items()}
    return value


def normalize_emphasis_markers(data: Any) -> Any:
    """
    Recursively convert MongoDB single-asterisk `*bold*` markers inside prose
    fields (`resumeDescription`, `briefDescription`, `detailedDescription`,
    `highlights`, `summary`, `description`) into standard Markdown `**bold**`.
    Leaves URLs, contact values, skill names, and existing `**bold**` spans untouched.
    """
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            if key in _PROSE_EMPHASIS_FIELDS:
                result[key] = _normalize_prose_value(value)
            else:
                result[key] = normalize_emphasis_markers(value)
        return result
    if isinstance(data, list):
        return [normalize_emphasis_markers(item) for item in data]
    return data


def _extract_first_str(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for v in value.values():
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _strip_internal_keys(node: Any) -> Any:
    if isinstance(node, dict):
        cleaned: dict[str, Any] = {}
        for key, val in node.items():
            if key in _INTERNAL_DB_KEYS:
                continue
            cleaned_val = _strip_internal_keys(val)
            if key == "metadata" and isinstance(cleaned_val, dict) and not cleaned_val:
                continue
            cleaned[key] = cleaned_val
        return cleaned
    if isinstance(node, list):
        return [_strip_internal_keys(item) for item in node]
    return node


def _compact_skills(
    skills: Any, *, omit_soft_skills: bool
) -> dict[str, list[str]] | Any:
    """Group verbose MongoDB skill objects into `{subCategory: [name, ...]}`."""
    if not isinstance(skills, list) or not skills or not isinstance(skills[0], dict):
        return skills

    grouped: dict[str, list[str]] = {}
    for entry in skills:
        if not isinstance(entry, dict):
            continue
        category = str(entry.get("category") or "").strip().lower()
        if omit_soft_skills and category == "soft_skill":
            continue
        sub = str(entry.get("subCategory") or "").strip()
        if not sub:
            sub = "Soft Skills" if category == "soft_skill" else "Core Competencies"
        name = _extract_first_str(entry.get("name"))
        if not name:
            continue
        bucket = grouped.setdefault(sub, [])
        if name not in bucket:
            bucket.append(name)

    ordered: dict[str, list[str]] = {}
    for key in _SKILL_SUBCATEGORY_ORDER:
        if key in grouped:
            ordered[key] = grouped[key]
    for key, values in grouped.items():
        if key not in ordered:
            ordered[key] = values
    return ordered


def _is_ongoing_education(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    meta = item.get("metadata")
    return isinstance(meta, dict) and meta.get("ongoing") is True


def _compact_education(
    entries: Any, *, one_page_scope: bool, drop_resume_summary: bool = False
) -> list[Any] | Any:
    if not isinstance(entries, list):
        return entries

    selected = entries
    if one_page_scope:
        ongoing = [item for item in entries if _is_ongoing_education(item)]
        if ongoing:
            selected = ongoing[:2]

    compacted: list[Any] = []
    for item in selected:
        if not isinstance(item, dict):
            compacted.append(item)
            continue
        entry = dict(item)
        timeline = entry.get("timeline")
        if isinstance(timeline, dict):
            cleaned_timeline = dict(timeline)
            cleaned_timeline.pop("startDate", None)
            entry["timeline"] = cleaned_timeline
        if one_page_scope:
            entry.pop("detailedDescription", None)
            entry.pop("highlights", None)
            entry.pop("briefDescription", None)
        elif drop_resume_summary:
            entry.pop("resumeDescription", None)
            entry.pop("briefDescription", None)
        compacted.append(entry)
    return compacted


def _compact_entries(
    entries: Any,
    *,
    drop_detailed: bool = False,
    drop_brief_when_detailed: bool = False,
) -> list[Any] | Any:
    if not isinstance(entries, list):
        return entries
    result: list[Any] = []
    for item in entries:
        if not isinstance(item, dict):
            result.append(item)
            continue
        entry = dict(item)
        if drop_detailed:
            entry.pop("detailedDescription", None)
        elif drop_brief_when_detailed and entry.get("detailedDescription"):
            entry.pop("briefDescription", None)
        result.append(entry)
    return result


def _achievement_latest_date(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    raw_dates = item.get("dateIssued")
    if isinstance(raw_dates, list):
        cleaned = [str(d).strip() for d in raw_dates if str(d).strip()]
        return max(cleaned) if cleaned else ""
    if isinstance(raw_dates, str):
        return raw_dates.strip()
    return ""


def _format_achievement_date_issued(raw_dates: Any) -> Any:
    """
    Format multi-date `dateIssued` arrays (`['2018-11', '2019-11']`) into
    year-only `'2018 & 2019'` strings while unwrapping single-date arrays
    (`['2025-09']` -> `'2025-09'`).
    """
    if not isinstance(raw_dates, list):
        return raw_dates
    cleaned = [str(d).strip() for d in raw_dates if str(d).strip()]
    if not cleaned:
        return raw_dates
    if len(cleaned) == 1:
        return cleaned[0]

    years: list[str] = []
    for token in sorted(cleaned):
        match = _YEAR_PREFIX_RE.match(token)
        if match is None:
            return cleaned
        year = match.group(1)
        if year not in years:
            years.append(year)
    return " & ".join(years) if len(years) > 1 else years[0]


def _compact_achievements(entries: Any) -> list[Any] | Any:
    if not isinstance(entries, list):
        return entries
    by_title = sorted(
        entries,
        key=lambda item: (
            _extract_first_str(item.get("event")).casefold()
            if isinstance(item, dict)
            else ""
        ),
    )
    ordered = sorted(by_title, key=_achievement_latest_date, reverse=True)
    compacted: list[Any] = []
    for item in ordered:
        if not isinstance(item, dict):
            compacted.append(item)
            continue
        entry = dict(item)
        if "dateIssued" in entry:
            entry["dateIssued"] = _format_achievement_date_issued(entry["dateIssued"])
        compacted.append(entry)
    return compacted


def _build_skill_id_lookup(skills: Any) -> dict[str, tuple[str, str]]:
    """Map stringified MongoDB skill `_id` to `(category, localized_name)`."""
    lookup: dict[str, tuple[str, str]] = {}
    if not isinstance(skills, list):
        return lookup
    for entry in skills:
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("_id")
        if raw_id is None:
            continue
        name = _extract_first_str(entry.get("name"))
        if not name:
            continue
        category = str(entry.get("category") or "").strip().lower()
        lookup[str(raw_id)] = (category, name)
    return lookup


def _is_hex_object_id(value: str) -> bool:
    return len(value) == 24 and all(ch in "0123456789abcdefABCDEF" for ch in value)


def _resolve_single_ref_list(
    refs: list[Any],
    skill_lookup: dict[str, tuple[str, str]],
    *,
    omit_soft_skills: bool,
) -> list[str]:
    hard: list[str] = []
    soft: list[str] = []
    for ref in refs:
        ref_key = str(ref)
        if ref_key in skill_lookup:
            cat, name = skill_lookup[ref_key]
            if cat == "soft_skill":
                if not omit_soft_skills and name not in soft:
                    soft.append(name)
            elif name not in hard:
                hard.append(name)
        elif isinstance(ref, str) and not _is_hex_object_id(ref) and ref not in hard:
            hard.append(ref)
    return hard + soft


def _resolve_tech_stack_refs(
    entries: Any,
    skill_lookup: dict[str, tuple[str, str]],
    *,
    omit_soft_skills: bool,
) -> list[Any] | Any:
    """Replace opaque MongoDB skill ObjectIds in `techStackRefs` with readable names."""
    if not isinstance(entries, list) or not skill_lookup:
        return entries
    resolved_entries: list[Any] = []
    for item in entries:
        if not isinstance(item, dict):
            resolved_entries.append(item)
            continue
        entry = dict(item)
        refs = entry.get("techStackRefs")
        if isinstance(refs, list):
            entry["techStackRefs"] = _resolve_single_ref_list(
                refs, skill_lookup, omit_soft_skills=omit_soft_skills
            )
        resolved_entries.append(entry)
    return resolved_entries


def _unwrap_single_locale_dicts(node: Any) -> Any:
    """Unwrap single-key `LocalizedString`/`LocalizedArray` dicts (`{'en': v}` -> `v`)."""
    if _is_localized_mapping(node) and len(node) == 1:
        return next(iter(node.values()))
    if isinstance(node, dict):
        return {k: _unwrap_single_locale_dicts(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_unwrap_single_locale_dicts(item) for item in node]
    return node


def compact_professional_data_for_llm(
    sanitized_data: dict[str, Any],
    strategy: str,
    document_type: str = "resume",
) -> dict[str, Any]:
    """
    Build a lossless, strategy-scoped LLM payload from `sanitized_data`.

    Resolves opaque MongoDB skill ObjectIds in `techStackRefs` to readable names,
    strips internal DB plumbing (`_id`, `displayOrder`, `showOnWebsite`), groups
    verbose skill entries into `{subCategory: [names]}`, unwraps single-locale
    dicts, and omits fields unused by 1-page strategies so neither local Ollama
    context windows nor Reasoner summaries truncate real candidate bullet points.
    """
    working: dict[str, Any] = copy.deepcopy(sanitized_data)
    is_cover_letter = document_type == "cover_letter"
    is_master = not is_cover_letter and strategy == "master_cv"
    is_one_page_resume = not is_cover_letter and not is_master
    omit_soft = (
        strategy in {"targeted_resume", "generalist_online_resume"} or is_cover_letter
    )

    skill_lookup = _build_skill_id_lookup(working.get("skills"))
    for section in ("projects", "experiences", "volunteering"):
        if section in working:
            working[section] = _resolve_tech_stack_refs(
                working[section], skill_lookup, omit_soft_skills=omit_soft
            )

    compacted: dict[str, Any] = _strip_internal_keys(working)
    compacted.pop("focusAreas", None)

    if isinstance(compacted.get("i18n_strings"), dict):
        i18n_copy = dict(compacted["i18n_strings"])
        i18n_copy.pop("tagline", None)
        if i18n_copy:
            compacted["i18n_strings"] = i18n_copy
        else:
            compacted.pop("i18n_strings", None)

    if "skills" in compacted:
        compacted["skills"] = _compact_skills(
            compacted["skills"], omit_soft_skills=omit_soft
        )

    if "education" in compacted:
        compacted["education"] = _compact_education(
            compacted["education"],
            one_page_scope=is_one_page_resume or is_cover_letter,
            drop_resume_summary=is_master,
        )

    if is_master:
        for section in ("projects", "experiences", "volunteering"):
            if section in compacted:
                compacted[section] = _compact_entries(
                    compacted[section], drop_brief_when_detailed=True
                )

    drop_detailed = not is_cover_letter and strategy in {
        "generalist_online_resume",
        "networking_resume",
    }
    if drop_detailed:
        if "projects" in compacted:
            compacted["projects"] = _compact_entries(
                compacted["projects"], drop_detailed=True
            )
        if "experiences" in compacted:
            compacted["experiences"] = _compact_entries(
                compacted["experiences"], drop_detailed=True
            )
        compacted.pop("volunteering", None)
        if strategy == "networking_resume":
            compacted.pop("achievements", None)

    if "achievements" in compacted:
        compacted["achievements"] = _compact_achievements(compacted["achievements"])

    if is_cover_letter:
        compacted.pop("volunteering", None)
        compacted.pop("interests", None)
        compacted.pop("i18n_strings", None)

    return _unwrap_single_locale_dicts(compacted)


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

    return normalize_emphasis_markers(sanitized)
