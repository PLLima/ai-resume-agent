"""
Unit tests for web-grounded company research and automatic strategy classification.
"""

import unittest

import httpx

from src.utils.company_research import (
    CompanyResearchClient,
    StrategyResolution,
    format_strategy_context_block,
)


class TestCompanyResearchAndStrategy(unittest.TestCase):
    """Test cases for Wikipedia/DuckDuckGo lookups and Anglo-Saxon vs. Continental rules."""

    def test_wikipedia_lookup_classifies_french_firm_as_continental(self) -> None:
        """Verify European/French corporate firm resolves to Continental standard."""

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "action=opensearch" in url:
                return httpx.Response(200, json=["Dassault", ["Dassault Systèmes"]])
            if "/page/summary/" in url:
                return httpx.Response(
                    200,
                    json={
                        "extract": (
                            "Dassault Systèmes is a French multinational software "
                            "corporation headquartered in Vélizy-Villacoublay, France."
                        ),
                        "content_urls": {
                            "desktop": {
                                "page": "https://en.wikipedia.org/wiki/Dassault_Syst%C3%A8mes"
                            }
                        },
                    },
                )
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
            client = CompanyResearchClient(http_client=http)
            res = client.resolve_strategy(
                company="Dassault Systèmes",
                role="C++ Software Engineer Intern",
                country="France",
                requested_strategy="auto",
                language="fr",
            )

        self.assertEqual(res.strategy, "targeted_resume")
        self.assertEqual(res.cultural_standard, "continental")
        self.assertIn("French multinational software", res.company_summary)
        self.assertEqual(
            res.sources,
            ("https://en.wikipedia.org/wiki/Dassault_Syst%C3%A8mes",),
        )

    def test_quant_fund_or_us_multinational_in_eu_resolves_to_anglo_saxon(self) -> None:
        """Verify quant funds and top US multinationals in Paris use Anglo-Saxon standard."""

        def _offline(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        with httpx.Client(transport=httpx.MockTransport(_offline)) as http:
            client = CompanyResearchClient(http_client=http)
            quant_res = client.resolve_strategy(
                company="Qube Research & Technologies",
                role="Quantitative Developer Intern",
                country="France",
                requested_strategy="auto",
            )
            us_tech_res = client.resolve_strategy(
                company="Amazon",
                role="SDE Intern",
                country="Germany",
                requested_strategy="auto",
            )

        self.assertEqual(quant_res.cultural_standard, "anglo_saxon")
        self.assertEqual(us_tech_res.cultural_standard, "anglo_saxon")

    def test_duckduckgo_fallback_classifies_unknown_quant_firm_from_web_brief(self) -> None:
        """Verify DuckDuckGo fallback drives classification when Wikipedia has no match."""

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "wikipedia.org" in url:
                return httpx.Response(200, json=["ApexQuant", []])
            if "duckduckgo.com" in url:
                return httpx.Response(
                    200,
                    json={
                        "AbstractText": (
                            "ApexQuant is a quantitative hedge fund and proprietary "
                            "trading firm operating across London and Paris."
                        ),
                        "AbstractURL": "https://example.com/apexquant",
                    },
                )
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
            client = CompanyResearchClient(http_client=http)
            res = client.resolve_strategy(
                company="ApexQuant",
                role="Quant Researcher",
                country="France",
                requested_strategy="auto",
            )

        self.assertEqual(res.cultural_standard, "anglo_saxon")
        self.assertIn("quantitative hedge fund", res.company_summary)
        self.assertEqual(res.sources, ("https://example.com/apexquant",))

    def test_baseline_tiers_preserve_explicit_strategy_and_format_context(self) -> None:
        """Verify explicit baseline tiers keep their rules and format context blocks cleanly."""

        def _noop(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_noop)) as http:
            client = CompanyResearchClient(http_client=http)
            gen_en = client.resolve_strategy(
                company="none",
                role="",
                country="France",
                requested_strategy="generalist_online_resume",
                language="en",
            )
            gen_fr = client.resolve_strategy(
                company="none",
                role="",
                country="France",
                requested_strategy="generalist_online_resume",
                language="fr",
            )
            master = client.resolve_strategy(
                company="none",
                role="",
                country="France",
                requested_strategy="master_cv",
                language="en",
            )

        self.assertEqual(gen_en.cultural_standard, "anglo_saxon")
        self.assertEqual(gen_fr.cultural_standard, "continental")
        self.assertEqual(master.cultural_standard, "continental")

        block = format_strategy_context_block(
            StrategyResolution(
                strategy="targeted_resume",
                cultural_standard="anglo_saxon",
                rationale="US multinational.",
                company_summary="Global cloud provider.",
                sources=(),
            )
        )
        self.assertIn("ANGLO-SAXON STANDARD", block)
        self.assertIn("Company Web Brief: Global cloud provider.", block)


if __name__ == "__main__":
    unittest.main()
