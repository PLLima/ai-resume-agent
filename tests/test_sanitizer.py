"""
Unit tests for pre-LLM data sanitization, emphasis normalization, LLM payload
compaction, and target-language alphabetical skill/language sorting.
"""

import copy
import unittest

from src.utils.data_sanitizer import (
    compact_professional_data_for_llm,
    normalize_emphasis_markers,
    prune_non_target_languages,
    sanitize_professional_data,
)
from src.utils.skill_sorter import (
    sort_skills,
    sort_spoken_languages,
)


class TestDataSanitizer(unittest.TestCase):
    """Test cases for defense-in-depth professional data sanitization."""

    def setUp(self):
        self.sample_data = {
            "_id": "prof-123",
            "name": "Pedro Lima",
            "contact": {
                "email": "contact@pllima.com",
                "phone": "+33 6 00 00 00 00",
                "website": "https://pllima.com",
                "linkedin": "https://linkedin.com/in/pllima",
                "github": "https://github.com/pllima",
            },
            "location": {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
            "education": [
                {
                    "institution": {"en": "CentraleSupélec"},
                    "country": {"en": "France", "fr": "France", "pt-br": "França"},
                    "location": {
                        "en": "Gif-sur-Yvette, France",
                        "fr": "Gif-sur-Yvette, France",
                        "pt-br": "Gif-sur-Yvette, França",
                    },
                }
            ],
            "experiences": [
                {
                    "company": {"en": "Research Lab"},
                    "location": {
                        "en": "Gif-sur-Yvette, France",
                        "fr": "Gif-sur-Yvette, France",
                        "pt-br": "Gif-sur-Yvette, França",
                    },
                },
                {
                    "company": {"en": "UFRGS Lab"},
                    "location": {
                        "en": "Porto Alegre, Brazil",
                        "pt-br": "Porto Alegre, Brasil",
                    },
                },
            ],
        }

    def test_generalist_online_resume_strips_phone_and_generalizes_locations(self):
        """Verify public strategy removes phone without mutating source data."""
        original_snapshot = copy.deepcopy(self.sample_data)

        sanitized = sanitize_professional_data(
            self.sample_data, "generalist_online_resume"
        )

        # Source object must remain untouched
        self.assertEqual(self.sample_data, original_snapshot)
        self.assertIn("phone", self.sample_data["contact"])

        # Phone must be removed; public channels preserved
        self.assertNotIn("phone", sanitized["contact"])
        self.assertEqual(sanitized["contact"]["email"], "contact@pllima.com")
        self.assertEqual(sanitized["contact"]["website"], "https://pllima.com")
        self.assertEqual(
            sanitized["contact"]["linkedin"], "https://linkedin.com/in/pllima"
        )
        self.assertEqual(sanitized["contact"]["github"], "https://github.com/pllima")

        # Header location remains metropolitan
        self.assertEqual(
            sanitized["location"],
            {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
        )

        # French institution locations are reduced to country level
        self.assertEqual(
            sanitized["education"][0]["location"],
            {"en": "France", "fr": "France", "pt-br": "França"},
        )
        self.assertEqual(
            sanitized["experiences"][0]["location"],
            {"en": "France", "fr": "France", "pt-br": "França"},
        )
        # Non-French locations remain intact
        self.assertEqual(
            sanitized["experiences"][1]["location"],
            {"en": "Porto Alegre, Brazil", "pt-br": "Porto Alegre, Brasil"},
        )

    def test_generalist_online_normalizes_granular_header_commune(self):
        """Verify granular commune in header location is generalized to metropolitan."""
        granular_data = copy.deepcopy(self.sample_data)
        granular_data["location"] = {
            "en": "Gif-sur-Yvette, France",
            "fr": "Gif-sur-Yvette, France",
            "pt-br": "Gif-sur-Yvette, França",
        }

        sanitized = sanitize_professional_data(
            granular_data, "generalist_online_resume"
        )

        self.assertEqual(
            sanitized["location"],
            {
                "en": "Paris Area, France",
                "fr": "Région parisienne, France",
                "pt-br": "Região de Paris, França",
            },
        )

    def test_non_public_strategies_preserve_phone_without_mutating_source(self):
        """Verify private/targeted strategies retain contact phone intact."""
        for strategy in ("master_cv", "targeted_resume", "networking_resume"):
            sanitized = sanitize_professional_data(self.sample_data, strategy)
            self.assertEqual(sanitized["contact"]["phone"], "+33 6 00 00 00 00")
            self.assertIsNot(sanitized, self.sample_data)
            self.assertIsNot(sanitized["contact"], self.sample_data["contact"])

    def test_prune_non_target_languages_retains_only_target_locale_and_schema(self):
        """Verify LocalizedString and LocalizedArray fields prune unused locales safely."""
        payload = copy.deepcopy(self.sample_data)
        payload["experiences"][0]["detailedDescription"] = {
            "en": ["Built embedded Linux pipeline."],
            "fr": ["Conception d'un pipeline Linux embarqué."],
            "pt-br": ["Projetei um pipeline Linux embarcado."],
        }
        payload["education"][0]["highlights"] = {
            "en": [],
            "fr": [],
            "pt-br": [],
        }

        pruned_fr = sanitize_professional_data(
            payload, "generalist_online_resume", target_language="fr"
        )
        self.assertNotIn("phone", pruned_fr["contact"])
        self.assertEqual(pruned_fr["contact"]["email"], "contact@pllima.com")
        self.assertEqual(pruned_fr["location"], {"fr": "Région parisienne, France"})
        self.assertEqual(pruned_fr["education"][0]["location"], {"fr": "France"})
        self.assertEqual(pruned_fr["education"][0]["highlights"], {"fr": []})
        self.assertEqual(
            pruned_fr["experiences"][0]["detailedDescription"],
            {"fr": ["Conception d'un pipeline Linux embarqué."]},
        )
        self.assertEqual(
            pruned_fr["experiences"][1]["location"],
            {"en": "Porto Alegre, Brazil"},
        )

        direct = prune_non_target_languages(
            {
                "title": {"en": "Engineer", "fr": "", "pt-br": "Engenheiro"},
                "metadata": {"ongoing": True, "type": "degree"},
            },
            target_language="pt",
        )
        self.assertEqual(direct["title"], {"pt-br": "Engenheiro"})
        self.assertEqual(direct["metadata"], {"ongoing": True, "type": "degree"})

        fallback = prune_non_target_languages(
            {"title": {"en": "Engineer", "fr": "   "}},
            target_language="fr",
        )
        self.assertEqual(fallback["title"], {"en": "Engineer"})

    def test_normalize_emphasis_markers_converts_db_single_asterisk_bold(self):
        """Verify MongoDB *bold* prose spans normalize idempotently to **bold**."""
        sample = {
            "contact": {"email": "contact@pllima.com", "github": "github.com/PLLima"},
            "education": [
                {
                    "resumeDescription": {
                        "en": (
                            "Grade: *9.808/10.0* (GPA 3.927/4.0). Admitted via "
                            "*(5 to 8 candidates per available spot)*."
                        )
                    }
                }
            ],
            "projects": [
                {
                    "briefDescription": {
                        "en": "Built an *XGBoost* model with **0.18266 Brier Score**."
                    }
                }
            ],
        }
        normalized = normalize_emphasis_markers(sample)
        self.assertEqual(
            normalized["education"][0]["resumeDescription"]["en"],
            "Grade: **9.808/10.0** (GPA 3.927/4.0). Admitted via "
            "**(5 to 8 candidates per available spot)**.",
        )
        self.assertEqual(
            normalized["projects"][0]["briefDescription"]["en"],
            "Built an **XGBoost** model with **0.18266 Brier Score**.",
        )
        self.assertEqual(normalize_emphasis_markers(normalized), normalized)

    def test_compact_professional_data_resolves_skills_and_scopes_one_page_fields(self):
        """Verify LLM payload compaction resolves skill ObjectIds and strips unused bloat."""
        skill_id_cpp = "6a99809a7fc8019f7155bd91"
        skill_id_soft = "6a99809a7fc8019f7155bd92"
        rich = {
            "_id": "prof-1",
            "name": "Pedro Lima",
            "skills": [
                {
                    "_id": skill_id_cpp,
                    "category": "hard_skill",
                    "subCategory": "Languages",
                    "name": {"en": "C++"},
                    "metadata": {"displayOrder": 1},
                },
                {
                    "_id": skill_id_soft,
                    "category": "soft_skill",
                    "subCategory": "Soft Skills",
                    "name": {"en": "Teamwork"},
                },
            ],
            "education": [
                {
                    "_id": "edu-1",
                    "institution": {"en": "CentraleSupélec"},
                    "metadata": {"ongoing": True},
                    "resumeDescription": {"en": "Awarded *BRAFITEC*."},
                    "detailedDescription": {"en": ["Long archival bullet."]},
                },
                {
                    "_id": "edu-old",
                    "institution": {"en": "High School"},
                    "metadata": {"ongoing": False},
                    "resumeDescription": {"en": "Old diploma."},
                },
            ],
            "projects": [
                {
                    "_id": "proj-1",
                    "name": {"en": "3D Engine"},
                    "briefDescription": {"en": "Built in *C++*."},
                    "detailedDescription": {"en": ["Detailed bullet 1."]},
                    "techStackRefs": [skill_id_cpp, skill_id_soft],
                }
            ],
            "achievements": [{"_id": "ach-1", "event": {"en": "Hackathon"}}],
        }
        san = sanitize_professional_data(rich, "networking_resume", target_language="en")
        comp = compact_professional_data_for_llm(san, "networking_resume")

        self.assertNotIn("_id", comp)
        self.assertEqual(comp["skills"], {"Languages": ["C++"], "Soft Skills": ["Teamwork"]})
        self.assertEqual(len(comp["education"]), 1)
        self.assertEqual(comp["education"][0]["institution"], "CentraleSupélec")
        self.assertEqual(comp["education"][0]["resumeDescription"], "Awarded **BRAFITEC**.")
        self.assertNotIn("detailedDescription", comp["education"][0])
        self.assertEqual(comp["projects"][0]["techStackRefs"], ["C++", "Teamwork"])
        self.assertNotIn("detailedDescription", comp["projects"][0])
        self.assertNotIn("achievements", comp)

        comp_targeted = compact_professional_data_for_llm(
            sanitize_professional_data(rich, "targeted_resume", target_language="en"),
            "targeted_resume",
        )
        self.assertEqual(comp_targeted["skills"], {"Languages": ["C++"]})
        self.assertEqual(comp_targeted["projects"][0]["techStackRefs"], ["C++"])
        self.assertIn("detailedDescription", comp_targeted["projects"][0])

    def test_sanitizer_normalizes_about_strips_focus_areas_and_formats_achievements(
        self,
    ) -> None:
        """
        Verify i18n_strings.about *bold* normalizes to **bold**, focusAreas and
        i18n_strings.tagline are stripped, education timeline.startDate is omitted
        even on master_cv, verified URLs survive across tiers/locales, and multi-date
        achievements format strictly as 'YYYY & YYYY'.
        """
        payload = {
            "_id": "prof-42",
            "name": "Pedro Lima",
            "i18n_strings": {
                "tagline": {
                    "en": "*Bridging algorithms and architecture*",
                    "fr": "*Allier résolution algorithmique et architecture*",
                },
                "about": {
                    "en": (
                        "*Computer Engineering and Master of Engineering double degree* "
                        "student experienced in *C++* and *system architecture*."
                    ),
                    "fr": (
                        "Étudiant en *double diplôme* expérimenté en "
                        "*architecture de systèmes*."
                    ),
                },
            },
            "focusAreas": [
                {
                    "_id": "fa-1",
                    "icon": "Cpu",
                    "title": {"en": "Machine Learning", "fr": "Apprentissage automatique"},
                    "description": {"en": "Predictive modeling", "fr": "Modélisation"},
                }
            ],
            "education": [
                {
                    "_id": "edu-cs",
                    "institutionUrl": "https://www.centralesupelec.fr",
                    "institution": {"en": "CentraleSupélec", "fr": "CentraleSupélec"},
                    "timeline": {
                        "startDate": "2025-09",
                        "courseworkEndDate": "2027-06",
                        "endDate": "2028-06",
                    },
                    "metadata": {"ongoing": True},
                    "resumeDescription": {"en": "Awarded *BRAFITEC*.", "fr": "Bourse *BRAFITEC*."},
                    "highlights": {"en": ["Ranked *2nd out of 26*."], "fr": ["Classé *2e/26*."]},
                    "detailedDescription": {"en": ["Track in *AI*."], "fr": ["Parcours *IA*."]},
                }
            ],
            "projects": [
                {
                    "_id": "proj-1",
                    "url": "https://github.com/PLLima/quant",
                    "name": {"en": "Quant Engine", "fr": "Moteur Quant"},
                    "briefDescription": {"en": "Short *C++* summary.", "fr": "Résumé *C++*."},
                    "detailedDescription": {
                        "en": ["Full *C++* detail."],
                        "fr": ["Détail complet *C++*."],
                    },
                }
            ],
            "achievements": [
                {
                    "_id": "ach-kang",
                    "link": "https://cangurudematematicabrasil.com.br",
                    "dateIssued": ["2019-11", "2018-11"],
                    "metadata": {
                        "displayTitle": {"en": "Website Card Title", "fr": "Titre Carte"},
                        "linkText": {"en": "Certificate", "fr": "Certificat"},
                        "showOnWebsite": True,
                    },
                    "event": {"en": "Kangourou Math", "fr": "Kangourou des Mathématiques"},
                    "eventType": {"en": "Olympiad", "fr": "Olympiade"},
                    "awardOrRole": {"en": "Bronze Medal", "fr": "Médaille de bronze"},
                },
                {
                    "_id": "ach-braf",
                    "link": "https://capes.gov.br/brafitec",
                    "dateIssued": ["2025-09"],
                    "event": {"en": "BRAFITEC", "fr": "BRAFITEC"},
                    "eventType": {"en": "Scholarship", "fr": "Bourse"},
                    "awardOrRole": {"en": "2nd/26", "fr": "2e/26"},
                },
            ],
        }

        san_master_fr = sanitize_professional_data(
            payload, "master_cv", target_language="fr"
        )
        self.assertIn(
            "**double diplôme**", san_master_fr["i18n_strings"]["about"]["fr"]
        )
        comp_master_fr = compact_professional_data_for_llm(san_master_fr, "master_cv")

        self.assertNotIn("focusAreas", comp_master_fr)
        self.assertEqual(
            comp_master_fr["i18n_strings"],
            {
                "about": (
                    "Étudiant en **double diplôme** expérimenté en "
                    "**architecture de systèmes**."
                )
            },
        )
        edu_master = comp_master_fr["education"][0]
        self.assertEqual(edu_master["institutionUrl"], "https://www.centralesupelec.fr")
        self.assertNotIn("startDate", edu_master["timeline"])
        self.assertEqual(edu_master["timeline"]["courseworkEndDate"], "2027-06")
        self.assertNotIn("resumeDescription", edu_master)
        self.assertIn("highlights", edu_master)
        self.assertIn("detailedDescription", edu_master)
        self.assertNotIn("briefDescription", comp_master_fr["projects"][0])
        self.assertEqual(
            comp_master_fr["projects"][0]["url"], "https://github.com/PLLima/quant"
        )
        self.assertEqual(len(comp_master_fr["achievements"]), 2)
        self.assertEqual(comp_master_fr["achievements"][0]["event"], "BRAFITEC")
        self.assertEqual(comp_master_fr["achievements"][0]["dateIssued"], "2025-09")
        self.assertEqual(
            comp_master_fr["achievements"][0]["link"], "https://capes.gov.br/brafitec"
        )
        self.assertEqual(
            comp_master_fr["achievements"][1]["event"], "Kangourou des Mathématiques"
        )
        self.assertEqual(comp_master_fr["achievements"][1]["dateIssued"], "2018 & 2019")
        self.assertNotIn("metadata", comp_master_fr["achievements"][1])

        comp_gen_en = compact_professional_data_for_llm(
            sanitize_professional_data(
                payload, "generalist_online_resume", target_language="en"
            ),
            "generalist_online_resume",
        )
        self.assertNotIn("focusAreas", comp_gen_en)
        self.assertNotIn("tagline", comp_gen_en["i18n_strings"])
        self.assertIn(
            "**Computer Engineering and Master of Engineering double degree**",
            comp_gen_en["i18n_strings"]["about"],
        )
        self.assertNotIn("startDate", comp_gen_en["education"][0]["timeline"])
        self.assertEqual(
            comp_gen_en["education"][0]["institutionUrl"],
            "https://www.centralesupelec.fr",
        )
        self.assertEqual(comp_gen_en["achievements"][1]["dateIssued"], "2018 & 2019")


class TestSkillAndLanguageSorting(unittest.TestCase):
    """Test cases for target-language NFKD alphabetical sorting of skills and languages."""

    def setUp(self):
        self.core_competencies = [
            {
                "_id": "skill-rdb",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Relational Databases",
                    "fr": "Bases de données relationnelles",
                    "pt-br": "Bancos de Dados Relacionais",
                },
            },
            {
                "_id": "skill-arch",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Systems Architecture",
                    "fr": "Architecture de systèmes",
                    "pt-br": "Arquitetura de Sistemas",
                },
            },
            {
                "_id": "skill-ml",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Machine Learning",
                    "fr": "Apprentissage automatique",
                    "pt-br": "Aprendizado de Máquina",
                },
            },
            {
                "_id": "skill-la",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Linear Algebra",
                    "fr": "Algèbre linéaire",
                    "pt-br": "Álgebra Linear",
                },
            },
            {
                "_id": "skill-elec",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Digital Electronics",
                    "fr": "Électronique numérique",
                    "pt-br": "Eletrônica Digital",
                },
            },
            {
                "_id": "skill-se",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Software Engineering",
                    "fr": "Génie logiciel",
                    "pt-br": "Engenharia de Software",
                },
            },
            {
                "_id": "skill-da",
                "category": "Hard Skill",
                "subCategory": "Core Competencies",
                "name": {
                    "en": "Data Analysis",
                    "fr": "Analyse de données",
                    "pt-br": "Análise de Dados",
                },
            },
        ]
        self.spoken_languages = [
            {
                "language": {
                    "en": "Portuguese",
                    "fr": "portugais",
                    "pt-br": "Português",
                },
                "level": {"en": "Native", "fr": "Langue maternelle", "pt-br": "Nativo"},
            },
            {
                "language": {
                    "en": "English",
                    "fr": "anglais",
                    "pt-br": "Inglês",
                },
                "level": {"en": "C2", "fr": "C2", "pt-br": "C2"},
            },
            {
                "language": {
                    "en": "French",
                    "fr": "français",
                    "pt-br": "Francês",
                },
                "level": {"en": "C1", "fr": "C1", "pt-br": "C1"},
            },
        ]

    def test_programming_languages_ordering_across_locales(self):
        """Verify C, C#, C++ ordering across EN, FR, and PT-BR."""
        prog_skills = [
            {
                "_id": "lang-cpp",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C++", "fr": "C++", "pt-br": "C++"},
            },
            {
                "_id": "lang-py",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "Python", "fr": "Python", "pt-br": "Python"},
            },
            {
                "_id": "lang-cs",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C#", "fr": "C#", "pt-br": "C#"},
            },
            {
                "_id": "lang-c",
                "category": "Hard Skill",
                "subCategory": "Languages",
                "name": {"en": "C", "fr": "C", "pt-br": "C"},
            },
        ]
        for lang in ("en", "fr", "pt-br"):
            ordered = [s["name"][lang] for s in sort_skills(prog_skills, lang)]
            self.assertEqual(ordered, ["C", "C#", "C++", "Python"])

    def test_spoken_languages_target_language_sorting_and_diacritics(self):
        """Verify spoken languages sort alphabetically in EN, FR, and PT-BR."""
        en_ordered = [
            item["language"]["en"]
            for item in sort_spoken_languages(self.spoken_languages, "en")
        ]
        self.assertEqual(en_ordered, ["English", "French", "Portuguese"])

        fr_ordered = [
            item["language"]["fr"]
            for item in sort_spoken_languages(self.spoken_languages, "fr")
        ]
        self.assertEqual(fr_ordered, ["anglais", "français", "portugais"])

        for pt_code in ("pt-br", "pt"):
            pt_ordered = [
                item["language"]["pt-br"]
                for item in sort_spoken_languages(self.spoken_languages, pt_code)
            ]
            self.assertEqual(pt_ordered, ["Francês", "Inglês", "Português"])

        diacritic_languages = [
            {"language": {"pt-br": "Árabe"}},
            {"language": {"pt-br": "Espanhol"}},
            {"language": {"pt-br": "Alemão"}},
            {"language": {"pt-br": "Francês"}},
        ]
        self.assertEqual(
            [
                item["language"]["pt-br"]
                for item in sort_spoken_languages(diacritic_languages, "pt-br")
            ],
            ["Alemão", "Árabe", "Espanhol", "Francês"],
        )

    def test_core_competencies_target_language_sorting_with_diacritics(self):
        """Verify skills sort by localized name with accent-aware NFKD collation."""
        en_names = [
            s["name"]["en"] for s in sort_skills(self.core_competencies, "en")
        ]
        self.assertEqual(
            en_names,
            [
                "Data Analysis",
                "Digital Electronics",
                "Linear Algebra",
                "Machine Learning",
                "Relational Databases",
                "Software Engineering",
                "Systems Architecture",
            ],
        )

        fr_names = [
            s["name"]["fr"] for s in sort_skills(self.core_competencies, "fr")
        ]
        self.assertEqual(
            fr_names,
            [
                "Algèbre linéaire",
                "Analyse de données",
                "Apprentissage automatique",
                "Architecture de systèmes",
                "Bases de données relationnelles",
                "Électronique numérique",
                "Génie logiciel",
            ],
        )

        pt_names = [
            s["name"]["pt-br"] for s in sort_skills(self.core_competencies, "pt-br")
        ]
        self.assertEqual(
            pt_names,
            [
                "Álgebra Linear",
                "Análise de Dados",
                "Aprendizado de Máquina",
                "Arquitetura de Sistemas",
                "Bancos de Dados Relacionais",
                "Eletrônica Digital",
                "Engenharia de Software",
            ],
        )

        ligature_skills = [
            {"name": {"fr": "Optimisation"}},
            {"name": {"fr": "Œuvre ouverte"}},
            {"name": {"fr": "Objet distribué"}},
        ]
        self.assertEqual(
            [s["name"]["fr"] for s in sort_skills(ligature_skills, "fr")],
            ["Objet distribué", "Œuvre ouverte", "Optimisation"],
        )

    def test_sanitize_sorts_skills_languages_and_tech_stack_refs_in_target_language(
        self,
    ):
        """Verify pre-LLM sanitizer sorts skills, languages, and techStackRefs by locale."""
        soft_skill_a = {
            "_id": "skill-comm",
            "category": "Soft Skill",
            "subCategory": "Interpersonal",
            "name": {
                "en": "Teamwork",
                "fr": "Travail d'équipe",
                "pt-br": "Trabalho em Equipe",
            },
        }
        soft_skill_b = {
            "_id": "skill-lead",
            "category": "Soft Skill",
            "subCategory": "Interpersonal",
            "name": {
                "en": "Analytical Thinking",
                "fr": "Esprit d'analyse",
                "pt-br": "Análise Crítica",
            },
        }
        payload = {
            "_id": "prof-1",
            "contact": {"email": "contact@pllima.com", "phone": "+33 6 00 00 00 00"},
            "skills": [
                soft_skill_a,
                self.core_competencies[0],
                self.core_competencies[1],
                self.core_competencies[2],
                soft_skill_b,
            ],
            "languages": copy.deepcopy(self.spoken_languages),
            "experiences": [
                {
                    "title": {"en": "Engineer"},
                    "techStackRefs": [
                        "skill-comm",
                        "skill-rdb",
                        "skill-arch",
                        "skill-lead",
                        "skill-ml",
                    ],
                }
            ],
            "projects": [
                {
                    "name": {"en": "Platform"},
                    "techStackRefs": ["skill-rdb", "skill-arch", "skill-ml"],
                }
            ],
        }
        original_snapshot = copy.deepcopy(payload)

        sanitized_fr = sanitize_professional_data(
            payload, "master_cv", target_language="fr"
        )
        self.assertEqual(payload, original_snapshot)

        self.assertEqual(
            [s["_id"] for s in sanitized_fr["skills"]],
            ["skill-ml", "skill-arch", "skill-rdb", "skill-lead", "skill-comm"],
        )
        self.assertEqual(
            sanitized_fr["experiences"][0]["techStackRefs"],
            ["skill-ml", "skill-arch", "skill-rdb", "skill-lead", "skill-comm"],
        )
        self.assertEqual(
            sanitized_fr["projects"][0]["techStackRefs"],
            ["skill-ml", "skill-arch", "skill-rdb"],
        )
        self.assertEqual(
            [list(item["language"].keys()) for item in sanitized_fr["languages"]],
            [["fr"], ["fr"], ["fr"]],
        )
        self.assertEqual(
            [item["language"]["fr"] for item in sanitized_fr["languages"]],
            ["anglais", "français", "portugais"],
        )

        sanitized_en = sanitize_professional_data(
            payload, "generalist_online_resume", target_language="en"
        )
        self.assertNotIn("phone", sanitized_en["contact"])
        self.assertEqual(
            sanitized_en["projects"][0]["techStackRefs"],
            ["skill-ml", "skill-rdb", "skill-arch"],
        )
        self.assertEqual(
            [list(item["language"].keys()) for item in sanitized_en["languages"]],
            [["en"], ["en"], ["en"]],
        )
        self.assertEqual(
            [item["language"]["en"] for item in sanitized_en["languages"]],
            ["English", "French", "Portuguese"],
        )


if __name__ == "__main__":
    unittest.main()
