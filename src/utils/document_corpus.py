"""
Post-web historical document corpus advisor.

Runs strictly AFTER fresh web research to:
1. Calibrate uncertain cultural-standard / target-language decisions using
   previously approved resumes and cover letters in MongoDB.
2. Retrieve a single compact, token-budgeted style/structure exemplar in the
   target language (especially valuable for Cover Letters) without risking
   context overflow on local 8192-token models.
"""

import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Literal

from src.utils.company_research import (
    CulturalStandard,
    ResolvedLanguage,
    StrategyResolution,
    detect_text_language,
    normalize_explicit_language,
)

_ANGLO_MARKET_COUNTRIES: frozenset[str] = frozenset(
    {
        "us",
        "usa",
        "united states",
        "united states of america",
        "uk",
        "united kingdom",
        "england",
        "scotland",
        "london",
        "canada",
        "australia",
        "new zealand",
        "ireland",
        "singapore",
        "hong kong",
    }
)

_BASELINE_TEMPLATES: frozenset[str] = frozenset(
    {
        "master_cv",
        "generalist_online_resume",
        "generalist_online_resume_2026",
    }
)
_BASELINE_ROLES: frozenset[str] = frozenset(
    {"master cv", "generalist online resume", "master-curriculum-vitae"}
)
_PLACEHOLDER_VALUES: frozenset[str] = frozenset(
    {"", "none", "unknown", "unknown-company", "unknown-country", "portfolio"}
)

_PHOTO_RE = re.compile(
    r"ProfilePhoto(?:_light)?\.jpg|\\includegraphics[^\n]*ProfilePhoto",
    re.IGNORECASE,
)
_INTERESTS_RE = re.compile(
    r"\\section\*?\{[^}]*(?:interests|centres d['’]int[eé]r[eê]t|interesses)[^}]*\}",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-zA-ZÀ-ÿ0-9+#]{3,}")
_BEGIN_DOC_RE = re.compile(r"\\begin\{document\}", re.IGNORECASE)
_END_DOC_RE = re.compile(r"\\end\{document\}", re.IGNORECASE)
_LATEX_COMMENT_RE = re.compile(r"(?m)^\s*%.*$")


@dataclass(frozen=True)
class CorpusQuery:
    """Target application attributes used to match historical precedents."""

    company: str
    role: str
    country: str
    job_description: str = ""
    requested_language: str = "auto"


@dataclass(frozen=True)
class HistoricalCorpus:
    """Projected historical resumes and cover letters fetched from MongoDB."""

    resumes: tuple[dict[str, Any], ...] = ()
    cover_letters: tuple[dict[str, Any], ...] = ()


def _normalize_doc_language(raw_lang: Any) -> ResolvedLanguage | None:
    if not isinstance(raw_lang, str):
        return None
    return normalize_explicit_language(raw_lang)


def _is_baseline_doc(doc: dict[str, Any]) -> bool:
    meta = doc.get("metadata")
    if not isinstance(meta, dict):
        return False
    template = str(meta.get("templateUsed") or "").strip().lower()
    role = str(meta.get("targetRole") or "").strip().lower()
    return template in _BASELINE_TEMPLATES or role in _BASELINE_ROLES


def detect_latex_standard(raw_latex: str) -> CulturalStandard | None:
    """Infer Continental vs. Anglo-Saxon standard from stored LaTeX source."""
    if not raw_latex or "\\documentclass" not in raw_latex:
        return None
    if _PHOTO_RE.search(raw_latex) or _INTERESTS_RE.search(raw_latex):
        return "continental"
    if _BEGIN_DOC_RE.search(raw_latex):
        return "anglo_saxon"
    return None


def extract_latex_body_excerpt(raw_latex: str, *, max_chars: int = 1000) -> str:
    """
    Extract a compact, comment-stripped body excerpt from stored LaTeX so an
    exemplar fits comfortably inside local LLM token budgets.
    """
    if not raw_latex or not raw_latex.strip():
        return ""
    body = raw_latex
    begin_match = _BEGIN_DOC_RE.search(body)
    if begin_match:
        body = body[begin_match.end():]
    end_match = _END_DOC_RE.search(body)
    if end_match:
        body = body[:end_match.start()]
    body = _LATEX_COMMENT_RE.sub("", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if len(body) <= max_chars:
        return body
    return body[:max_chars].rsplit(" ", 1)[0] + "\n[...]"


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text)}


def _extract_raw_latex(doc: dict[str, Any]) -> str:
    final_output = doc.get("finalOutput")
    if not isinstance(final_output, dict):
        return ""
    raw = final_output.get("rawLatexCode")
    return raw if isinstance(raw, str) else ""


def _company_matches(target_company: str, doc_company: str) -> bool:
    t_norm = target_company.strip().lower()
    d_norm = doc_company.strip().lower()
    if t_norm in _PLACEHOLDER_VALUES or d_norm in _PLACEHOLDER_VALUES:
        return False
    return t_norm == d_norm or t_norm in d_norm or d_norm in t_norm


def _country_matches(target_country: str, doc_country: str) -> bool:
    t_norm = target_country.strip().lower()
    d_norm = doc_country.strip().lower()
    if t_norm in _PLACEHOLDER_VALUES or d_norm in _PLACEHOLDER_VALUES:
        return False
    return t_norm == d_norm


@dataclass(frozen=True)
class _TaggedDoc:
    """Historical corpus record paired with its collection kind."""

    doc: dict[str, Any]
    is_resume: bool


@dataclass(frozen=True)
class _PrecedentTally:
    """Aggregated language and resume-only cultural-standard votes."""

    top_lang: ResolvedLanguage | None
    top_std: CulturalStandard | None
    top_std_count: int
    total_std_votes: int


def _collect_precedent_votes(
    docs: list[_TaggedDoc],
    query: CorpusQuery,
) -> tuple[list[_TaggedDoc], str]:
    company_hits: list[_TaggedDoc] = []
    region_hits: list[_TaggedDoc] = []
    role_tokens = _tokenize(query.role)

    for item in docs:
        doc = item.doc
        if _is_baseline_doc(doc):
            continue
        meta = doc.get("metadata")
        if not isinstance(meta, dict):
            continue
        doc_company = str(meta.get("targetCompany") or "")
        doc_country = str(meta.get("targetCountry") or "")
        doc_role = str(meta.get("targetRole") or "")

        if _company_matches(query.company, doc_company):
            company_hits.append(item)
        elif _country_matches(query.country, doc_country):
            overlap = role_tokens & _tokenize(doc_role)
            if overlap or not role_tokens:
                region_hits.append(item)

    if company_hits:
        return (company_hits, "company")
    if region_hits:
        return (region_hits, "country")
    return ([], "")


def _tally_precedents(matched_docs: list[_TaggedDoc]) -> _PrecedentTally:
    lang_votes: Counter[ResolvedLanguage] = Counter()
    std_votes: Counter[CulturalStandard] = Counter()
    for item in matched_docs:
        meta = item.doc.get("metadata") or {}
        doc_lang = _normalize_doc_language(meta.get("targetLanguage"))
        if doc_lang is not None:
            lang_votes[doc_lang] += 1
        # Only resumes define Continental (photo + Interests) vs. Anglo-Saxon layout;
        # cover letters omit photos/Interests by rule and must never skew CV standard votes.
        if item.is_resume:
            doc_std = detect_latex_standard(_extract_raw_latex(item.doc))
            if doc_std is not None:
                std_votes[doc_std] += 1
    top_lang = lang_votes.most_common(1)[0][0] if lang_votes else None
    if std_votes:
        top_std, top_std_count = std_votes.most_common(1)[0]
        total_std_votes = sum(std_votes.values())
    else:
        top_std, top_std_count, total_std_votes = None, 0, 0
    return _PrecedentTally(
        top_lang=top_lang,
        top_std=top_std,
        top_std_count=top_std_count,
        total_std_votes=total_std_votes,
    )


def calibrate_resolution_with_corpus(
    resolution: StrategyResolution,
    query: CorpusQuery,
    corpus: HistoricalCorpus,
) -> StrategyResolution:
    """
    Calibrate a fresh web-researched StrategyResolution using historical MongoDB
    application documents. Fresh web + JD signals retain priority when strong,
    while weak web signals OR strong same-company resume consensus (>= 2 docs,
    >= 75% agreement outside strict Anglo-Saxon markets) calibrate CV standard.
    """
    if resolution.strategy in {"master_cv", "generalist_online_resume"}:
        return resolution

    all_docs: list[_TaggedDoc] = [
        *(_TaggedDoc(doc=doc, is_resume=True) for doc in corpus.resumes),
        *(_TaggedDoc(doc=doc, is_resume=False) for doc in corpus.cover_letters),
    ]
    if not all_docs:
        return resolution

    matched_docs, match_scope = _collect_precedent_votes(all_docs, query)
    if not matched_docs:
        return resolution

    tally = _tally_precedents(matched_docs)
    weak_web = all(
        (
            resolution.company_type == "unknown",
            not resolution.origin_country,
            not resolution.company_summary,
        )
    )
    strong_company_std_consensus = all(
        (
            tally.top_std_count >= 2,
            tally.total_std_votes > 0,
            (tally.top_std_count / max(tally.total_std_votes, 1)) >= 0.75,
            query.country.strip().lower() not in _ANGLO_MARKET_COUNTRIES,
        )
    )

    calibrated_lang = resolution.resolved_language
    calibrated_std = resolution.cultural_standard
    calibrated_rationale = resolution.rationale
    actions: list[str] = []

    should_calibrate_lang = all(
        (
            normalize_explicit_language(query.requested_language) is None,
            detect_text_language(query.job_description) is None,
            tally.top_lang is not None,
            match_scope == "company",
            tally.top_lang != calibrated_lang,
        )
    )
    if should_calibrate_lang and tally.top_lang is not None:
        calibrated_lang = tally.top_lang
        actions.append(f"language->{tally.top_lang.upper()}")

    should_calibrate_std = all(
        (
            tally.top_std is not None,
            match_scope == "company",
            weak_web or strong_company_std_consensus,
            tally.top_std != calibrated_std,
        )
    )
    if should_calibrate_std and tally.top_std is not None:
        calibrated_std = tally.top_std
        actions.append(f"standard->{tally.top_std}")
        std_label = (
            "Continental (photo + Interests)"
            if tally.top_std == "continental"
            else "Anglo-Saxon (no photo)"
        )
        calibrated_rationale = (
            f"Calibrated to {std_label} from {tally.top_std_count}/"
            f"{tally.total_std_votes} past approved resume(s) for "
            f"'{query.company.strip()}'. {resolution.rationale}"
        ).strip()

    scope_label = (
        f"'{query.company.strip()}'"
        if match_scope == "company"
        else f"similar {query.country.strip()} roles"
    )
    parts = [f"{len(matched_docs)} past doc(s) for {scope_label}"]
    if tally.top_lang is not None:
        parts.append(f"lang={tally.top_lang.upper()}")
    if tally.top_std is not None:
        parts.append(f"std={tally.top_std}")
    prefix = f"Calibrated ({', '.join(actions)}) from " if actions else "Cross-checked with "
    precedent_note = f"{prefix}{' | '.join(parts)}."

    return replace(
        resolution,
        resolved_language=calibrated_lang,
        cultural_standard=calibrated_std,
        rationale=calibrated_rationale,
        corpus_precedent=precedent_note,
    )


def build_exemplar_block(
    document_type: Literal["resume", "cover_letter"],
    target_language: ResolvedLanguage,
    query: CorpusQuery,
    corpus: HistoricalCorpus,
    *,
    max_chars: int = 1000,
) -> str:
    """
    Select the single highest-scoring historical document in `target_language`
    and format a compact, token-budgeted style & phrasing reference block.
    """
    pool = corpus.cover_letters if document_type == "cover_letter" else corpus.resumes
    role_tokens = _tokenize(query.role)

    best_score = -1
    best_meta: dict[str, Any] = {}
    best_excerpt = ""

    for idx, doc in enumerate(pool):
        if document_type == "resume" and _is_baseline_doc(doc):
            continue
        meta = doc.get("metadata")
        if not isinstance(meta, dict):
            continue
        if _normalize_doc_language(meta.get("targetLanguage")) != target_language:
            continue
        excerpt = extract_latex_body_excerpt(
            _extract_raw_latex(doc), max_chars=max_chars
        )
        if len(excerpt) < 80:
            continue

        score = 1
        if _company_matches(query.company, str(meta.get("targetCompany") or "")):
            score += 10
        score += 3 * len(role_tokens & _tokenize(str(meta.get("targetRole") or "")))
        total = score * 10 + max(0, 5 - idx)

        if total > best_score:
            best_score = total
            best_meta = meta
            best_excerpt = excerpt

    if not best_excerpt:
        return ""

    past_role = str(best_meta.get("targetRole") or "previous application")
    past_company = str(best_meta.get("targetCompany") or "previous employer")
    label = "Cover Letter" if document_type == "cover_letter" else "Resume"

    return (
        f"Historical Approved {label} Exemplar "
        f"(Language: {target_language.upper()} | Past Role: {past_role} | "
        f"Past Company: {past_company}):\n"
        "Use this exemplar strictly for tone, native phrasing, cultural formatting, "
        "and structural cadence. NEVER copy facts or claims that do not match the "
        "new employer.\n"
        f"{best_excerpt}"
    )
