"""
Gemini Google Search-grounded company research with automatic fallback to
`CompanyResearchClient` (Wikipedia / DuckDuckGo).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any

from src.agents.base import GeminiAgent
from src.config import Config
from src.utils.company_research import (
    CompanyProfile,
    CompanyResearchClient,
    CompanyType,
    CulturalStandard,
    ResolvedLanguage,
    ResolvedStrategy,
    StrategyResolution,
    detect_text_language,
    normalize_explicit_language,
)

logger = logging.getLogger(__name__)

_PLACEHOLDER_COMPANIES: frozenset[str] = frozenset(
    {"", "unknown", "unknown-company", "none", "n/a", "na"}
)

_VALID_COMPANY_TYPES: dict[str, CompanyType] = {
    "startup": "startup",
    "scaleup": "scaleup",
    "midsize": "midsize",
    "multinational": "multinational",
    "quant_ib": "quant_ib",
    "consulting": "consulting",
    "research_lab": "research_lab",
    "public_institution": "public_institution",
    "local_corporate": "local_corporate",
    "unknown": "unknown",
}

_VALID_STANDARDS: dict[str, CulturalStandard] = {
    "anglo_saxon": "anglo_saxon",
    "continental": "continental",
}

_VALID_LANGUAGES: dict[str, ResolvedLanguage] = {
    "en": "en",
    "fr": "fr",
    "pt-br": "pt-br",
    "pt": "pt-br",
}

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)


def _resolve_application_tier(
    requested_strategy: str, role: str, job_description: str
) -> ResolvedStrategy:
    valid_tiers: dict[str, ResolvedStrategy] = {
        "targeted_resume": "targeted_resume",
        "networking_resume": "networking_resume",
        "master_cv": "master_cv",
        "generalist_online_resume": "generalist_online_resume",
    }
    if requested_strategy in valid_tiers:
        return valid_tiers[requested_strategy]

    combined_hint = f"{role} {job_description}".lower()
    if "career fair" in combined_hint or "forum entreprises" in combined_hint:
        return "networking_resume"
    return "targeted_resume"


def _build_research_prompt(
    *,
    company: str,
    role: str,
    country: str,
    job_description: str,
    explicit_language: ResolvedLanguage | None,
) -> str:
    jd_excerpt = job_description.strip()[:800]
    language_clause = (
        f"The target language is fixed to '{explicit_language}'."
        if explicit_language is not None
        else (
            "Infer the best application language ('en', 'fr', or 'pt-br') based on "
            "the job posting language, employer working language, and country."
        )
    )
    return (
        "Use Google Search to research this employer for a technical job application "
        "and return ONLY a valid JSON object (no markdown commentary outside JSON).\n\n"
        f"Company: {company.strip()}\n"
        f"Role: {role.strip() or 'Software Engineer'}\n"
        f"Target Country: {country.strip() or 'Unspecified'}\n"
        f"Language Constraint: {language_clause}\n"
        f"Job Description Excerpt:\n{jd_excerpt or '(none provided)'}\n\n"
        "JSON schema (all keys required):\n"
        "{\n"
        '  "company_type": "startup" | "scaleup" | "midsize" | "multinational" | '
        '"quant_ib" | "consulting" | "research_lab" | "public_institution" | '
        '"local_corporate" | "unknown",\n'
        '  "origin_country": "2-letter ISO code or country name of headquarters",\n'
        '  "resolved_language": "en" | "fr" | "pt-br",\n'
        '  "cultural_standard": "anglo_saxon" | "continental",\n'
        '  "rationale": "1-2 concise sentences justifying cultural_standard and language",\n'
        '  "company_summary": "2-3 factual sentences about company business, scale, and market",\n'
        '  "engineering_focus": "2-3 factual sentences about core products, tech stack, '
        'and recent engineering/R&D themes relevant to the role",\n'
        '  "sources": ["https://..."]\n'
        "}\n\n"
        "Cultural standard policy:\n"
        "- Use 'anglo_saxon' (no photo, no Interests, metric-dense) for US/UK/Ireland/Canada/"
        "Australia/Singapore markets, quant funds/Tier-1 investment banks, MBB consulting, "
        "US/UK-origin multinationals, and English-working tech startups/scaleups.\n"
        "- Use 'continental' (circular photo, Interests, 1-flagship budget) for French/German/"
        "Brazilian/European local corporates, public institutions, research labs, and "
        "French/Portuguese-working employers."
    )


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    fence_match = _JSON_FENCE_RE.search(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        raise ValueError("Gemini research response did not contain a JSON object.")

    end_slice = end_idx + 1
    parsed = json.loads(cleaned[start_idx:end_slice])
    if not isinstance(parsed, dict):
        raise TypeError("Gemini research response JSON root was not an object.")
    return parsed


def _merge_sources(
    grounding_urls: tuple[str, ...],
    json_sources: Any,
    limit: int = 4,
) -> tuple[str, ...]:
    merged: list[str] = []
    seen: set[str] = set()
    candidates: list[str] = list(grounding_urls)
    if isinstance(json_sources, list):
        candidates.extend(str(item).strip() for item in json_sources if item)

    for url in candidates:
        if url.startswith(("https://", "http://")) and url not in seen:
            seen.add(url)
            merged.append(url)
            if len(merged) >= limit:
                break
    return tuple(merged)


class GeminiCompanyResearcher:
    """
    Provider-aware employer researcher powered by Gemini Google Search grounding.

    Delegates baseline tiers (`master_cv`, `generalist_online_resume`), blank
    companies, disabled search configs, and transient API errors transparently to
    `CompanyResearchClient`.
    """

    def __init__(
        self,
        *,
        fallback_client: CompanyResearchClient | None = None,
        agent_factory: Callable[[], GeminiAgent] | None = None,
        model_name: str | None = None,
    ) -> None:
        self._fallback = fallback_client or CompanyResearchClient()
        self._agent_factory = agent_factory or GeminiAgent
        self._model_name = model_name

    def resolve_strategy(
        self,
        *,
        company: str,
        role: str,
        country: str,
        job_description: str = "",
        requested_strategy: str = "auto",
        language: str = "auto",
    ) -> StrategyResolution:
        """
        Resolve employer profile, target language, and CV standard via Gemini
        Google Search grounding, falling back to `CompanyResearchClient` on any issue.
        """
        resolved_strategy = _resolve_application_tier(
            requested_strategy, role, job_description
        )
        cleaned_company = company.strip()

        if any(
            (
                resolved_strategy in {"master_cv", "generalist_online_resume"},
                cleaned_company.lower() in _PLACEHOLDER_COMPANIES,
                not Config.GEMINI_USE_GOOGLE_SEARCH,
            )
        ):
            return self._fallback.resolve_strategy(
                company=company,
                role=role,
                country=country,
                job_description=job_description,
                requested_strategy=requested_strategy,
                language=language,
            )

        explicit_lang = normalize_explicit_language(language)
        model_name = self._model_name or Config.GEMINI_RESEARCH_MODEL
        prompt = _build_research_prompt(
            company=cleaned_company,
            role=role,
            country=country,
            job_description=job_description,
            explicit_language=explicit_lang,
        )

        try:
            agent = self._agent_factory()
            raw_text, grounding_urls = agent.generate_with_search(
                prompt=prompt,
                model_name=model_name,
                think=False,
            )
            payload = _parse_json_object(raw_text)
            return self._build_resolution(
                payload=payload,
                grounding_urls=grounding_urls,
                resolved_strategy=resolved_strategy,
                explicit_lang=explicit_lang,
                job_description=job_description,
            )
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.warning(
                "Gemini Google Search company research failed for '%s'; "
                "falling back to Wikipedia/DDG client: %s",
                cleaned_company,
                exc,
            )
            return self._fallback.resolve_strategy(
                company=company,
                role=role,
                country=country,
                job_description=job_description,
                requested_strategy=requested_strategy,
                language=language,
            )

    @staticmethod
    def _build_resolution(
        *,
        payload: dict[str, Any],
        grounding_urls: tuple[str, ...],
        resolved_strategy: ResolvedStrategy,
        explicit_lang: ResolvedLanguage | None,
        job_description: str,
    ) -> StrategyResolution:
        raw_company_type = str(payload.get("company_type") or "unknown").strip().lower()
        company_type: CompanyType = _VALID_COMPANY_TYPES.get(
            raw_company_type, "unknown"
        )

        raw_standard = str(payload.get("cultural_standard") or "").strip().lower()
        if raw_standard not in _VALID_STANDARDS:
            raise ValueError(
                f"Missing or invalid cultural_standard in Gemini response: {raw_standard!r}"
            )
        cultural_standard: CulturalStandard = _VALID_STANDARDS[raw_standard]

        raw_lang = str(payload.get("resolved_language") or "en").strip().lower()
        model_lang: ResolvedLanguage = _VALID_LANGUAGES.get(raw_lang, "en")
        jd_lang = detect_text_language(job_description) if explicit_lang is None else None
        final_lang: ResolvedLanguage = (
            explicit_lang
            if explicit_lang is not None
            else (jd_lang if jd_lang is not None else model_lang)
        )

        rationale = str(payload.get("rationale") or "").strip()
        if not rationale:
            rationale = (
                f"Gemini Google Search classified employer as {company_type} "
                f"({cultural_standard}, {final_lang.upper()})."
            )

        profile = CompanyProfile(
            company_type=company_type,
            origin_country=str(payload.get("origin_country") or "").strip(),
            summary=str(payload.get("company_summary") or "").strip(),
            engineering_focus=str(payload.get("engineering_focus") or "").strip(),
            sources=_merge_sources(grounding_urls, payload.get("sources")),
        )

        return StrategyResolution(
            strategy=resolved_strategy,
            cultural_standard=cultural_standard,
            resolved_language=final_lang,
            rationale=rationale,
            company_profile=profile,
        )
