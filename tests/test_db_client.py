"""
Unit tests for MongoDB persistence and baseline singleton retention rules.
"""

import copy
import unittest
from types import SimpleNamespace
from typing import Any

from src.db.client import DatabaseClient, build_baseline_singleton_filter


def _get_dotted_value(document: dict[str, Any], path: str) -> Any:
    current: Any = document
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _matches_filter(document: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches_filter(document, branch) for branch in expected):
                return False
        else:
            if _get_dotted_value(document, key) != expected:
                return False
    return True


class _InMemoryCollection:
    """Minimal MongoDB-compatible in-memory collection for unit testing."""

    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self._counter = 0

    def insert_one(self, doc: dict[str, Any]) -> SimpleNamespace:
        """Inserts a deep-copied document and returns an object with inserted_id."""
        self._counter += 1
        stored = copy.deepcopy(doc)
        stored.setdefault("_id", f"doc-{self._counter}")
        self.docs.append(stored)
        return SimpleNamespace(inserted_id=stored["_id"])

    def find(
        self, query: dict[str, Any], projection: dict[str, int] | None = None
    ) -> list[dict[str, Any]]:
        """Finds all documents matching query, applying optional field projection."""
        matched = [
            copy.deepcopy(doc) for doc in self.docs if _matches_filter(doc, query)
        ]
        if not projection:
            return matched
        projected: list[dict[str, Any]] = []
        for doc in matched:
            item: dict[str, Any] = {"_id": doc.get("_id")}
            for field, include in projection.items():
                if not include:
                    continue
                if "." in field:
                    top_key, sub_key = field.split(".", 1)
                    nested_val = _get_dotted_value(doc, field)
                    if nested_val is not None:
                        item.setdefault(top_key, {})[sub_key] = nested_val
                elif field in doc:
                    item[field] = doc[field]
            projected.append(item)
        return projected

    def find_one(self, query: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Returns the first document matching query, or None if no match exists."""
        for doc in self.docs:
            if query is None or _matches_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def delete_many(self, query: dict[str, Any]) -> SimpleNamespace:
        """Deletes all documents matching query and returns the deleted_count."""
        kept: list[dict[str, Any]] = []
        deleted_count = 0
        for doc in self.docs:
            if _matches_filter(doc, query):
                deleted_count += 1
            else:
                kept.append(doc)
        self.docs = kept
        return SimpleNamespace(deleted_count=deleted_count)


class _InMemoryDatabase:
    """In-memory stand-in for a PyMongo database instance."""

    def __init__(self) -> None:
        self.professionals = _InMemoryCollection()
        self.resumes = _InMemoryCollection()
        self.coverLetters = _InMemoryCollection()  # pylint: disable=invalid-name


def _make_resume(
    *,
    professional_id: str = "prof-1",
    target_language: str = "en",
    template_used: str | None = "master_cv",
    target_role: str = "master-curriculum-vitae",
    pdf_url: str = "https://cdn.example/doc.pdf",
) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "targetLanguage": target_language,
        "targetRole": target_role,
        "targetCompany": "portfolio",
        "targetCountry": "france",
    }
    if template_used is not None:
        metadata["templateUsed"] = template_used
    return {
        "professionalId": professional_id,
        "metadata": metadata,
        "finalOutput": {"pdfUrl": pdf_url},
    }


class TestBaselineSingletonRetention(unittest.TestCase):
    """Test cases for MongoDB baseline singleton retention vs. append-only tiers."""

    def setUp(self) -> None:
        self.fake_db = _InMemoryDatabase()
        self.db_client = DatabaseClient(db=self.fake_db)

    def test_build_baseline_singleton_filter_shape(self) -> None:
        """Verify filter matches modern templateUsed and legacy targetRole per tier."""
        master_filter = build_baseline_singleton_filter(
            _make_resume(
                professional_id="prof-42",
                target_language="fr",
                template_used="master_cv",
            )
        )
        self.assertEqual(
            master_filter,
            {
                "professionalId": "prof-42",
                "metadata.targetLanguage": "fr",
                "$or": [
                    {"metadata.templateUsed": "master_cv"},
                    {"metadata.targetRole": "Master CV"},
                ],
            },
        )

        generalist_filter = build_baseline_singleton_filter(
            _make_resume(
                professional_id="prof-42",
                target_language="pt-br",
                template_used="generalist_online_resume",
                target_role="generalist-software-engineer",
            )
        )
        self.assertEqual(
            generalist_filter,
            {
                "professionalId": "prof-42",
                "metadata.targetLanguage": "pt-br",
                "$or": [
                    {"metadata.templateUsed": "generalist_online_resume"},
                    {"metadata.targetRole": "Generalist Online Resume"},
                ],
            },
        )

        # Append-only tiers return None
        for append_only_template in ("targeted_resume", "networking_resume"):
            self.assertIsNone(
                build_baseline_singleton_filter(
                    _make_resume(
                        template_used=append_only_template,
                        target_role="software-engineer",
                    )
                )
            )

        # Missing professionalId or language returns None
        incomplete = _make_resume(template_used="master_cv")
        incomplete["professionalId"] = None
        self.assertIsNone(build_baseline_singleton_filter(incomplete))

    def test_master_cv_singleton_replacement_per_language(self) -> None:
        """Verify strictly 1 master_cv is retained per language (en, fr, pt-br)."""
        for lang in ("en", "fr", "pt-br"):
            self.db_client.save_resume(
                _make_resume(
                    target_language=lang,
                    template_used="master_cv",
                    pdf_url=f"https://cdn.example/master-{lang}-v1.pdf",
                )
            )
        self.assertEqual(len(self.fake_db.resumes.docs), 3)

        # Replace only French Master CV
        new_fr_id = self.db_client.save_resume(
            _make_resume(
                target_language="fr",
                template_used="master_cv",
                pdf_url="https://cdn.example/master-fr-v2.pdf",
            )
        )

        self.assertEqual(len(self.fake_db.resumes.docs), 3)
        by_lang = {
            doc["metadata"]["targetLanguage"]: doc
            for doc in self.fake_db.resumes.docs
        }
        self.assertEqual(set(by_lang.keys()), {"en", "fr", "pt-br"})
        self.assertEqual(by_lang["fr"]["_id"], new_fr_id)
        self.assertEqual(
            by_lang["fr"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/master-fr-v2.pdf",
        )
        self.assertEqual(
            by_lang["en"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/master-en-v1.pdf",
        )
        self.assertEqual(
            by_lang["pt-br"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/master-pt-br-v1.pdf",
        )

    def test_generalist_online_singleton_replacement_preserves_master_cv(self) -> None:
        """Verify 1 Master CV and 1 Generalist Online Resume coexist per language."""
        for lang in ("en", "fr", "pt-br"):
            self.db_client.save_resume(
                _make_resume(
                    target_language=lang,
                    template_used="master_cv",
                    pdf_url=f"https://cdn.example/master-{lang}-v1.pdf",
                )
            )
            self.db_client.save_resume(
                _make_resume(
                    target_language=lang,
                    template_used="generalist_online_resume",
                    target_role="generalist-software-engineer",
                    pdf_url=f"https://cdn.example/generalist-{lang}-v1.pdf",
                )
            )
        self.assertEqual(len(self.fake_db.resumes.docs), 6)

        # Replace PT-BR Generalist Online Resume
        self.db_client.save_resume(
            _make_resume(
                target_language="pt-br",
                template_used="generalist_online_resume",
                target_role="generalist-software-engineer",
                pdf_url="https://cdn.example/generalist-pt-br-v2.pdf",
            )
        )

        self.assertEqual(len(self.fake_db.resumes.docs), 6)
        pt_docs = [
            doc
            for doc in self.fake_db.resumes.docs
            if doc["metadata"]["targetLanguage"] == "pt-br"
        ]
        self.assertEqual(len(pt_docs), 2)
        by_template = {doc["metadata"]["templateUsed"]: doc for doc in pt_docs}
        self.assertEqual(
            by_template["master_cv"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/master-pt-br-v1.pdf",
        )
        self.assertEqual(
            by_template["generalist_online_resume"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/generalist-pt-br-v2.pdf",
        )

    def test_replaces_legacy_target_role_documents_for_matching_tier_only(self) -> None:
        """Verify legacy targetRole records are superseded only for their matching tier."""
        self.fake_db.resumes.insert_one(
            _make_resume(
                target_language="en",
                template_used="legacy_v1",
                target_role="Master CV",
                pdf_url="https://cdn.example/legacy-master-en.pdf",
            )
        )
        self.fake_db.resumes.insert_one(
            _make_resume(
                target_language="en",
                template_used=None,
                target_role="Generalist Online Resume",
                pdf_url="https://cdn.example/legacy-generalist-en.pdf",
            )
        )

        # Insert modern master_cv -> deletes only legacy Master CV
        self.db_client.save_resume(
            _make_resume(
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/new-master-en.pdf",
            )
        )
        urls_after_master = [
            doc["finalOutput"]["pdfUrl"] for doc in self.fake_db.resumes.docs
        ]
        self.assertEqual(
            urls_after_master,
            [
                "https://cdn.example/legacy-generalist-en.pdf",
                "https://cdn.example/new-master-en.pdf",
            ],
        )

        # Insert modern generalist_online_resume -> deletes only legacy Generalist
        self.db_client.save_resume(
            _make_resume(
                target_language="en",
                template_used="generalist_online_resume",
                target_role="generalist-software-engineer",
                pdf_url="https://cdn.example/new-generalist-en.pdf",
            )
        )
        urls_after_generalist = [
            doc["finalOutput"]["pdfUrl"] for doc in self.fake_db.resumes.docs
        ]
        self.assertEqual(
            urls_after_generalist,
            [
                "https://cdn.example/new-master-en.pdf",
                "https://cdn.example/new-generalist-en.pdf",
            ],
        )

    def test_singleton_is_scoped_by_professional_id(self) -> None:
        """Verify replacing a baseline for one professional never deletes another's."""
        self.db_client.save_resume(
            _make_resume(
                professional_id="prof-1",
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/prof1-v1.pdf",
            )
        )
        self.db_client.save_resume(
            _make_resume(
                professional_id="prof-2",
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/prof2-v1.pdf",
            )
        )
        self.db_client.save_resume(
            _make_resume(
                professional_id="prof-1",
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/prof1-v2.pdf",
            )
        )

        self.assertEqual(len(self.fake_db.resumes.docs), 2)
        by_prof = {doc["professionalId"]: doc for doc in self.fake_db.resumes.docs}
        self.assertEqual(
            by_prof["prof-1"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/prof1-v2.pdf",
        )
        self.assertEqual(
            by_prof["prof-2"]["finalOutput"]["pdfUrl"],
            "https://cdn.example/prof2-v1.pdf",
        )

    def test_targeted_networking_and_cover_letter_remain_append_only(self) -> None:
        """Verify targeted_resume, networking_resume, and cover_letter never delete history."""
        self.db_client.save_resume(
            _make_resume(
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/master-en.pdf",
            )
        )

        # Multiple targeted resumes in the same language
        for idx in range(3):
            self.db_client.save_resume(
                _make_resume(
                    target_language="en",
                    template_used="targeted_resume",
                    target_role="software-engineer",
                    pdf_url=f"https://cdn.example/targeted-{idx}.pdf",
                )
            )

        # Multiple networking resumes in the same language
        for idx in range(2):
            self.db_client.save_resume(
                _make_resume(
                    target_language="en",
                    template_used="networking_resume",
                    target_role="general-tech-in-person-networking",
                    pdf_url=f"https://cdn.example/networking-{idx}.pdf",
                )
            )

        # 1 master_cv + 3 targeted_resume + 2 networking_resume = 6 documents
        self.assertEqual(len(self.fake_db.resumes.docs), 6)

        # Multiple cover letters remain strictly append-only
        for idx in range(2):
            self.db_client.save_cover_letter(
                _make_resume(
                    target_language="en",
                    template_used="cover_letter",
                    target_role="software-engineer",
                    pdf_url=f"https://cdn.example/cover-{idx}.pdf",
                )
            )
        self.assertEqual(len(self.fake_db.coverLetters.docs), 2)

    def test_superseded_url_logging_and_cleanup_resilience(self) -> None:
        """Verify superseded PDF URLs are logged and cleanup failures never break saves."""
        self.db_client.save_resume(
            _make_resume(
                target_language="en",
                template_used="master_cv",
                pdf_url="https://cdn.example/master-v1.pdf",
            )
        )

        with self.assertLogs("src.db.client", level="INFO") as log_ctx:
            self.db_client.save_resume(
                _make_resume(
                    target_language="en",
                    template_used="master_cv",
                    pdf_url="https://cdn.example/master-v2.pdf",
                )
            )
        self.assertTrue(
            any("https://cdn.example/master-v1.pdf" in msg for msg in log_ctx.output)
        )

        # Now inject a failing Cloudinary cleanup callback; save must still succeed
        cleaned_urls: list[str] = []

        def failing_cleanup(url: str) -> None:
            cleaned_urls.append(url)
            raise RuntimeError("Cloudinary API unavailable")

        client_with_cleanup = DatabaseClient(
            db=self.fake_db, cloudinary_cleanup=failing_cleanup
        )
        with self.assertLogs("src.db.client", level="WARNING") as warn_ctx:
            new_id = client_with_cleanup.save_resume(
                _make_resume(
                    target_language="en",
                    template_used="master_cv",
                    pdf_url="https://cdn.example/master-v3.pdf",
                )
            )

        self.assertEqual(cleaned_urls, ["https://cdn.example/master-v2.pdf"])
        self.assertTrue(
            any("Cloudinary API unavailable" in msg for msg in warn_ctx.output)
        )
        self.assertEqual(len(self.fake_db.resumes.docs), 1)
        self.assertEqual(self.fake_db.resumes.docs[0]["_id"], new_id)
        self.assertEqual(
            self.fake_db.resumes.docs[0]["finalOutput"]["pdfUrl"],
            "https://cdn.example/master-v3.pdf",
        )

    def test_get_historical_documents_returns_newest_first_projected_records(
        self,
    ) -> None:
        """Verify historical corpus query projects LaTeX + metadata newest-first."""
        self.db_client.save_cover_letter(
            {
                "professionalId": "prof-1",
                "metadata": {
                    "generatedAt": "2026-01-10T10:00:00Z",
                    "targetLanguage": "fr",
                    "targetCompany": "OlderCorp",
                },
                "finalOutput": {"rawLatexCode": "\\documentclass{article}old"},
            }
        )
        self.db_client.save_cover_letter(
            {
                "professionalId": "prof-1",
                "metadata": {
                    "generatedAt": "2026-06-15T10:00:00Z",
                    "targetLanguage": "fr",
                    "targetCompany": "NewerCorp",
                },
                "finalOutput": {"rawLatexCode": "\\documentclass{article}new"},
            }
        )

        docs = self.db_client.get_historical_documents(
            "coverLetters", professional_id="prof-1"
        )
        self.assertEqual(len(docs), 2)
        self.assertEqual(docs[0]["metadata"]["targetCompany"], "NewerCorp")
        self.assertIn("rawLatexCode", docs[0]["finalOutput"])


if __name__ == "__main__":
    unittest.main()
