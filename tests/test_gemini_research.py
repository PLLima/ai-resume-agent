"""
Unit tests for Gemini Google Search company research and fallback resilience.
"""

import json
import unittest
from unittest.mock import MagicMock, patch

from src.config import Config
from src.utils.company_research import (
    CompanyProfile,
    CompanyResearchClient,
    StrategyResolution,
)
from src.utils.gemini_research import GeminiCompanyResearcher


class TestGeminiCompanyResearcher(unittest.TestCase):
    """Verify Gemini grounded search parsing, invariants, and fallback behavior."""

    def _make_fallback_stub(self) -> MagicMock:
        fallback = MagicMock(spec=CompanyResearchClient)
        fallback.resolve_strategy.return_value = StrategyResolution(
            strategy="targeted_resume",
            cultural_standard="continental",
            resolved_language="fr",
            rationale="Fallback Wikipedia/DDG resolution.",
            company_profile=CompanyProfile(
                company_type="local_corporate",
                origin_country="FR",
                summary="Fallback brief.",
                sources=("https://en.wikipedia.org/wiki/Thales_Group",),
            ),
        )
        return fallback

    def test_baseline_tiers_bypass_gemini_api_entirely(self) -> None:
        """Verify master_cv and generalist_online_resume never call Gemini Search."""
        fallback = self._make_fallback_stub()
        mock_agent_factory = MagicMock()

        researcher = GeminiCompanyResearcher(
            fallback_client=fallback,
            agent_factory=mock_agent_factory,
        )
        result = researcher.resolve_strategy(
            company="",
            role="",
            country="France",
            requested_strategy="generalist_online_resume",
            language="fr",
        )

        mock_agent_factory.assert_not_called()
        fallback.resolve_strategy.assert_called_once()
        self.assertEqual(result.rationale, "Fallback Wikipedia/DDG resolution.")

    def test_grounded_json_parses_profile_merges_citations_and_honors_jd_lang(
        self,
    ) -> None:
        """Verify fenced JSON parsing, grounding URL priority, and JD language guard."""
        fallback = self._make_fallback_stub()
        mock_agent = MagicMock()
        fenced_payload = json.dumps(
            {
                "company_type": "scaleup",
                "origin_country": "FR",
                "resolved_language": "en",
                "cultural_standard": "continental",
                "rationale": "French AI scaleup hiring in French for Paris R&D.",
                "company_summary": "Mistral AI builds frontier open-weight models.",
                "engineering_focus": "CUDA kernels, inference engines, distributed training.",
                "sources": [
                    "https://mistral.ai/news",
                    "https://mistral.ai/about",
                ],
            }
        )
        mock_agent.generate_with_search.return_value = (
            f"```json\n{fenced_payload}\n```",
            ("https://mistral.ai/about", "https://docs.mistral.ai"),
        )

        researcher = GeminiCompanyResearcher(
            fallback_client=fallback,
            agent_factory=lambda: mock_agent,
            model_name="gemini-4-hydrogen",
        )
        french_jd = (
            "Nous recherchons un ingénieur systèmes embarqués pour rejoindre notre "
            "équipe à Paris. Expérience avec Linux, C++ et Python requise."
        )
        with patch.object(Config, "GEMINI_USE_GOOGLE_SEARCH", True):
            resolution = researcher.resolve_strategy(
                company="Mistral AI",
                role="Systems Engineer",
                country="France",
                job_description=french_jd,
                requested_strategy="auto",
                language="auto",
            )

        fallback.resolve_strategy.assert_not_called()
        self.assertEqual(resolution.strategy, "targeted_resume")
        self.assertEqual(resolution.company_type, "scaleup")
        self.assertEqual(resolution.origin_country, "FR")
        self.assertEqual(resolution.cultural_standard, "continental")
        # Clear French JD overrides model's 'en' guess.
        self.assertEqual(resolution.resolved_language, "fr")
        self.assertEqual(
            resolution.sources,
            (
                "https://mistral.ai/about",
                "https://docs.mistral.ai",
                "https://mistral.ai/news",
            ),
        )
        self.assertIn("CUDA kernels", resolution.engineering_focus)

    def test_explicit_language_always_overrides_model_guess(self) -> None:
        """Verify explicit language choice cannot be overwritten by Gemini output."""
        fallback = self._make_fallback_stub()
        mock_agent = MagicMock()
        mock_agent.generate_with_search.return_value = (
            json.dumps(
                {
                    "company_type": "multinational",
                    "origin_country": "US",
                    "resolved_language": "en",
                    "cultural_standard": "anglo_saxon",
                    "rationale": "US multinational engineering office.",
                    "company_summary": "Global payments infrastructure firm.",
                    "engineering_focus": "Distributed Ruby/Go/Rust ledger systems.",
                    "sources": [],
                }
            ),
            (),
        )

        researcher = GeminiCompanyResearcher(
            fallback_client=fallback,
            agent_factory=lambda: mock_agent,
        )
        with patch.object(Config, "GEMINI_USE_GOOGLE_SEARCH", True):
            resolution = researcher.resolve_strategy(
                company="Stripe",
                role="Backend Engineer",
                country="Brazil",
                requested_strategy="networking_resume",
                language="pt-br",
            )

        self.assertEqual(resolution.strategy, "networking_resume")
        self.assertEqual(resolution.resolved_language, "pt-br")
        self.assertEqual(resolution.cultural_standard, "anglo_saxon")

    def test_falls_back_to_wikipedia_ddg_on_api_error_or_bad_json(self) -> None:
        """Verify network errors or malformed JSON trigger clean fallback."""
        fallback = self._make_fallback_stub()
        failing_agent = MagicMock()
        failing_agent.generate_with_search.side_effect = RuntimeError("403 quota")

        researcher = GeminiCompanyResearcher(
            fallback_client=fallback,
            agent_factory=lambda: failing_agent,
        )
        with patch.object(Config, "GEMINI_USE_GOOGLE_SEARCH", True):
            res_error = researcher.resolve_strategy(
                company="Thales",
                role="Embedded Engineer",
                country="France",
            )
        self.assertEqual(res_error.rationale, "Fallback Wikipedia/DDG resolution.")

        bad_json_agent = MagicMock()
        bad_json_agent.generate_with_search.return_value = ("not json at all", ())
        researcher_bad = GeminiCompanyResearcher(
            fallback_client=fallback,
            agent_factory=lambda: bad_json_agent,
        )
        with patch.object(Config, "GEMINI_USE_GOOGLE_SEARCH", True):
            res_bad = researcher_bad.resolve_strategy(
                company="Thales",
                role="Embedded Engineer",
                country="France",
            )
        self.assertEqual(res_bad.rationale, "Fallback Wikipedia/DDG resolution.")
        self.assertEqual(fallback.resolve_strategy.call_count, 2)


if __name__ == "__main__":
    unittest.main()
