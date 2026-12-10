"""
Web-grounded company research, 9-archetype employer classification,
dual-query engineering/product hook retrieval, automatic target language
inference, employer evaluation rubrics, and CV cultural-standard resolution.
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
    "scaleup",
    "midsize",
    "multinational",
    "quant_ib",
    "consulting",
    "research_lab",
    "public_institution",
    "local_corporate",
    "unknown",
]
ResolvedStrategy = Literal[
    "targeted_resume",
    "networking_resume",
    "master_cv",
    "generalist_online_resume",
]


def resolve_application_tier(
    requested_strategy: str, role: str = ""
) -> ResolvedStrategy:
    """
    Resolve the document strategy tier without inspecting job description boilerplate.

    Explicit tiers (`targeted_resume`, `networking_resume`, `master_cv`,
    `generalist_online_resume`, and legacy aliases) are honored verbatim. When
    `requested_strategy` is `"auto"`, only an explicit career-fair / handout role
    label selects `"networking_resume"`; standard job applications always resolve
    to `"targeted_resume"` even if the posting text mentions campus events.
    """
    valid_tiers: dict[str, ResolvedStrategy] = {
        "targeted_resume": "targeted_resume",
        "online_ats": "targeted_resume",
        "general": "targeted_resume",
        "networking_resume": "networking_resume",
        "in_person": "networking_resume",
        "master_cv": "master_cv",
        "generalist_online_resume": "generalist_online_resume",
    }
    normalized = requested_strategy.strip().lower()
    if normalized in valid_tiers:
        return valid_tiers[normalized]

    role_hint = role.strip().lower()
    if any(
        phrase in role_hint
        for phrase in ("career fair", "forum entreprises", "networking handout")
    ):
        return "networking_resume"
    return "targeted_resume"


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
)

_MBB_STRATEGY_CONSULTANCIES: tuple[str, ...] = (
    "mckinsey",
    "bain",
    "bcg",
    "boston consulting",
    "oliver wyman",
    "kearney",
    "l.e.k.",
)

_EU_CONSULTANCIES: tuple[str, ...] = (
    "capgemini",
    "wavestone",
    "sia partners",
    "sopra steria",
    "alten",
    "altran",
    "roland berger",
    "accenture",
    "deloitte",
    "pwc",
    "ey",
    "kpmg",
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

_SCALEUP_COMPANIES: tuple[str, ...] = (
    "mistral",
    "doctolib",
    "qonto",
    "alan",
    "back market",
    "dataiku",
    "contentsquare",
    "pigment",
    "exotec",
    "n26",
    "revolut",
    "monzo",
    "klarna",
    "celonis",
    "hugging face",
    "huggingface",
    "deepl",
    "mirakl",
    "spendesk",
    "swile",
)

_RESEARCH_LAB_COMPANIES: tuple[str, ...] = (
    "inria",
    "cnrs",
    "cea",
    "cern",
    "fraunhofer",
    "max planck",
    "eth zurich",
    "epfl",
    "inserm",
    "onera",
    "pasteur",
    "mit ",
    "stanford",
)

_PUBLIC_INSTITUTIONS: tuple[str, ...] = (
    "european space agency",
    "esa",
    "european commission",
    "banque de france",
    "european central bank",
    "oecd",
    "ocde",
    "united nations",
    "unesco",
    "cnes",
    "amf",
)

_QUANT_IB_RE = re.compile(
    r"\b(quantitative (?:hedge fund|trading|investment|research)|"
    r"proprietary trading|market maker|hedge fund|investment bank|wall street)\b",
    re.IGNORECASE,
)
_RESEARCH_LAB_RE = re.compile(
    r"\b(research institute|national (?:laboratory|research)|academic lab|"
    r"university (?:laboratory|research)|phd|doctoral|r&d institute|"
    r"institut national de recherche|laboratoire de recherche)\b",
    re.IGNORECASE,
)
_PUBLIC_INSTITUTION_RE = re.compile(
    r"\b(intergovernmental|government agency|public institution|central bank|"
    r"european union agency|regulatory authority|ministry of|public sector)\b",
    re.IGNORECASE,
)
_CONSULTING_RE = re.compile(
    r"\b(management consulting|strategy consulting|consulting firm|"
    r"advisory services|it consulting|cabinet de conseil|esn)\b",
    re.IGNORECASE,
)
_SCALEUP_RE = re.compile(
    r"\b(scale-up|scaleup|unicorn|series [b-f]\b|next40|french tech 120|"
    r"hyper-growth|hypergrowth)\b",
    re.IGNORECASE,
)
_STARTUP_RE = re.compile(
    r"\b(startup|start-up|series a\b|seed[- ]stage|"
    r"venture[- ]backed|y combinator|station f|saas startup|early-stage)\b",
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

_EVALUATION_LENS_BY_TYPE: dict[CompanyType, str] = {
    "quant_ib": (
        "Prioritize low-latency C++/Python engineering, algorithms, mathematical/statistical "
        "modeling, and hard quantitative metrics; keep cover letter concise and analytical."
    ),
    "research_lab": (
        "Prioritize research methodology, mathematical/ML modeling (multi-omic ML, ODE/Petri "
        "Net simulation), academic honors (BRAFITEC), reproducibility, and alignment with lab axes."
    ),
    "consulting": (
        "Prioritize quantified business outcomes, structured problem solving, leadership and "
        "mentoring, academic excellence, and crisp executive clarity."
    ),
    "startup": (
        "Prioritize end-to-end ownership, rapid shipping, full-stack/systems versatility, "
        "and direct enthusiasm for the startup's specific product and technical bottlenecks."
    ),
    "scaleup": (
        "Prioritize scalable architecture, product engineering velocity, cloud/AI deployment "
        "impact, and concrete alignment with the scale-up's flagship platform."
    ),
    "public_institution": (
        "Prioritize institutional mission alignment, formal register, analytical/regulatory "
        "rigor, public impact, and multilingual capability."
    ),
    "multinational": (
        "Prioritize production reliability, maintainable system architecture, cross-team "
        "collaboration, and direct stack alignment with the target business unit."
    ),
    "midsize": (
        "Prioritize pragmatic engineering impact, autonomy across the stack, client/product "
        "delivery, and cultural fit."
    ),
    "local_corporate": (
        "Prioritize domain reliability, structured engineering execution, relevant academic "
        "pedigree, and genuine motivation for the firm's core industrial or financial sector."
    ),
    "unknown": (
        "Prioritize direct JD technical stack overlap, measurable engineering outcomes, and "
        "clear role alignment."
    ),
}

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
        "Belgium",
        re.compile(r"\b(belgian|belgium|brussels|antwerp)\b", re.IGNORECASE),
    ),
    (
        "Italy",
        re.compile(r"\b(italian|italy|milan|rome|turin)\b", re.IGNORECASE),
    ),
    (
        "Spain",
        re.compile(r"\b(spanish|spain|madrid|barcelona)\b", re.IGNORECASE),
    ),
    (
        "Sweden",
        re.compile(r"\b(swedish|sweden|stockholm|gothenburg)\b", re.IGNORECASE),
    ),
    (
        "Ireland",
        re.compile(r"\b(irish|ireland|dublin)\b", re.IGNORECASE),
    ),
    (
        "Canada",
        re.compile(r"\b(canadian|canada|toronto|montreal|vancouver)\b", re.IGNORECASE),
    ),
    (
        "Australia",
        re.compile(r"\b(australian|australia|sydney|melbourne)\b", re.IGNORECASE),
    ),
)

_HQ_CLAUSE_RE = re.compile(
    r"\b(?:headquartered|based)\s+in\s+([^.;]+)",
    re.IGNORECASE,
)

_ANGLO_ORIGINS: frozenset[str] = frozenset({"US", "UK", "Ireland", "Canada", "Australia"})
_CONTINENTAL_ORIGINS: frozenset[str] = frozenset(
    {
        "France",
        "Germany",
        "Switzerland",
        "Netherlands",
        "Belgium",
        "Luxembourg",
        "Italy",
        "Spain",
        "Sweden",
        "Brazil",
    }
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
    """Structured web-researched profile and engineering hooks of the target employer."""

    company_type: CompanyType = "unknown"
    origin_country: str = ""
    summary: str = ""
    engineering_focus: str = ""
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
    def engineering_focus(self) -> str:
        """Targeted web snippets covering employer products, stack, or recent engineering work."""
        return self.company_profile.engineering_focus

    @property
    def sources(self) -> tuple[str, ...]:
        """Reference URLs backing the company brief."""
        return self.company_profile.sources

    @property
    def company_type(self) -> CompanyType:
        """Classified employer archetype."""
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


def get_employer_evaluation_lens(company_type: CompanyType) -> str:
    """Return concrete selection and cover-letter framing guidance for the employer archetype."""
    return _EVALUATION_LENS_BY_TYPE.get(company_type, _EVALUATION_LENS_BY_TYPE["unknown"])


def format_strategy_context_block(
    resolution: StrategyResolution,
    *,
    document_type: str = "resume",
) -> str:
    """Build an explicit instruction header injecting standard/register, rubric, and web context."""
    origin_suffix = (
        f" (Origin: {resolution.origin_country})" if resolution.origin_country else ""
    )
    if document_type == "cover_letter":
        register_label = (
            "ANGLO-SAXON FORMAL REGISTER (direct, metric-driven, concise business prose; "
            "strictly NO profile photo, NO resume sections, closing Signature.pdf)"
            if resolution.cultural_standard == "anglo_saxon"
            else "CONTINENTAL FORMAL REGISTER (structured European/Brazilian formal letter prose; "
            "strictly NO profile photo, NO resume sections, closing Signature.pdf)"
        )
        lines = [
            "Document Type: Cover Letter (strictly 1-page narrative letter — NEVER a resume)",
            f"Resolved Target Language: {resolution.resolved_language}",
            f"Resolved Cultural Register: {register_label}",
            f"Employer Profile: {resolution.company_type}{origin_suffix}",
            f"Employer Evaluation Lens: {get_employer_evaluation_lens(resolution.company_type)}",
            f"Strategy Rationale: {resolution.rationale}",
        ]
    else:
        standard_label = (
            "ANGLO-SAXON STANDARD (strictly NO profile photo, NO Interests section, "
            "use \\small and metric density)"
            if resolution.cultural_standard == "anglo_saxon"
            else "CONTINENTAL STANDARD (include circular profile photo on resumes, "
            "mandatory Interests section, use \\footnotesize and 1-flagship budget)"
        )
        lines = [
            f"Resolved Strategy Tier: {resolution.strategy}",
            f"Resolved Target Language: {resolution.resolved_language}",
            f"Resolved Geographical Standard: {standard_label}",
            f"Employer Profile: {resolution.company_type}{origin_suffix}",
            f"Employer Evaluation Lens: {get_employer_evaluation_lens(resolution.company_type)}",
            f"Strategy Rationale: {resolution.rationale}",
        ]
    if resolution.company_summary:
        lines.append(f"Company Web Brief: {resolution.company_summary}")
    if resolution.engineering_focus:
        lines.append(
            f"Company Products & Engineering Context: {resolution.engineering_focus}"
        )
    if resolution.corpus_precedent:
        lines.append(f"Historical Corpus Precedent: {resolution.corpus_precedent}")
    return "\n".join(lines)


def _merge_unique_sources(primary: list[str], extra: list[str], limit: int = 3) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for url in [*primary, *extra]:
        if url and url not in seen:
            seen.add(url)
            merged.append(url)
            if len(merged) >= limit:
                break
    return merged


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(item in text for item in patterns)


class CompanyResearchClient:
    """
    Performs dual-query public web research (Wikipedia, DuckDuckGo Instant Answer,
    and DuckDuckGo Lite corporate + engineering/product snippets) and resolves
    strategy tier, employer archetype, target language, and CV cultural standard.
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

    def _query_duckduckgo_lite(
        self, query_text: str, *, max_chars: int = 600
    ) -> tuple[str, list[str]]:
        url = f"https://lite.duckduckgo.com/lite/?q={quote(query_text)}"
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
            combined[:max_chars].rsplit(" ", 1)[0] + "..."
            if len(combined) > max_chars
            else combined
        )
        return (trimmed, links)

    def fetch_company_context(
        self, company: str, country: str = ""
    ) -> tuple[str, list[str]]:
        """Query Wikipedia, DuckDuckGo Instant Answer, and DuckDuckGo Lite for employer profile."""
        cleaned = company.strip()
        if cleaned.lower() in _PLACEHOLDER_COMPANIES:
            return ("", [])

        summary, sources = self._query_wikipedia(cleaned)
        if summary:
            return (summary, sources)

        summary, sources = self._query_duckduckgo_instant(cleaned)
        if summary:
            return (summary, sources)

        query_parts = [cleaned, "company", "headquarters"]
        if country.strip() and country.strip().lower() not in {"unknown-country", "none"}:
            query_parts.append(country.strip())
        return self._query_duckduckgo_lite(" ".join(query_parts))

    def fetch_engineering_focus(
        self, company: str, role: str = ""
    ) -> tuple[str, list[str]]:
        """Query DuckDuckGo Lite for concrete employer products, engineering stack, and news."""
        cleaned = company.strip()
        if cleaned.lower() in _PLACEHOLDER_COMPANIES:
            return ("", [])
        role_hint = role.strip() or "engineering"
        query_text = f"{cleaned} {role_hint} products technology"
        return self._query_duckduckgo_lite(query_text, max_chars=450)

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
        Resolve active strategy tier, 9-archetype employer profile, target language,
        and Anglo-Saxon vs. Continental standard using dual-query web research and JD signals.
        """
        resolved_strategy: ResolvedStrategy = resolve_application_tier(
            requested_strategy, role
        )
        explicit_lang = normalize_explicit_language(language)

        if resolved_strategy == "master_cv":
            return StrategyResolution(
                strategy="master_cv",
                cultural_standard="continental",
                resolved_language=explicit_lang or "en",
                rationale="Master CV always follows the comprehensive archival Continental format.",
                company_profile=CompanyProfile(),
            )

        if resolved_strategy == "generalist_online_resume":
            final_lang: ResolvedLanguage = explicit_lang or "en"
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

        company_summary, profile_sources = self.fetch_company_context(company, country)
        engineering_focus, eng_sources = self.fetch_engineering_focus(company, role)
        if engineering_focus and engineering_focus == company_summary:
            engineering_focus = ""

        profile = self._classify_company_profile(
            company=company,
            job_description=job_description,
            summary=company_summary,
            engineering_focus=engineering_focus,
            sources=_merge_unique_sources(profile_sources, eng_sources),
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
        requested_strategy: str, role: str, _job_description: str = ""
    ) -> ResolvedStrategy:
        return resolve_application_tier(requested_strategy, role)

    @staticmethod
    def _earliest_origin_match(text: str) -> str:
        best_pos: int | None = None
        best_origin = ""
        for candidate_origin, pattern in _ORIGIN_PATTERNS:
            match = pattern.search(text)
            if match is not None and (best_pos is None or match.start() < best_pos):
                best_pos = match.start()
                best_origin = candidate_origin
        return best_origin

    @classmethod
    def _detect_origin_country(cls, company_lower: str, summary: str) -> str:
        if _matches_any(company_lower, _US_UK_MULTINATIONALS) or _matches_any(
            company_lower, _MBB_STRATEGY_CONSULTANCIES
        ):
            return "US"
        if not summary:
            return ""

        first_sentence = re.split(r"(?<=[.!?])\s+", summary.strip(), maxsplit=1)[0]
        for hq_match in _HQ_CLAUSE_RE.finditer(first_sentence):
            origin = cls._earliest_origin_match(hq_match.group(1))
            if origin:
                return origin

        first_origin = cls._earliest_origin_match(first_sentence)
        if first_origin:
            return first_origin

        for hq_match in _HQ_CLAUSE_RE.finditer(summary):
            origin = cls._earliest_origin_match(hq_match.group(1))
            if origin:
                return origin

        return cls._earliest_origin_match(summary)

    @staticmethod
    def _detect_company_type(
        company_lower: str, combined: str, summary: str, origin_country: str
    ) -> CompanyType:
        if _matches_any(company_lower, _QUANT_IB_COMPANIES) or bool(
            _QUANT_IB_RE.search(combined)
        ):
            return "quant_ib"
        if _matches_any(company_lower, _RESEARCH_LAB_COMPANIES) or bool(
            _RESEARCH_LAB_RE.search(combined)
        ):
            return "research_lab"
        if _matches_any(company_lower, _PUBLIC_INSTITUTIONS) or bool(
            _PUBLIC_INSTITUTION_RE.search(combined)
        ):
            return "public_institution"
        if any(
            (
                _matches_any(company_lower, _MBB_STRATEGY_CONSULTANCIES),
                _matches_any(company_lower, _EU_CONSULTANCIES),
                bool(_CONSULTING_RE.search(combined)),
            )
        ):
            return "consulting"
        if _matches_any(company_lower, _US_UK_MULTINATIONALS):
            return "multinational"
        if _matches_any(company_lower, _SCALEUP_COMPANIES) or bool(
            _SCALEUP_RE.search(combined)
        ):
            return "scaleup"
        if _STARTUP_RE.search(combined):
            return "startup"
        if _MULTINATIONAL_RE.search(summary):
            return "multinational"
        if _MIDSIZE_RE.search(combined):
            return "midsize"
        if origin_country:
            return "local_corporate"
        return "unknown"

    @classmethod
    def _classify_company_profile(
        cls,
        *,
        company: str,
        job_description: str,
        summary: str,
        engineering_focus: str,
        sources: list[str],
    ) -> CompanyProfile:
        company_lower = company.strip().lower()
        combined = f"{summary} {engineering_focus} {job_description}"
        origin_country = cls._detect_origin_country(company_lower, summary)
        company_type = cls._detect_company_type(
            company_lower, combined, summary, origin_country
        )
        if company_type == "quant_ib" and not origin_country:
            origin_country = "US"

        return CompanyProfile(
            company_type=company_type,
            origin_country=origin_country,
            summary=summary,
            engineering_focus=engineering_focus,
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
        company_lower = company.strip().lower()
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

        if profile.company_type == "consulting" and _matches_any(
            company_lower, _MBB_STRATEGY_CONSULTANCIES
        ):
            return (
                "anglo_saxon",
                (
                    f"'{company_label}' is a global Tier-1 strategy consultancy; "
                    "applying Anglo-Saxon standard (no photo, impact-dense layout)."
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

        if profile.company_type in {"startup", "scaleup"} and resolved_language == "en":
            return (
                "anglo_saxon",
                (
                    f"'{company_label}' is an English-working {profile.company_type}; "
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
