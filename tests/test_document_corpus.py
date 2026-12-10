"""
Unit tests for post-web MongoDB document corpus calibration and style exemplar retrieval.
"""

import unittest

from src.utils.company_research import CompanyProfile, StrategyResolution
from src.utils.document_corpus import (
    CorpusQuery,
    HistoricalCorpus,
    build_exemplar_block,
    calibrate_resolution_with_corpus,
    detect_latex_standard,
    extract_latex_body_excerpt,
)

_CONTINENTAL_LATEX = r"""
\documentclass[10pt]{article}
\begin{document}
\includegraphics[width=2.1cm]{ProfilePhoto_light.jpg}
\section{Centres d'intérêt}
Basketball et systèmes embarqués.
\end{document}
"""

_ANGLO_LATEX = r"""
\documentclass[10pt]{article}
\begin{document}
\small
\section{Experience}
Built distributed low-latency trading infrastructure in C++.
\end{document}
"""

_FR_COVER_LETTER_LATEX = r"""
\documentclass[11pt]{article}
\begin{document}
Madame, Monsieur,

Actuellement étudiant en double diplôme ingénieur à CentraleSupélec, je souhaite
rejoindre votre équipe Systèmes Embarqués pour mon stage de césure de six mois.
Mes projets en C++ et Linux temps réel correspondent directement à vos enjeux industriels.

Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées.
\end{document}
"""


class TestDocumentCorpusAdvisor(unittest.TestCase):
    """Test cases for LaTeX standard detection, post-web calibration, and exemplar ranking."""

    def test_detect_latex_standard_and_excerpt_extraction(self) -> None:
        """Verify photo/Interests detection distinguishes Continental vs. Anglo-Saxon LaTeX."""
        self.assertEqual(detect_latex_standard(_CONTINENTAL_LATEX), "continental")
        self.assertEqual(detect_latex_standard(_ANGLO_LATEX), "anglo_saxon")
        self.assertIsNone(detect_latex_standard("plain text"))

        excerpt = extract_latex_body_excerpt(_FR_COVER_LETTER_LATEX, max_chars=240)
        self.assertNotIn("\\documentclass", excerpt)
        self.assertIn("Madame, Monsieur", excerpt)
        self.assertLessEqual(len(excerpt), 250)

    def test_post_web_calibration_refines_unknown_firm_without_overriding_strong_web(
        self,
    ) -> None:
        """Verify historical company precedent calibrates weak web hits, never strong ones."""
        corpus = HistoricalCorpus(
            resumes=(
                {
                    "metadata": {
                        "targetLanguage": "en",
                        "targetCompany": "BoutiqueQuant",
                        "targetCountry": "France",
                        "targetRole": "Quant Dev",
                        "templateUsed": "targeted_resume",
                    },
                    "finalOutput": {"rawLatexCode": _ANGLO_LATEX},
                },
            ),
            cover_letters=(),
        )
        query = CorpusQuery(
            company="BoutiqueQuant",
            role="Quant Engineer",
            country="France",
            job_description="",
            requested_language="auto",
        )

        # Weak web result (unknown company profile, defaulted to FR + Continental)
        weak_resolution = StrategyResolution(
            strategy="targeted_resume",
            cultural_standard="continental",
            resolved_language="fr",
            rationale="Fallback from country.",
            company_profile=CompanyProfile(),
        )
        calibrated = calibrate_resolution_with_corpus(weak_resolution, query, corpus)
        self.assertEqual(calibrated.resolved_language, "en")
        self.assertEqual(calibrated.cultural_standard, "anglo_saxon")
        self.assertIn("Calibrated", calibrated.corpus_precedent)

        # Strong fresh web result + explicit French JD must NOT be overridden by corpus
        strong_resolution = StrategyResolution(
            strategy="targeted_resume",
            cultural_standard="continental",
            resolved_language="fr",
            rationale="French industrial firm.",
            company_profile=CompanyProfile(
                company_type="multinational",
                origin_country="France",
                summary="French aerospace firm.",
            ),
        )
        strong_query = CorpusQuery(
            company="BoutiqueQuant",
            role="Ingénieur",
            country="France",
            job_description=(
                "Nous recherchons un ingénieur stage au sein de notre équipe "
                "pour nos missions de développement."
            ),
            requested_language="auto",
        )
        preserved = calibrate_resolution_with_corpus(
            strong_resolution, strong_query, corpus
        )
        self.assertEqual(preserved.resolved_language, "fr")
        self.assertEqual(preserved.cultural_standard, "continental")
        self.assertIn("Cross-checked", preserved.corpus_precedent)

    def test_build_exemplar_block_ranks_company_and_role_matches_in_target_language(
        self,
    ) -> None:
        """Verify cover letter exemplar chooses matching language and respects budget."""
        en_doc = {
            "metadata": {
                "targetLanguage": "en",
                "targetCompany": "PaymentsCo",
                "targetRole": "Platform Developer",
                "templateUsed": "cover_letter",
            },
            "finalOutput": {
                "rawLatexCode": (
                    "\\documentclass{article}\\begin{document}"
                    "Dear Hiring Team, I am applying for the Platform Developer role "
                    "with proven distributed systems experience across production APIs."
                    "\\end{document}"
                )
            },
        }
        fr_doc = {
            "metadata": {
                "targetLanguage": "fr",
                "targetCompany": "Thales",
                "targetRole": "Ingénieur Systèmes Embarqués",
                "templateUsed": "cover_letter",
            },
            "finalOutput": {"rawLatexCode": _FR_COVER_LETTER_LATEX},
        }
        corpus = HistoricalCorpus(resumes=(), cover_letters=(en_doc, fr_doc))
        query = CorpusQuery(
            company="Thales",
            role="Ingénieur Embarqué",
            country="France",
        )
        exemplar = build_exemplar_block(
            "cover_letter", "fr", query, corpus, max_chars=400
        )
        self.assertIn("Historical Approved Cover Letter Exemplar", exemplar)
        self.assertIn("Language: FR", exemplar)
        self.assertIn("Past Company: Thales", exemplar)
        self.assertIn("Madame, Monsieur", exemplar)
        self.assertNotIn("Dear Hiring Team", exemplar)

    def test_strong_company_resume_consensus_calibrates_standard_and_ignores_cover_letters(
        self,
    ) -> None:
        """
        Verify >= 2 unanimous same-company resumes calibrate standard cleanly, and
        cover letters (which never carry photos/Interests) do not skew CV standard votes.
        """
        bnp_resume = {
            "metadata": {
                "targetLanguage": "fr",
                "targetCompany": "BNP Paribas",
                "targetCountry": "France",
                "targetRole": "Data Scientist H/F",
                "templateUsed": "targeted_resume",
            },
            "finalOutput": {"rawLatexCode": _CONTINENTAL_LATEX},
        }
        bnp_cl = {
            "metadata": {
                "targetLanguage": "fr",
                "targetCompany": "BNP Paribas",
                "targetCountry": "France",
                "targetRole": "Data Scientist H/F",
                "templateUsed": "cover_letter",
            },
            "finalOutput": {"rawLatexCode": _FR_COVER_LETTER_LATEX},
        }
        corpus = HistoricalCorpus(
            resumes=(bnp_resume, bnp_resume),
            cover_letters=(bnp_cl, bnp_cl, bnp_cl, bnp_cl),
        )
        mismatched = StrategyResolution(
            strategy="targeted_resume",
            cultural_standard="anglo_saxon",
            resolved_language="fr",
            rationale="Heuristics guessed Anglo-Saxon.",
            company_profile=CompanyProfile(
                company_type="multinational",
                origin_country="US",
                summary="Multinational bank.",
            ),
        )
        query = CorpusQuery(
            company="BNP Paribas",
            role="Stage - Data Scientist H/F",
            country="France",
            job_description="Nous recherchons un stagiaire Data Scientist.",
        )

        calibrated = calibrate_resolution_with_corpus(mismatched, query, corpus)
        self.assertEqual(calibrated.cultural_standard, "continental")
        self.assertIn("Calibrated (standard->continental)", calibrated.corpus_precedent)
        self.assertIn("std=continental", calibrated.corpus_precedent)
        self.assertIn("2/2 past approved resume(s)", calibrated.rationale)

        # In an explicit Anglo-Saxon market (UK/US), corporate consensus from France
        # must NOT override the strict Anglo-Saxon market rule.
        uk_query = CorpusQuery(
            company="BNP Paribas",
            role="Data Scientist Intern",
            country="UK",
            job_description="We are looking for a data science intern in London.",
        )
        uk_preserved = calibrate_resolution_with_corpus(mismatched, uk_query, corpus)
        self.assertEqual(uk_preserved.cultural_standard, "anglo_saxon")


if __name__ == "__main__":
    unittest.main()
