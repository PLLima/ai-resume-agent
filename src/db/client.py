"""
MongoDB Database Client Module
"""

import logging
from collections.abc import Callable
from typing import Any, Literal

from bson.objectid import ObjectId
from pymongo import MongoClient

from src.config import Config

logger = logging.getLogger(__name__)

BASELINE_SINGLETON_TIERS: dict[str, str] = {
    "master_cv": "Master CV",
    "generalist_online_resume": "Generalist Online Resume",
}

_LEGACY_ROLE_TO_TIER: dict[str, str] = {
    legacy_role: tier for tier, legacy_role in BASELINE_SINGLETON_TIERS.items()
}

_APPEND_ONLY_TEMPLATES: frozenset[str] = frozenset(
    {"targeted_resume", "networking_resume", "online_ats", "in_person", "general"}
)


def build_baseline_singleton_filter(
    resume_data: dict[str, Any],
) -> dict[str, Any] | None:
    """
    Constructs a MongoDB deletion filter for baseline singleton resume tiers
    (`master_cv` and `generalist_online_resume`) scoped to `(professionalId, targetLanguage)`.

    Matches both modern `metadata.templateUsed` and legacy `metadata.targetRole`
    values for the active tier. Returns None for append-only application tiers
    (`targeted_resume`, `networking_resume`, etc.) or incomplete scope metadata.
    """
    metadata = resume_data.get("metadata")
    if not isinstance(metadata, dict):
        return None

    template_used = metadata.get("templateUsed")
    target_role = metadata.get("targetRole")

    tier: str | None = None
    if isinstance(template_used, str) and template_used in BASELINE_SINGLETON_TIERS:
        tier = template_used
    elif isinstance(template_used, str) and template_used in _APPEND_ONLY_TEMPLATES:
        return None
    elif isinstance(target_role, str) and target_role in _LEGACY_ROLE_TO_TIER:
        tier = _LEGACY_ROLE_TO_TIER[target_role]

    if tier is None:
        return None

    professional_id = resume_data.get("professionalId")
    target_language = metadata.get("targetLanguage")
    has_valid_language = isinstance(target_language, str) and bool(target_language)
    if professional_id is None or not has_valid_language:
        return None

    return {
        "professionalId": professional_id,
        "metadata.targetLanguage": target_language,
        "$or": [
            {"metadata.templateUsed": tier},
            {"metadata.targetRole": BASELINE_SINGLETON_TIERS[tier]},
        ],
    }


class DatabaseClient:
    """
    Client for interacting with the MongoDB database containing professional data.
    """

    def __init__(
        self,
        client: Any | None = None,
        db: Any | None = None,
        cloudinary_cleanup: Callable[[str], Any] | None = None,
    ):
        if db is not None:
            self.client: Any = client
            self.db: Any = db
        else:
            self.client = (
                client if client is not None else MongoClient(Config.MONGODB_URI)
            )
            self.db = self.client[Config.DB_NAME]
        self.cloudinary_cleanup = cloudinary_cleanup

    def get_professional_data(
        self, professional_id: str | None = None
    ) -> dict[str, Any] | None:
        """
        Fetches professional data from the MongoDB database.
        If professional_id is provided, fetches that specific document.
        Otherwise, fetches the first available professional document.
        """
        print("Fetching data for professional from MongoDB...")
        if professional_id:
            return self.db.professionals.find_one({"_id": ObjectId(professional_id)})
        return self.db.professionals.find_one()

    def _cleanup_superseded_baselines(
        self, singleton_filter: dict[str, Any]
    ) -> int:
        """
        Logs or cleans up superseded baseline PDF URLs and removes prior baseline
        documents matching `singleton_filter` before inserting the replacement.
        """
        superseded_docs = list(
            self.db.resumes.find(singleton_filter, {"finalOutput.pdfUrl": 1})
        )
        for doc in superseded_docs:
            final_output = doc.get("finalOutput") if isinstance(doc, dict) else None
            pdf_url = (
                final_output.get("pdfUrl") if isinstance(final_output, dict) else None
            )
            if not isinstance(pdf_url, str) or not pdf_url:
                continue

            if self.cloudinary_cleanup is not None:
                try:
                    self.cloudinary_cleanup(pdf_url)
                except Exception as exc:  # noqa: BLE001  # pylint: disable=broad-exception-caught
                    logger.warning(
                        "Failed to clean up superseded baseline PDF URL '%s': %s",
                        pdf_url,
                        exc,
                    )
            else:
                logger.info(
                    "Superseding prior baseline resume PDF URL: %s", pdf_url
                )

        delete_result = self.db.resumes.delete_many(singleton_filter)
        return int(getattr(delete_result, "deleted_count", len(superseded_docs)))

    def save_resume(self, resume_data: dict[str, Any]) -> str:
        """
        Saves a generated resume record to the database.

        Enforces strict per-language singleton retention for `master_cv` and
        `generalist_online_resume` (deleting prior records for the same
        `professionalId`, `targetLanguage`, and baseline tier before insertion).
        All other resume tiers (`targeted_resume`, `networking_resume`) remain
        strictly append-only.

        Returns the stringified ObjectId of the inserted document.
        """
        singleton_filter = build_baseline_singleton_filter(resume_data)
        if singleton_filter is not None:
            self._cleanup_superseded_baselines(singleton_filter)

        result = self.db.resumes.insert_one(resume_data)
        return str(result.inserted_id)

    def save_cover_letter(self, cover_letter_data: dict[str, Any]) -> str:
        """
        Saves a generated cover letter record to the database (strictly append-only).
        Returns the stringified ObjectId of the inserted document.
        """
        result = self.db.coverLetters.insert_one(cover_letter_data)
        return str(result.inserted_id)

    def get_historical_documents(
        self,
        collection_name: Literal["resumes", "coverLetters"],
        *,
        professional_id: Any | None = None,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        """
        Fetch projected historical resumes or cover letters ordered newest-first
        for post-web strategy calibration and style-exemplar retrieval.
        """
        collection = (
            self.db.resumes if collection_name == "resumes" else self.db.coverLetters
        )
        query: dict[str, Any] = {}
        if professional_id is not None:
            prof_str = str(professional_id)
            branches: list[dict[str, Any]] = [{"professionalId": prof_str}]
            if ObjectId.is_valid(prof_str):
                branches.append({"professionalId": ObjectId(prof_str)})
            query = {"$or": branches}

        projection = {
            "metadata": 1,
            "finalOutput.rawLatexCode": 1,
            "finalOutput.latexPromptContext": 1,
        }
        docs = list(collection.find(query, projection))
        docs.sort(
            key=lambda doc: str(
                (doc.get("metadata") or {}).get("generatedAt") or ""
            ),
            reverse=True,
        )
        return docs[:limit]
