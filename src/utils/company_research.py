"""
Web-grounded company research and automatic strategy/cultural-standard resolution.
"""

import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

CulturalStandard = Literal["anglo_saxon", "continental"]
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

_ANGLO_SAXON_COMPANIES: tuple[str, ...] = (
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

_ANGLO_WEB_SIGNAL_RE = re.compile(
    r"\b("
    r"american multinational|u\.s\. multinational|wall street|"
    r"quantitative (?:hedge fund|trading|investment)|"
    r"proprietary trading|market maker|hedge fund|"
    r"headquartered in (?:the united states|new york|california|seattle|san francisco|"
    r"mountain view|cupertino|menlo park|redmond|chicago|boston|london)"
    r")\b",
    re.IGNORECASE,
)

_CONTINENTAL_WEB_SIGNAL_RE = re.compile(
    r"\b("
    r"french (?:multinational|bank|banking|company|software|aerospace|defense|technology)|"
    r"german (?:multinational|bank|company|software|automotive|engineering)|"
    r"swiss (?:bank|company)|european (?:exchange|bank|aerospace)|"
    r"headquartered in (?:paris|la défense|véli[zs]y|toulouse|lyon|munich|berlin|"
    r"frankfurt|stuttgart|zurich|geneva|brussels|amsterdam|luxembourg)"
    r")\b",
    re.IGNORECASE,
)

_PLACEHOLDER_COMPANIES: frozenset[str] = frozenset(
    {"", "none", "unknown", "unknown-company", "default", "portfolio"}
)


@dataclass(frozen=True)
class StrategyResolution:
    """Resolved document tier, geographical standard, and web company context."""

    strategy: ResolvedStrategy
    cultural_standard: CulturalStandard
    rationale: str
    company_summary: str
    sources: tuple[str, ...]


def format_strategy_context_block(resolution: StrategyResolution) -> str:
    """Build an explicit instruction header injecting the resolved standard & company brief."""
    standard_label = (
        "ANGLO-SAXON STANDARD (strictly NO profile photo, NO Interests section, "
        "use \\small and metric density)"
        if resolution.cultural_standard == "anglo_saxon"
        else "CONTINENTAL STANDARD (include circular profile photo on resumes, "
        "mandatory Interests section, use \\footnotesize and 1-flagship budget)"
    )
    lines = [
        f"Resolved Strategy Tier: {resolution.strategy}",
        f"Resolved Geographical Standard: {standard_label}",
        f"Strategy Rationale: {resolution.rationale}",
    ]
    if resolution.company_summary:
        lines.append(f"Company Web Brief: {resolution.company_summary}")
    return "\n".join(lines)


class CompanyResearchClient:
    """Fetches public company briefs (Wikipedia / DuckDuckGo) and classifies CV standards."""

    def __init__(
        self,
        *,
        timeout: float = 8.0,
        http_client: httpx.Client | None = None,
    ):
        self.timeout = timeout
        self._http_client = http_client

    def _get_json(self, url: str) -> object | None:
        headers = {"User-Agent": _USER_AGENT, "Accept": "application/json"}
        try:
            if self._http_client is not None:
                response = self._http_client.get(url, headers=headers)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    response = client.get(url, headers=headers)
            if response.status_code != 200:
                return None
            return response.json()
        except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
            logger.debug("Company web lookup failed for %s: %s", url, exc)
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

        trimmed = extract[:600].rsplit(" ", 1)[0] + "..." if len(extract) > 600 else extract
        content_urls = summary_payload.get("content_urls")
        page_url = ""
        if isinstance(content_urls, dict):
            desktop = content_urls.get("desktop")
            if isinstance(desktop, dict):
                page_url = str(desktop.get("page") or "")
        sources = [page_url] if page_url else []
        return (trimmed, sources)

    def _query_duckduckgo(self, company: str) -> tuple[str, list[str]]:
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

    def fetch_company_context(self, company: str) -> tuple[str, list[str]]:
        """Query Wikipedia (fallback DuckDuckGo) for a concise public company brief."""
        cleaned = company.strip()
        if cleaned.lower() in _PLACEHOLDER_COMPANIES:
            return ("", [])

        summary, sources = self._query_wikipedia(cleaned)
        if summary:
            return (summary, sources)
        return self._query_duckduckgo(cleaned)

    def resolve_strategy(
        self,
        *,
        company: str,
        role: str,
        country: str,
        job_description: str = "",
        requested_strategy: str = "auto",
        language: str = "en",
    ) -> StrategyResolution:
        """
        Resolve the active resume strategy tier and Anglo-Saxon vs. Continental
        cultural standard using company web research, country, and role signals.
        """
        company_summary, sources = self.fetch_company_context(company)
        resolved_strategy: ResolvedStrategy = self._resolve_tier(
            requested_strategy, role, job_description
        )

        if resolved_strategy == "master_cv":
            return StrategyResolution(
                strategy="master_cv",
                cultural_standard="continental",
                rationale="Master CV always follows the comprehensive archival Continental format.",
                company_summary=company_summary,
                sources=tuple(sources),
            )

        if resolved_strategy == "generalist_online_resume":
            lang_norm = language.strip().lower()
            standard: CulturalStandard = (
                "anglo_saxon" if lang_norm.startswith("en") else "continental"
            )
            rationale = (
                "Generalist Online Resume defaults to Anglo-Saxon Standard for English."
                if standard == "anglo_saxon"
                else "Generalist Online Resume defaults to Continental Standard for French/Portuguese."
            )
            return StrategyResolution(
                strategy="generalist_online_resume",
                cultural_standard=standard,
                rationale=rationale,
                company_summary=company_summary,
                sources=tuple(sources),
            )

        cultural_standard, rationale = self._classify_cultural_standard(
            company=company,
            country=country,
            role=role,
            job_description=job_description,
            company_summary=company_summary,
        )

        return StrategyResolution(
            strategy=resolved_strategy,
            cultural_standard=cultural_standard,
            rationale=rationale,
            company_summary=company_summary,
            sources=tuple(sources),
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
    def _classify_cultural_standard(
        *,
        company: str,
        country: str,
        role: str,
        job_description: str,
        company_summary: str,
    ) -> tuple[CulturalStandard, str]:
        company_lower = company.strip().lower()
        country_lower = country.strip().lower()

        if country_lower in _ANGLO_SAXON_COUNTRIES:
            return (
                "anglo_saxon",
                (
                    f"Target country '{country.strip()}' follows the Anglo-Saxon standard "
                    "(no photo, no Interests, metric-dense layout)."
                ),
            )

        if any(firm in company_lower for firm in _ANGLO_SAXON_COMPANIES):
            return (
                "anglo_saxon",
                (
                    f"'{company.strip()}' is a top-tier multinational, quant fund, or Tier-1 "
                    "investment bank following the Anglo-Saxon standard even in EU offices."
                ),
            )

        combined_context = f"{company_summary} {role} {job_description}"
        has_anglo_signal = bool(_ANGLO_WEB_SIGNAL_RE.search(combined_context))
        has_continental_signal = bool(_CONTINENTAL_WEB_SIGNAL_RE.search(company_summary))

        if has_anglo_signal and not has_continental_signal:
            return (
                "anglo_saxon",
                (
                    f"Web research identifies '{company.strip() or 'the target firm'}' as a "
                    "US/UK multinational or quantitative trading/investment firm; applying "
                    "Anglo-Saxon standard (no photo, no Interests)."
                ),
            )

        if has_continental_signal:
            return (
                "continental",
                (
                    f"Web research identifies '{company.strip()}' as a European/Continental firm; "
                    "applying Continental standard (circular photo, Interests, 1-flagship budget)."
                ),
            )

        if country_lower and country_lower not in {"unknown-country", "none"}:
            return (
                "continental",
                (
                    f"Target country '{country.strip()}' with local/regional corporate profile "
                    "uses the Continental standard (circular photo, Interests, 1-flagship budget)."
                ),
            )

        return (
            "anglo_saxon",
            (
                "No European/Continental corporate indicator found; defaulting to ATS-safe "
                "Anglo-Saxon standard (no photo, no Interests)."
            ),
        )
