"""
Unit tests for web-grounded company research, company-type classification,
automatic language inference, and cultural-standard resolution.
"""

import unittest

import httpx

from src.utils.company_research import (
    CompanyProfile,
    CompanyResearchClient,
    StrategyResolution,
    detect_text_language,
    format_strategy_context_block,
    resolve_application_tier,
)


class TestCompanyResearchAndStrategy(unittest.TestCase):
    """Test cases for Wikipedia/DuckDuckGo lookups, language inference, and CV standards."""

    def test_wikipedia_lookup_classifies_french_firm_as_continental_fr(self) -> None:
        """Verify European/French corporate firm resolves to Continental standard and FR."""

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
                role="Ingénieur C++",
                country="France",
                requested_strategy="auto",
                language="auto",
            )

        self.assertEqual(res.strategy, "targeted_resume")
        self.assertEqual(res.cultural_standard, "continental")
        self.assertEqual(res.resolved_language, "fr")
        self.assertEqual(res.company_type, "multinational")
        self.assertEqual(res.origin_country, "France")
        self.assertIn("French multinational software", res.company_summary)
        self.assertEqual(
            res.sources,
            ("https://en.wikipedia.org/wiki/Dassault_Syst%C3%A8mes",),
        )

    def test_quant_fund_and_us_multinational_in_eu_resolve_to_anglo_saxon_en(
        self,
    ) -> None:
        """Verify quant funds and US multinationals in EU resolve to Anglo-Saxon and EN."""

        def _offline(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        with httpx.Client(transport=httpx.MockTransport(_offline)) as http:
            client = CompanyResearchClient(http_client=http)
            quant_res = client.resolve_strategy(
                company="Qube Research & Technologies",
                role="Quantitative Developer Intern",
                country="France",
                requested_strategy="auto",
                language="auto",
            )
            us_tech_res = client.resolve_strategy(
                company="Amazon",
                role="SDE Intern",
                country="Germany",
                requested_strategy="auto",
                language="auto",
            )

        self.assertEqual(quant_res.cultural_standard, "anglo_saxon")
        self.assertEqual(quant_res.resolved_language, "en")
        self.assertEqual(quant_res.company_type, "quant_ib")
        self.assertEqual(us_tech_res.cultural_standard, "anglo_saxon")
        self.assertEqual(us_tech_res.resolved_language, "en")
        self.assertEqual(us_tech_res.company_type, "multinational")

    def test_duckduckgo_lite_fallback_classifies_startup_and_infers_jd_language(
        self,
    ) -> None:
        """Verify DuckDuckGo Lite HTML snippets classify startups missing from Wikipedia."""

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "wikipedia.org" in url:
                return httpx.Response(200, json=["NovaPulse", []])
            if "api.duckduckgo.com" in url:
                return httpx.Response(200, json={"AbstractText": ""})
            if "lite.duckduckgo.com" in url:
                html_body = (
                    "<table><tr><td>"
                    "<a class='result-link' href='https://novapulse.ai/about'>NovaPulse</a>"
                    "</td></tr><tr><td class='result-snippet'>"
                    "NovaPulse is a Series A AI startup founded in Paris building "
                    "developer tooling for distributed teams."
                    "</td></tr></table>"
                )
                return httpx.Response(200, text=html_body)
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
            client = CompanyResearchClient(http_client=http)
            en_startup = client.resolve_strategy(
                company="NovaPulse",
                role="Founding Systems Engineer",
                country="France",
                job_description=(
                    "We are looking for a systems engineering intern. "
                    "Responsibilities include working with our team on low-latency services."
                ),
                requested_strategy="auto",
                language="auto",
            )
            fr_startup = client.resolve_strategy(
                company="NovaPulse",
                role="Ingénieur Systèmes",
                country="France",
                job_description=(
                    "Nous recherchons un ingénieur stage césure au sein de notre équipe. "
                    "Missions : développement backend et maîtrise des systèmes distribués."
                ),
                requested_strategy="auto",
                language="auto",
            )

        self.assertEqual(en_startup.company_type, "startup")
        self.assertEqual(en_startup.resolved_language, "en")
        self.assertEqual(en_startup.cultural_standard, "anglo_saxon")
        self.assertEqual(en_startup.sources, ("https://novapulse.ai/about",))

        self.assertEqual(fr_startup.company_type, "startup")
        self.assertEqual(fr_startup.resolved_language, "fr")
        self.assertEqual(fr_startup.cultural_standard, "continental")

    def test_detect_text_language_and_brazil_auto_inference(self) -> None:
        """Verify EN/FR/PT-BR text language detection and Brazil local inference."""
        self.assertEqual(
            detect_text_language(
                "Estamos buscando um estagiário de engenharia com experiência em Python. "
                "Requisitos e responsabilidades da vaga na nossa equipe."
            ),
            "pt-br",
        )
        self.assertIsNone(detect_text_language("short"))

        def _offline(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        with httpx.Client(transport=httpx.MockTransport(_offline)) as http:
            client = CompanyResearchClient(http_client=http)
            br_res = client.resolve_strategy(
                company="Banco Local",
                role="Engenheiro de Software",
                country="Brazil",
                language="auto",
            )
        self.assertEqual(br_res.resolved_language, "pt-br")
        self.assertEqual(br_res.cultural_standard, "continental")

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
                language="pt-br",
            )

        self.assertEqual(gen_en.cultural_standard, "anglo_saxon")
        self.assertEqual(gen_en.resolved_language, "en")
        self.assertEqual(gen_fr.cultural_standard, "continental")
        self.assertEqual(gen_fr.resolved_language, "fr")
        self.assertEqual(master.cultural_standard, "continental")
        self.assertEqual(master.resolved_language, "pt-br")

        block = format_strategy_context_block(
            StrategyResolution(
                strategy="targeted_resume",
                cultural_standard="anglo_saxon",
                resolved_language="en",
                rationale="US multinational.",
                company_profile=CompanyProfile(
                    company_type="multinational",
                    origin_country="US",
                    summary="Global cloud provider.",
                    sources=(),
                ),
            )
        )
        self.assertIn("Resolved Target Language: en", block)
        self.assertIn("ANGLO-SAXON STANDARD", block)
        self.assertIn("Employer Profile: multinational (Origin: US)", block)
        self.assertIn("Employer Evaluation Lens:", block)
        self.assertIn("Company Web Brief: Global cloud provider.", block)

        cl_block = format_strategy_context_block(
            StrategyResolution(
                strategy="targeted_resume",
                cultural_standard="anglo_saxon",
                resolved_language="en",
                rationale="US investment bank.",
                company_profile=CompanyProfile(
                    company_type="quant_ib",
                    origin_country="US",
                    summary="Global investment bank.",
                    engineering_focus="Athena Python risk platform.",
                    sources=(),
                ),
            ),
            document_type="cover_letter",
        )
        self.assertIn("Document Type: Cover Letter", cl_block)
        self.assertIn("ANGLO-SAXON FORMAL REGISTER", cl_block)
        self.assertIn("Signature.pdf", cl_block)
        self.assertNotIn("Resolved Strategy Tier: targeted_resume", cl_block)
        self.assertNotIn("Interests section", cl_block)

    def test_expanded_archetypes_and_dual_query_engineering_focus(self) -> None:
        """Verify scaleup, consulting (MBB vs EU), research_lab, public_institution, and hooks."""

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "products" in url and "Exotec" in url:
                html_body = (
                    "<table><tr><td>"
                    "<a class='result-link' href='https://exotec.com/skypod'>Skypod</a>"
                    "</td></tr><tr><td class='result-snippet'>"
                    "Exotec builds Skypod autonomous warehouse robots powered by C++ and ROS."
                    "</td></tr></table>"
                )
                return httpx.Response(200, text=html_body)
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
            client = CompanyResearchClient(http_client=http)
            scaleup = client.resolve_strategy(
                company="Exotec",
                role="Robotics Engineer",
                country="France",
                job_description=(
                    "We are looking for a robotics engineering intern to work with our "
                    "distributed C++ team on autonomous systems."
                ),
                language="auto",
            )
            mbb = client.resolve_strategy(
                company="McKinsey & Company",
                role="Business Analyst Intern",
                country="France",
                language="auto",
            )
            eu_consulting = client.resolve_strategy(
                company="Wavestone",
                role="Consultant Cybersécurité",
                country="France",
                language="auto",
            )
            lab = client.resolve_strategy(
                company="INRIA",
                role="Research Intern",
                country="France",
                language="auto",
            )
            pub = client.resolve_strategy(
                company="European Space Agency",
                role="Flight Software Intern",
                country="France",
                language="auto",
            )

        self.assertEqual(scaleup.company_type, "scaleup")
        self.assertEqual(scaleup.cultural_standard, "anglo_saxon")
        self.assertIn("Skypod autonomous warehouse robots", scaleup.engineering_focus)

        self.assertEqual(mbb.company_type, "consulting")
        self.assertEqual(mbb.cultural_standard, "anglo_saxon")

        self.assertEqual(eu_consulting.company_type, "consulting")
        self.assertEqual(eu_consulting.cultural_standard, "continental")

        self.assertEqual(lab.company_type, "research_lab")
        self.assertEqual(lab.cultural_standard, "continental")
        self.assertIn("research methodology", format_strategy_context_block(lab).lower())

        self.assertEqual(pub.company_type, "public_institution")
        self.assertEqual(pub.cultural_standard, "continental")

    def test_french_multinational_mentioning_us_subsidiary_stays_french_continental(
        self,
    ) -> None:
        """
        Regression test (BNP Paribas): a French firm headquartered in Paris whose
        Wikipedia summary mentions US subsidiaries in a later sentence must resolve
        to origin_country='France' and cultural_standard='continental', never 'US'.
        """
        bnp_extract = (
            "BNP Paribas is a French multinational universal bank and financial "
            "services holding company headquartered in Paris. It was founded in 2000 "
            "from the merger of Banque Nationale de Paris and Paribas. The group also "
            "had a presence in the United States through its subsidiaries Bank of the West."
        )

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "action=opensearch" in url:
                return httpx.Response(200, json=["BNP Paribas", ["BNP Paribas"]])
            if "/page/summary/" in url:
                return httpx.Response(
                    200,
                    json={
                        "extract": bnp_extract,
                        "content_urls": {
                            "desktop": {
                                "page": "https://en.wikipedia.org/wiki/BNP_Paribas"
                            }
                        },
                    },
                )
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(_handler)) as http:
            client = CompanyResearchClient(http_client=http)
            res = client.resolve_strategy(
                company="BNP Paribas",
                role="Stage - Data Scientist H/F",
                country="France",
                job_description=(
                    "Nous recherchons un stagiaire Data Scientist au sein de notre "
                    "équipe à Paris. Missions : modélisation et analyse de données."
                ),
                requested_strategy="auto",
                language="auto",
            )

        self.assertEqual(res.origin_country, "France")
        self.assertEqual(res.company_type, "multinational")
        self.assertEqual(res.cultural_standard, "continental")
        self.assertEqual(res.resolved_language, "fr")

    def test_career_fair_boilerplate_in_jd_does_not_flip_targeted_to_networking(
        self,
    ) -> None:
        """
        Regression test (Screenshot 11): campus 'career fair' or 'forum entreprises'
        mentions inside a job posting must NOT flip auto or targeted_resume to
        networking_resume; only explicit networking_resume or a career-fair role label may.
        """
        jd_with_boilerplate = (
            "Quantitative Research & Risk Analyst off-cycle internship in Paris. "
            "Meet our recruiting team at your university career fair or forum entreprises "
            "and submit your online application."
        )
        self.assertEqual(
            resolve_application_tier("auto", "Quantitative Research & Risk Analyst"),
            "targeted_resume",
        )
        self.assertEqual(
            resolve_application_tier("targeted_resume", "Career Fair Handout"),
            "targeted_resume",
        )
        self.assertEqual(
            resolve_application_tier("auto", "Forum Entreprises Handout"),
            "networking_resume",
        )

        def _offline(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        with httpx.Client(transport=httpx.MockTransport(_offline)) as http:
            client = CompanyResearchClient(http_client=http)
            res = client.resolve_strategy(
                company="JPMorganChase",
                role="Quantitative Research & Risk Analyst",
                country="France",
                job_description=jd_with_boilerplate,
                requested_strategy="auto",
                language="auto",
            )
        self.assertEqual(res.strategy, "targeted_resume")


if __name__ == "__main__":
    unittest.main()
