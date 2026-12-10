"""
Web-grounded company research, company-type/origin classification,
automatic target language inference, and CV cultural-standard resolution.
"""

import html
import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

CulturalStandard = Literal["anglo_saxon", "continental"]
ResolvedLanguage = Literal["en", "fr", "pt-br"]
CompanyType = Literal[
    "startup",
    "midsize",
    "multinational",
    "quant_ib",
    "local_corporate",
    "unknown",
]
ResolvedStrategy = Literal[
    "targeted_resume",
    "networking_resume",
    "master_cv",
    "generalist_online_resume",
]

_USER_AGENT = "AI-Resume-Architect/0.1 (local desktop studio)"

_ANGLO_SAXON_COUNTRIES: frozenset[str] = frozenset(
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

_FRANCOPHONE_COUNTRIES: frozenset[str] = frozenset(
    {
        "france",
        "belgium",
        "belgique",
        "luxembourg",
        "monaco",
        "paris",
        "lyon",
        "toulouse",
    }
)

_LUSOPHONE_COUNTRIES: frozenset[str] = frozenset(
    {
        "brazil",
        "brasil",
        "portugal",
        "são paulo",
        "sao paulo",
        "porto alegre",
        "rio de janeiro",
        "lisbon",
        "lisboa",
    }
)

_QUANT_IB_COMPANIES: tuple[str, ...] = (
    "jane street",
    "citadel",
    "qube research",
    "squarepoint",
    "millennium",
    "two sigma",
    "hudson river trading",
    "optiver",
    "imc trading",
    "jump trading",
    "d. e. shaw",
    "de shaw",
    "point72",
    "balyasny",
    "renaissance technologies",
    "virtu",
    "drw",
    "goldman sachs",
    "morgan stanley",
    "jp morgan",
    "j.p. morgan",
    "jpmorgan",
    "bank of america",
    "citigroup",
    "citi",
    "barclays",
    "blackrock",
    "bloomberg",
    "mckinsey",
    "bain",
    "bcg",
)

_US_UK_MULTINATIONALS: tuple[str, ...] = (
    "google",
    "alphabet",
    "amazon",
    "aws",
    "apple",
    "meta",
    "facebook",
    "microsoft",
    "netflix",
    "stripe",
    "nvidia",
    "openai",
    "anthropic",
    "deepmind",
    "palantir",
    "databricks",
    "snowflake",
    "airbnb",
    "uber",
    "datadog",
    "cloudflare",
)

_QUANT_IB_RE = re.compile(
    r"\b(quantitative (?:hedge fund|trading|investment|research)|"
    r"proprietary trading|market maker|hedge fund|investment bank|wall street)\b",
    re.IGNORECASE,
)

_STARTUP_RE = re.compile(
    r"\b(startup|start-up|scale-up|scaleup|series [a-e]\b|seed[- ]stage|"
    r"venture[- ]backed|y combinator|station f|french tech|saas startup|early-stage)\b",
    re.IGNORECASE,
)

_MULTINATIONAL_RE = re.compile(
    r"\b(multinational|fortune 500|cac 40|dax|ftse 100|s&p 500|"
    r"global (?:leader|technology|software|bank|enterprise)|worldwide)\b",
    re.IGNORECASE,
)

_MIDSIZE_RE = re.compile(
    r"\b(mid-sized|midsized|medium-sized|sme|pme|eti|"
    r"boutique (?:consultancy|firm)|independent (?:engineering|software|consulting))\b",
    re.IGNORECASE,
)

_ORIGIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "US",
        re.compile(
            r"\b(american|u\.s\.|united states|new york|california|san francisco|"
            r"seattle|mountain view|cupertino|menlo park|redmond|chicago|boston)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "UK",
        re.compile(
            r"\b(british|united kingdom|headquartered in london|uk-based)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "France",
        re.compile(
            r"\b(french|france|paris|la défense|véli[zs]y|toulouse|lyon|grenoble)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Germany",
        re.compile(
            r"\b(german|germany|munich|berlin|frankfurt|stuttgart|hamburg)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Switzerland",
        re.compile(r"\b(swiss|switzerland|zurich|geneva|basel)\b", re.IGNORECASE),
    ),
    (
        "Brazil",
        re.compile(
            r"\b(brazilian|brazil|brasil|são paulo|porto alegre|rio de janeiro)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Netherlands",
        re.compile(r"\b(dutch|netherlands|amsterdam|rotterdam)\b", re.IGNORECASE),
    ),
    (
        "Ireland",
        re.compile(r"\b(irish|ireland|dublin)\b", re.IGNORECASE),
    ),
)

_ANGLO_ORIGINS: frozenset[str] = frozenset({"US", "UK", "Ireland", "Canada", "Australia"})
_CONTINENTAL_ORIGINS: frozenset[str] = frozenset(
    {"France", "Germany", "Switzerland", "Netherlands", "Belgium", "Luxembourg"}
)

_PLACEHOLDER_COMPANIES: frozenset[str] = frozenset(
    {"", "none", "unknown", "unknown-company", "default", "portfolio"}
)

_EN_MARKERS_RE = re.compile(
    r"\b(we are|you will|responsibilities|requirements|qualifications|"
    r"experience with|looking for|internship|engineering|skills|team|working|must have)\b",
    re.IGNORECASE,
)
_FR_MARKERS_RE = re.compile(
    r"\b(nous recherchons|vous aurez|missions|profil recherché|compétences|"
    r"stage|ingénieur|développement|équipe|expérience|maîtrise|au sein de|poste|"
    r"alternance|césure|connaissance|candidat)\b",
    re.IGNORECASE,
)
_PT_MARKERS_RE = re.compile(
    r"\b(estamos buscando|responsabilidades|requisitos|experiência|estágio|"
    r"engenheiro|desenvolvimento|equipe|conhecimento|habilidades|vaga|"
    r"diferenciais|atuar|formação|cursando)\b",
    re.IGNORECASE,
)

_DDG_SNIPPET_RE = re.compile(
    r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>",
    re.IGNORECASE | re.DOTALL,
)
_DDG_LINK_RE = re.compile(
    r"class=['\"]result-link['\"][^>]*href=['\"](https?://[^'\"]+)['\"][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class CompanyProfile:
    """Structured web-researched profile of the target employer."""

    company_type: CompanyType = "unknown"
    origin_country: str = ""
    summary: str = ""
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class StrategyResolution:
    """Resolved document tier, language, cultural standard, and web/corpus context."""

    strategy: ResolvedStrategy
    cultural_standard: CulturalStandard
    resolved_language: ResolvedLanguage
    rationale: str
    company_profile: CompanyProfile
    corpus_precedent: str = ""

    @property
    def company_summary(self) -> str:
        """Public web summary text for the target company."""
        return self.company_profile.summary

    @property
    def sources(self) -> tuple[str, ...]:
        """Reference URLs backing the company brief."""
        return self.company_profile.sources

    @property
    def company_type(self) -> CompanyType:
        """Classified company category (startup, midsize, multinational, quant_ib, etc.)."""
        return self.company_profile.company_type

    @property
    def origin_country(self) -> str:
        """Detected headquarters/origin country of the employer."""
        return self.company_profile.origin_country


def normalize_explicit_language(language: str) -> ResolvedLanguage | None:
    """Normalize an explicit user language code or return None for 'auto'."""
    cleaned = language.strip().lower().replace("_", "-")
    if not cleaned or cleaned == "auto":
        return None
    if cleaned.startswith("fr"):
        return "fr"
    if cleaned.startswith("pt"):
        return "pt-br"
    return "en"


def detect_text_language(text: str) -> ResolvedLanguage | None:
    """
    Detect whether a job description is predominantly written in EN, FR, or PT-BR.
    Returns None when the snippet is too short or ambiguous.
    """
    cleaned = text.strip()
    if len(cleaned) < 24:
        return None

    scores: dict[ResolvedLanguage, int] = {
        "en": len(_EN_MARKERS_RE.findall(cleaned)),
        "fr": len(_FR_MARKERS_RE.findall(cleaned)),
        "pt-br": len(_PT_MARKERS_RE.findall(cleaned)),
    }
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    top_lang, top_score = ranked[0]
    runner_up_score = ranked[1][1]

    if top_score < 2:
        return None
    if runner_up_score > 0 and top_score < runner_up_score * 1.5:
        return None
    return top_lang


def format_strategy_context_block(resolution: StrategyResolution) -> str:
    """Build an explicit instruction header injecting the resolved standard & company brief."""
    standard_label = (
        "ANGLO-SAXON STANDARD (strictly NO profile photo, NO Interests section, "
        "use \\small and metric density)"
        if resolution.cultural_standard == "anglo_saxon"
        else "CONTINENTAL STANDARD (include circular profile photo on resumes, "
        "mandatory Interests section, use \\footnotesize and 1-flagship budget)"
    )
    origin_suffix = (
        f" (Origin: {resolution.origin_country})" if resolution.origin_country else ""
    )
    lines = [
        f"Resolved Strategy Tier: {resolution.strategy}",
        f"Resolved Target Language: {resolution.resolved_language}",
        f"Resolved Geographical Standard: {standard_label}",
        f"Employer Profile: {resolution.company_type}{origin_suffix}",
        f"Strategy Rationale: {resolution.rationale}",
    ]
    if resolution.company_summary:
        lines.append(f"Company Web Brief: {resolution.company_summary}")
    if resolution.corpus_precedent:
        lines.append(f"Historical Corpus Precedent: {resolution.corpus_precedent}")
    return "\n".join(lines)


class CompanyResearchClient:
    """
    Fetches public company briefs (Wikipedia, DuckDuckGo Instant Answer, and
    DuckDuckGo Lite web search snippets) and resolves strategy tier, company
    type, target language, and Anglo-Saxon vs. Continental standard.
    """

    def __init__(
        self,
        *,
        timeout: float = 8.0,
        http_client: httpx.Client | None = None,
    ):
        self.timeout = timeout
        self._http_client = http_client

    def _get_response(self, url: str, accept: str) -> httpx.Response | None:
        headers = {"User-Agent": _USER_AGENT, "Accept": accept}
        try:
            if self._http_client is not None:
                response = self._http_client.get(url, headers=headers)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.get(url, headers=headers)
            if response.status_code != 200:
                return None
            return response
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.debug("Company web lookup failed for %s: %s", url, exc)
            return None

    def _get_json(self, url: str) -> object | None:
        response = self._get_response(url, "application/json")
        if response is None:
            return None
        try:
            return response.json()
        except Exception:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            return None

    def _query_wikipedia(self, company: str) -> tuple[str, list[str]]:
        search_url = (
            "https://en.wikipedia.org/w/api.php"
            f"?action=opensearch&search={quote(company)}&limit=3&namespace=0&format=json"
        )
        search_payload = self._get_json(search_url)
        titles = (
            search_payload[1]
            if isinstance(search_payload, list) and len(search_payload) >= 2
            else None
        )
        if not isinstance(titles, list) or not titles:
            return ("", [])

        title = str(titles[0])
        summary_url = (
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title, safe='')}"
        )
        summary_payload = self._get_json(summary_url)
        if not isinstance(summary_payload, dict):
            return ("", [])

        extract = str(summary_payload.get("extract") or "").strip()
        if not extract:
            return ("", [])

        trimmed = (
            extract[:600].rsplit(" ", 1)[0] + "..." if len(extract) > 600 else extract
        )
        content_urls = summary_payload.get("content_urls")
        page_url = ""
        if isinstance(content_urls, dict):
            desktop = content_urls.get("desktop")
            if isinstance(desktop, dict):
                page_url = str(desktop.get("page") or "")
        return (trimmed, [page_url] if page_url else [])

    def _query_duckduckgo_instant(self, company: str) -> tuple[str, list[str]]:
        ddg_url = (
            f"https://api.duckduckgo.com/?q={quote(company)}"
            "&format=json&no_html=1&skip_disambig=1"
        )
        payload = self._get_json(ddg_url)
        if not isinstance(payload, dict):
            return ("", [])

        abstract = str(payload.get("AbstractText") or "").strip()
        if not abstract:
            return ("", [])
        trimmed = (
            abstract[:600].rsplit(" ", 1)[0] + "..." if len(abstract) > 600 else abstract
        )
        abstract_url = str(payload.get("AbstractURL") or "").strip()
        return (trimmed, [abstract_url] if abstract_url else [])

    def _query_duckduckgo_web(
        self, company: str, country: str = ""
    ) -> tuple[str, list[str]]:
        query_parts = [company, "company", "headquarters"]
        if country.strip() and country.strip().lower() not in {"unknown-country", "none"}:
            query_parts.append(country.strip())
        query = quote(" ".join(query_parts))
        url = f"https://lite.duckduckgo.com/lite/?q={query}"
        response = self._get_response(url, "text/html")
        if response is None:
            return ("", [])

        raw_html = response.text
        snippets = [
            re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub(" ", match))).strip()
            for match in _DDG_SNIPPET_RE.findall(raw_html)
        ]
        snippets = [s for s in snippets if s][:3]
        if not snippets:
            return ("", [])

        links = [
            href
            for href, _ in _DDG_LINK_RE.findall(raw_html)
            if not href.startswith("https://duckduckgo.com")
        ][:2]
        combined = " ".join(snippets)
        trimmed = (
            combined[:600].rsplit(" ", 1)[0] + "..." if len(combined) > 600 else combined
        )
        return (trimmed, links)

    def fetch_company_context(
        self, company: str, country: str = ""
    ) -> tuple[str, list[str]]:
        """
        Query Wikipedia, DuckDuckGo Instant Answer, and DuckDuckGo Lite web search
        snippets (crucial for startups & mid-sized firms) for a concise company brief.
        """
        cleaned = company.strip()
        if cleaned.lower() in _PLACEHOLDER_COMPANIES:
            return ("", [])

        summary, sources = self._query_wikipedia(cleaned)
        if summary:
            return (summary, sources)

        summary, sources = self._query_duckduckgo_instant(cleaned)
        if summary:
            return (summary, sources)

        return self._query_duckduckgo_web(cleaned, country)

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
        Resolve the active resume strategy tier, company type/origin, target language,
        and Anglo-Saxon vs. Continental standard using fresh web research and JD signals.
        """
        resolved_strategy: ResolvedStrategy = self._resolve_tier(
            requested_strategy, role, job_description
        )
        explicit_lang = normalize_explicit_language(language)

        if resolved_strategy == "master_cv":
            final_lang: ResolvedLanguage = explicit_lang or "en"
            return StrategyResolution(
                strategy="master_cv",
                cultural_standard="continental",
                resolved_language=final_lang,
                rationale="Master CV always follows the comprehensive archival Continental format.",
                company_profile=CompanyProfile(),
            )

        if resolved_strategy == "generalist_online_resume":
            final_lang = explicit_lang or "en"
            standard: CulturalStandard = (
                "anglo_saxon" if final_lang == "en" else "continental"
            )
            rationale = (
                "Generalist Online Resume defaults to Anglo-Saxon Standard for English."
                if standard == "anglo_saxon"
                else "Generalist Online Resume defaults to Continental Standard for French/Portuguese."
            )
            return StrategyResolution(
                strategy="generalist_online_resume",
                cultural_standard=standard,
                resolved_language=final_lang,
                rationale=rationale,
                company_profile=CompanyProfile(),
            )

        company_summary, sources = self.fetch_company_context(company, country)
        profile = self._classify_company_profile(
            company=company,
            job_description=job_description,
            summary=company_summary,
            sources=sources,
        )
        resolved_language, lang_reason = self._infer_target_language(
            explicit_lang=explicit_lang,
            country=country,
            profile=profile,
            job_description=job_description,
        )
        cultural_standard, std_reason = self._classify_cultural_standard(
            company=company,
            country=country,
            profile=profile,
            resolved_language=resolved_language,
        )

        rationale = f"{std_reason} {lang_reason}".strip()
        return StrategyResolution(
            strategy=resolved_strategy,
            cultural_standard=cultural_standard,
            resolved_language=resolved_language,
            rationale=rationale,
            company_profile=profile,
        )

    @staticmethod
    def _resolve_tier(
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

    @staticmethod
    def _classify_company_profile(
        *,
        company: str,
        job_description: str,
        summary: str,
        sources: list[str],
    ) -> CompanyProfile:
        company_lower = company.strip().lower()
        combined = f"{summary} {job_description}"

        origin_country = ""
        if any(firm in company_lower for firm in _US_UK_MULTINATIONALS):
            origin_country = "US"
        else:
            for candidate_origin, pattern in _ORIGIN_PATTERNS:
                if pattern.search(summary):
                    origin_country = candidate_origin
                    break

        company_type: CompanyType = "unknown"
        if any(firm in company_lower for firm in _QUANT_IB_COMPANIES) or bool(
            _QUANT_IB_RE.search(combined)
        ):
            company_type = "quant_ib"
            origin_country = origin_country or "US"
        elif any(firm in company_lower for firm in _US_UK_MULTINATIONALS):
            company_type = "multinational"
        elif _STARTUP_RE.search(combined):
            company_type = "startup"
        elif _MULTINATIONAL_RE.search(summary):
            company_type = "multinational"
        elif _MIDSIZE_RE.search(combined):
            company_type = "midsize"
        elif origin_country:
            company_type = "local_corporate"

        return CompanyProfile(
            company_type=company_type,
            origin_country=origin_country,
            summary=summary,
            sources=tuple(sources),
        )

    @staticmethod
    def _infer_target_language(
        *,
        explicit_lang: ResolvedLanguage | None,
        country: str,
        profile: CompanyProfile,
        job_description: str,
    ) -> tuple[ResolvedLanguage, str]:
        if explicit_lang is not None:
            return (explicit_lang, "")

        jd_lang = detect_text_language(job_description)
        if jd_lang is not None:
            return (
                jd_lang,
                f"Language inferred as '{jd_lang.upper()}' from the job description.",
            )

        country_lower = country.strip().lower()
        if country_lower in _ANGLO_SAXON_COUNTRIES:
            return (
                "en",
                f"Language inferred as 'EN' for Anglo-Saxon market '{country.strip()}'.",
            )

        if profile.company_type == "quant_ib" or profile.origin_country in _ANGLO_ORIGINS:
            return (
                "en",
                (
                    f"Language inferred as 'EN' for international/Anglo-origin "
                    f"{profile.company_type} employer."
                ),
            )

        if country_lower in _FRANCOPHONE_COUNTRIES:
            return (
                "fr",
                (
                    f"Language inferred as 'FR' for {profile.company_type} employer in "
                    f"'{country.strip()}'."
                ),
            )

        if country_lower in _LUSOPHONE_COUNTRIES:
            return (
                "pt-br",
                (
                    f"Language inferred as 'PT-BR' for {profile.company_type} employer in "
                    f"'{country.strip()}'."
                ),
            )

        return ("en", "Defaulted to 'EN' for international engineering market.")

    @staticmethod
    def _classify_cultural_standard(
        *,
        company: str,
        country: str,
        profile: CompanyProfile,
        resolved_language: ResolvedLanguage,
    ) -> tuple[CulturalStandard, str]:
        country_lower = country.strip().lower()
        company_label = company.strip() or "the target firm"

        if country_lower in _ANGLO_SAXON_COUNTRIES:
            return (
                "anglo_saxon",
                (
                    f"Target country '{country.strip()}' follows the Anglo-Saxon standard "
                    "(no photo, no Interests, metric-dense layout)."
                ),
            )

        if profile.company_type == "quant_ib":
            return (
                "anglo_saxon",
                (
                    f"'{company_label}' is classified as a quant fund / Tier-1 financial firm; "
                    "applying Anglo-Saxon standard even in EU offices."
                ),
            )

        if profile.origin_country in _ANGLO_ORIGINS:
            return (
                "anglo_saxon",
                (
                    f"'{company_label}' ({profile.origin_country}-origin {profile.company_type}) "
                    "follows the Anglo-Saxon standard (no photo, no Interests)."
                ),
            )

        if profile.company_type == "startup" and resolved_language == "en":
            return (
                "anglo_saxon",
                (
                    f"'{company_label}' is an English-working startup/scale-up; "
                    "applying Anglo-Saxon standard (no photo, no Interests)."
                ),
            )

        if profile.origin_country in _CONTINENTAL_ORIGINS:
            return (
                "continental",
                (
                    f"'{company_label}' ({profile.origin_country}-origin {profile.company_type}) "
                    "uses the Continental standard (circular photo, Interests, 1-flagship budget)."
                ),
            )

        if country_lower and country_lower not in {"unknown-country", "none"}:
            return (
                "continental",
                (
                    f"Target country '{country.strip()}' with {profile.company_type} profile "
                    "uses the Continental standard (circular photo, Interests, 1-flagship budget)."
                ),
            )

        return (
            "anglo_saxon",
            (
                "No Continental corporate indicator found; defaulting to ATS-safe "
                "Anglo-Saxon standard (no photo, no Interests)."
            ),
        )
