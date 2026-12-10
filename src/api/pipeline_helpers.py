"""
Pure pipeline context helpers and SSE serialization utilities for DocumentStudioService.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.api.schemas import (
    CulturalStandardType,
    DocumentType,
    GenerateRequest,
    StrategyResolutionSchema,
)
from src.config import LLMProviderName
from src.db.client import DatabaseClient
from src.utils.company_research import (
    ResolvedLanguage,
    StrategyResolution,
    format_strategy_context_block,
    normalize_explicit_language,
)
from src.utils.data_sanitizer import (
    compact_professional_data_for_llm,
    sanitize_professional_data,
)
from src.utils.document_corpus import HistoricalCorpus
from src.utils.pii_shield import PIIShield
from src.utils.skill_sorter import normalize_language_code

logger = logging.getLogger(__name__)

_DEFAULT_ROLE_BY_STRATEGY: dict[str, str] = {
    "networking_resume": "general-tech-in-person-networking",
    "master_cv": "master-curriculum-vitae",
    "generalist_online_resume": "generalist-software-engineer",
}

_EN_MONTHS: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_FR_MONTHS: tuple[str, ...] = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
_PT_MONTHS: tuple[str, ...] = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)


def format_localized_full_date(language: str, target_date: date | None = None) -> str:
    """Format a full localized letter date (e.g. `December 10, 2026`)."""
    today = (
        target_date
        if target_date is not None
        else datetime.now().astimezone().date()
    )
    norm = normalize_language_code(language)
    if norm == "fr":
        day_str = "1er" if today.day == 1 else str(today.day)
        return f"{day_str} {_FR_MONTHS[today.month - 1]} {today.year}"
    if norm == "pt-br":
        return f"{today.day} de {_PT_MONTHS[today.month - 1]} de {today.year}"
    return f"{_EN_MONTHS[today.month - 1]} {today.day}, {today.year}"


def _normalize_https_url(raw: str) -> tuple[str, str]:
    """Return `(full_https_url, clean_display_label)` for header hyperlinks."""
    cleaned = raw.strip()
    if not cleaned:
        return ("", "")
    full_url = (
        cleaned
        if cleaned.startswith(("https://", "http://"))
        else f"https://{cleaned.lstrip('/')}"
    )
    display = full_url
    for prefix in ("https://www.", "http://www.", "https://", "http://"):
        if display.lower().startswith(prefix):
            prefix_len = len(prefix)
            display = display[prefix_len:]
            break
    display = display.rstrip("/")
    return (full_url, display)


def _extract_localized_str(value: Any, language: str) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        norm = normalize_language_code(language)
        for key in (norm, norm.split("-", 1)[0], "en"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        for candidate in value.values():
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return ""


def format_verified_header_block(
    sanitized_data: dict[str, Any] | None,
    strategy: str,
    language: str,
    document_type: DocumentType = "resume",
    current_date: date | None = None,
) -> str:
    """
    Build a canonical verified candidate contact/header block for Stage 2 (Coder)
    so the LaTeX generator never hallucinates emails, phone numbers, or URLs.
    """
    if not isinstance(sanitized_data, dict):
        return ""
    name = str(sanitized_data.get("name") or "").strip()
    location = _extract_localized_str(sanitized_data.get("location"), language)
    contact = sanitized_data.get("contact")
    contact_map = contact if isinstance(contact, dict) else {}

    lines = [
        "Verified Candidate Header Metadata (copy verbatim; NEVER invent or alter contact values):"
    ]
    if name:
        lines.append(f"- Full Name (standard black \\textbf{{...}}): {name}")
    if location:
        lines.append(f"- Location: {location}")

    raw_phone = str(contact_map.get("phone") or "").strip()
    if strategy == "generalist_online_resume":
        lines.append("- Phone: OMITTED (public online resume — NEVER print any phone number)")
    elif raw_phone:
        lines.append(f"- Phone: {raw_phone}")

    raw_email = str(contact_map.get("email") or "").strip()
    if raw_email:
        lines.append(
            f"- Email (MUST wrap as \\href{{mailto:{raw_email}}}{{{raw_email}}}): {raw_email}"
        )

    for field_key, label in (
        ("linkedin", "LinkedIn"),
        ("github", "GitHub"),
        ("website", "Website"),
    ):
        raw_url = str(contact_map.get(field_key) or "").strip()
        if raw_url:
            full_url, display = _normalize_https_url(raw_url)
            lines.append(
                f"- {label} (MUST wrap as \\href{{{full_url}}}{{{display}}}): {display}"
            )

    if document_type == "cover_letter":
        lines.append(
            f"- Letter Date (use verbatim instead of \\today): "
            f"{format_localized_full_date(language, current_date)}"
        )

    return "\n".join(lines) if len(lines) > 1 else ""


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Serialize a named Server-Sent Event frame with JSON payload."""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


def stream_with_keepalive(
    source: Iterator[str],
    *,
    heartbeat_seconds: float = 12.0,
) -> Iterator[str]:
    """
    Pump an SSE string iterator in a background thread and emit standard SSE
    comment heartbeats (`: keepalive\\n\\n`) whenever generation stays silent
    longer than `heartbeat_seconds`, preventing WebKitGTK/libsoup idle timeouts.
    """
    sentinel = object()
    event_queue: queue.Queue[object] = queue.Queue()

    def _producer() -> None:
        try:
            for chunk in source:
                event_queue.put(chunk)
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            event_queue.put(
                format_sse_event(
                    "error", {"message": f"{type(exc).__name__}: {exc}"}
                )
            )
        finally:
            event_queue.put(sentinel)

    worker = threading.Thread(target=_producer, daemon=True)
    worker.start()

    while True:
        try:
            item = event_queue.get(timeout=heartbeat_seconds)
        except queue.Empty:
            yield ": keepalive\n\n"
            continue
        if item is sentinel:
            break
        yield str(item)


def resolve_photo_for_standard(
    doc_type: DocumentType,
    cultural_standard: CulturalStandardType | None,
    requested_photo: str | None,
) -> str | None:
    """Resolve profile photo filename from explicit cultural standard (None for cover letters)."""
    if doc_type == "cover_letter":
        return None
    if requested_photo is not None:
        return requested_photo
    if cultural_standard == "anglo_saxon":
        return "NONE (Anglo-Saxon standard excludes profile photo)"
    return None


def resolve_role(role: str | None, strategy: str) -> str:
    """Resolve explicit role slug or strategy-specific default role."""
    if role and role.strip():
        return role.strip()
    return _DEFAULT_ROLE_BY_STRATEGY.get(strategy, "software-engineer-embedded-linux")


def build_job_description(
    role: str,
    company: str,
    country: str,
    raw_jd: str,
    strategy_context: str = "",
) -> str:
    """Assemble contextualized job description sections for Reasoner consumption."""
    target_role = (
        f"{role.replace('-', ' ').title()} at {company.title()} in {country.title()}"
    )
    sections = [f"Target Context: {target_role}"]
    if strategy_context.strip():
        sections.append(strategy_context.strip())
    cleaned_jd = raw_jd.strip()
    if cleaned_jd:
        sections.append(cleaned_jd)
    return "\n\n".join(sections)


def to_strategy_schema(resolution: StrategyResolution) -> StrategyResolutionSchema:
    """Convert internal StrategyResolution dataclass into Pydantic API response schema."""
    return StrategyResolutionSchema(
        strategy=resolution.strategy,
        cultural_standard=resolution.cultural_standard,
        resolved_language=resolution.resolved_language,
        company_type=resolution.company_type,
        origin_country=resolution.origin_country,
        rationale=resolution.rationale,
        company_summary=resolution.company_summary,
        engineering_focus=resolution.engineering_focus,
        sources=list(resolution.sources),
        corpus_precedent=resolution.corpus_precedent,
    )


def resolve_target_documents(req: GenerateRequest) -> list[DocumentType]:
    """Expand document_mode/document_type into an ordered list of target document types."""
    mode = req.document_mode or req.document_type
    if mode == "both":
        return ["resume", "cover_letter"]
    return [mode]


def resolve_target_languages(
    req: GenerateRequest, fallback_language: ResolvedLanguage
) -> list[ResolvedLanguage]:
    """Deduplicate and normalize requested target languages for multi-language runs."""
    if not req.languages:
        return [fallback_language]
    resolved: list[ResolvedLanguage] = []
    for raw in req.languages:
        norm = normalize_explicit_language(raw)
        if norm is not None and norm not in resolved:
            resolved.append(norm)
    return resolved or [fallback_language]


def resolve_photo_for_document(
    doc_type: DocumentType,
    resolution: StrategyResolution,
    requested_photo: str | None,
) -> str | None:
    """Resolve strategy-appropriate profile photo filename (always None for cover letters)."""
    if doc_type == "cover_letter":
        return None
    if requested_photo is not None:
        return requested_photo
    if resolution.cultural_standard == "anglo_saxon":
        return "NONE (Anglo-Saxon standard excludes profile photo)"
    return None


@dataclass(frozen=True)
class CandidatePayload:
    """Sanitized MongoDB professional payload paired with its reversible PII shield."""

    sanitized: dict[str, Any]
    pii_shield: PIIShield = field(default_factory=PIIShield)
    prof_id: str | None = None
    header_block: str = ""


@dataclass(frozen=True)
class StreamContext:
    """Immutable shared context across all documents in a single SSE pipeline run."""

    req: GenerateRequest
    resolution: StrategyResolution
    resolved_role: str
    base_job_description: str
    candidate: CandidatePayload
    corpus: HistoricalCorpus = field(default_factory=HistoricalCorpus)


def build_stream_context(
    req: GenerateRequest,
    resolution: StrategyResolution,
    professional_data: dict[str, Any],
    corpus: HistoricalCorpus,
    provider: LLMProviderName,
) -> StreamContext:
    """Build immutable per-run context with language-sanitized data and PII shield."""
    resolved_role = resolve_role(req.role, resolution.strategy)
    raw_prof_id = professional_data.get("_id")
    sanitized = sanitize_professional_data(
        professional_data,
        resolution.strategy,
        target_language=resolution.resolved_language,
    )
    pii_shield = (
        PIIShield.from_professional_data(sanitized)
        if provider == "gemini"
        else PIIShield()
    )
    header_block = format_verified_header_block(
        sanitized,
        resolution.strategy,
        resolution.resolved_language,
        document_type="resume",
    )
    return StreamContext(
        req=req,
        resolution=resolution,
        resolved_role=resolved_role,
        base_job_description=build_job_description(
            resolved_role,
            req.company,
            req.country,
            req.job_description,
            strategy_context=format_strategy_context_block(resolution),
        ),
        candidate=CandidatePayload(
            sanitized=sanitized,
            pii_shield=pii_shield,
            prof_id=str(raw_prof_id) if raw_prof_id is not None else None,
            header_block=header_block,
        ),
        corpus=corpus,
    )


def prepare_llm_candidate_data(
    sanitized: dict[str, Any],
    strategy: str,
    document_type: DocumentType,
) -> dict[str, Any]:
    """Return a strategy- and document-type-compacted candidate dict for LLM input."""
    return compact_professional_data_for_llm(
        sanitized, strategy, document_type=document_type
    )


def load_historical_corpus(
    db_client: DatabaseClient, professional_id: Any | None = None
) -> HistoricalCorpus:
    """Safely fetch historical resumes and cover letters without failing on empty DB."""
    try:
        resumes = db_client.get_historical_documents(
            "resumes", professional_id=professional_id
        )
        cover_letters = db_client.get_historical_documents(
            "coverLetters", professional_id=professional_id
        )
        return HistoricalCorpus(
            resumes=tuple(resumes) if isinstance(resumes, list) else (),
            cover_letters=(
                tuple(cover_letters) if isinstance(cover_letters, list) else ()
            ),
        )
    except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
        logger.debug("Skipping historical corpus calibration: %s", exc)
        return HistoricalCorpus()


@dataclass(frozen=True)
class StageModels:
    """Instantiated Reasoner and Coder agents plus warm keep_alive policy."""

    reasoner: ReasonerAgent
    coder: CoderAgent
    warm_keep_alive: float | str


@dataclass
class StreamProgress:
    """Mutable cross-document progress tracked during a single SSE stream run."""

    resume_blueprint: str = ""
    all_succeeded: bool = True
