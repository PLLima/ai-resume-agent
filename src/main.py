"""
Main CLI orchestration script for generating professional documents.
"""

# pylint: disable=wrong-import-position,import-error

import argparse
import datetime
import os
import sys

# Ensure the root project directory is in the PYTHONPATH so we can import src.* modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agents.coder import CoderAgent
from src.agents.reasoner import ReasonerAgent
from src.api.pipeline_helpers import format_verified_header_block
from src.config import Config
from src.db.client import DatabaseClient
from src.utils.cloudinary_client import CloudinaryClient
from src.utils.data_sanitizer import (
    compact_professional_data_for_llm,
    sanitize_professional_data,
)
from src.utils.github_deploy import GitHubDeployClient
from src.utils.pdf_compiler import PDFCompiler
from src.utils.pii_shield import PIIShield

_DEFAULT_ROLE_BY_STRATEGY: dict[str, str] = {
    "networking_resume": "general-tech-in-person-networking",
    "master_cv": "master-curriculum-vitae",
    "generalist_online_resume": "generalist-software-engineer",
}


def _resolve_job_description(
    target_role: str,
    raw_jd: str | None,
    jd_file: str | None,
) -> str:
    """Resolve full job description text from file/argument or fall back to target_role."""
    jd_text = raw_jd
    if jd_file:
        with open(jd_file, encoding="utf-8") as jd_handle:
            jd_text = jd_handle.read().strip()
    return f"Target Context: {target_role}\n\n{jd_text}" if jd_text else target_role


def _maybe_trigger_portfolio_deploy(strategy: str, pdf_url: str) -> None:
    """Trigger PLL-Portfolio rebuild when a public generalist resume is published."""
    if strategy != "generalist_online_resume" or not pdf_url.startswith("https://"):
        return
    github_deploy = GitHubDeployClient()
    if github_deploy.is_configured() and github_deploy.trigger_portfolio_deploy():
        print("🚀 Triggered PLL-Portfolio GitHub Actions redeploy.")


def main() -> None:
    """
    Orchestrates the resume/cover letter generation pipeline.
    """
    # pylint: disable=too-many-locals,too-many-statements
    print("🚀 Initializing AI Resume & Cover Letter Architect CLI...\n")

    parser = argparse.ArgumentParser(description="AI Resume & Cover Letter Architect")
    parser.add_argument(
        "document_type",
        nargs="?",
        default="resume",
        choices=["resume", "cover_letter"],
        help="The type of document to generate (resume or cover_letter)",
    )
    parser.add_argument(
        "language",
        nargs="?",
        default="en",
        help="The target language code (e.g., en, fr, pt-br)",
    )

    # Target-specific parameters
    parser.add_argument("--role", default=None, help="Target role for the document")
    parser.add_argument("--company", default="unknown-company", help="Target company")
    parser.add_argument("--country", default="unknown-country", help="Target country")
    parser.add_argument(
        "--strategy",
        default="targeted_resume",
        choices=[
            "targeted_resume",
            "networking_resume",
            "master_cv",
            "generalist_online_resume",
            "online_ats",
            "in_person",
            "general",
        ],
        help=(
            "Strategy rules to apply "
            "(targeted_resume, networking_resume, master_cv, generalist_online_resume)"
        ),
    )
    parser.add_argument(
        "--profile-photo",
        choices=["ProfilePhoto.jpg", "ProfilePhoto_light.jpg"],
        default=Config.DEFAULT_PROFILE_PHOTO,
        help="Profile photo asset filename (ProfilePhoto.jpg or ProfilePhoto_light.jpg)",
    )
    parser.add_argument(
        "--job-description",
        default=None,
        help="Full job description text to tailor the document against",
    )
    parser.add_argument(
        "--jd-file",
        default=None,
        help="Path to a UTF-8 text or markdown file containing the job description",
    )
    parser.add_argument(
        "--provider",
        choices=["gemini", "ollama"],
        default=None,
        help="Override LLM provider (defaults to LLM_PROVIDER from .env)",
    )

    args = parser.parse_args()
    active_provider = Config.resolve_provider(args.provider)
    document_type: str = args.document_type
    language: str = args.language
    raw_strategy: str = args.strategy
    company: str = args.company
    country: str = args.country
    profile_photo: str | None = args.profile_photo

    # Normalize strategy name for backwards compatibility
    strategy_mapping: dict[str, str] = {
        "online_ats": "targeted_resume",
        "in_person": "networking_resume",
        "general": "targeted_resume",
    }
    strategy: str = strategy_mapping.get(raw_strategy, raw_strategy)

    role = args.role or _DEFAULT_ROLE_BY_STRATEGY.get(
        strategy, "software-engineer-embedded-linux"
    )

    print(f"📄 Target Document Type: {document_type.replace('_', ' ').title()}")
    print(f"🌍 Target Language: {language.upper()}")
    print(f"👔 Target Role: {role.replace('-', ' ').title()}")
    print(f"🏢 Target Company: {company.title()}")
    print(f"🗺️  Target Country: {country.title()}")
    print(f"🎯 Strategy: {strategy.replace('_', ' ').title()}")
    if profile_photo:
        print(f"🖼️  Profile Photo Asset: {profile_photo}")

    cloudinary_client = CloudinaryClient()
    cleanup_callback = (
        cloudinary_client.delete_document_by_url
        if cloudinary_client.is_configured()
        else None
    )
    db_client = DatabaseClient(cloudinary_cleanup=cleanup_callback)
    professional_data = db_client.get_professional_data()

    if not professional_data:
        print("❌ Error: No professional data found in the database. Cannot proceed.")
        sys.exit(1)

    sanitized_professional_data = sanitize_professional_data(
        professional_data, strategy, target_language=language
    )
    compacted_professional_data = compact_professional_data_for_llm(
        sanitized_professional_data, strategy, document_type=document_type
    )
    verified_header = format_verified_header_block(
        sanitized_professional_data,
        strategy,
        language,
        document_type="cover_letter" if document_type == "cover_letter" else "resume",
    )

    target_role = (
        f"{role.replace('-', ' ').title()} at {company.title()} in {country.title()}"
    )
    job_description = _resolve_job_description(
        target_role, args.job_description, args.jd_file
    )

    reasoner = ReasonerAgent(provider=active_provider)
    coder = CoderAgent(provider=active_provider)
    shared_model = (
        active_provider == "ollama" and reasoner.model_name == coder.model_name
    )
    reasoner_keep_alive: float | str = Config.OLLAMA_KEEP_ALIVE if shared_model else 0

    pii_shield = (
        PIIShield.from_professional_data(sanitized_professional_data)
        if active_provider == "gemini"
        else PIIShield()
    )
    llm_professional_data = pii_shield.mask_data(compacted_professional_data)
    llm_job_description = pii_shield.mask_text(job_description)

    raw_filtered_content = reasoner.analyze_and_filter(
        job_description=llm_job_description,
        professional_data=llm_professional_data,
        strategy=strategy,
        document_type=document_type,
        target_language=language,
        keep_alive=reasoner_keep_alive,
    )

    coder_input = (
        f"{pii_shield.mask_text(verified_header)}\n\n{raw_filtered_content}"
        if verified_header
        else raw_filtered_content
    )
    raw_latex_output = coder.generate_latex(
        filtered_content=coder_input,
        document_type=document_type,
        strategy=strategy,
        profile_photo_filename=profile_photo,
        target_language=language,
        keep_alive=0,
    )

    filtered_content = pii_shield.restore_text(raw_filtered_content)
    latex_output = pii_shield.restore_text(raw_latex_output)

    compiler = PDFCompiler(
        asset_hydrator=(
            (
                lambda names, dest: cloudinary_client.sync_latex_assets(
                    dest, filenames=names
                )
            )
            if cloudinary_client.is_configured()
            else None
        )
    )
    compile_result = compiler.compile_detailed(
        latex_output,
        document_type=document_type,
        language=language,
        role=role,
        company=company,
        country=country,
        strategy=strategy,
    )

    if compile_result.pdf_path:
        print(
            f"\n🎉 Pipeline execution complete! Document saved at: {compile_result.pdf_path}"
        )
        if compile_result.page_overflow:
            print(
                f"⚠️ Page overflow detected: compiled {compile_result.page_count} pages "
                f"for strict 1-page strategy '{strategy}'."
            )

        published_pdf_url = compile_result.pdf_path
        if cloudinary_client.is_configured():
            upload_res = cloudinary_client.upload_document(
                compile_result.pdf_path,
                document_type=document_type,
                language=language,
            )
            published_pdf_url = upload_res.secure_url
            print(f"☁️ Uploaded PDF to Cloudinary: {published_pdf_url}")

        metadata = {
            "professionalId": professional_data.get("_id"),
            "metadata": {
                "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "targetLanguage": language,
                "targetRole": role,
                "targetCompany": company,
                "targetCountry": country,
                "templateUsed": strategy,
            },
            "finalOutput": {
                "latexPromptContext": filtered_content,
                "rawLatexCode": compile_result.sanitized_latex,
                "pdfUrl": published_pdf_url,
            },
        }

        if document_type == "resume":
            inserted_id = db_client.save_resume(metadata)
            print(f"💾 Resume metadata saved to MongoDB with ID: {inserted_id}")
            _maybe_trigger_portfolio_deploy(strategy, published_pdf_url)
        else:
            inserted_id = db_client.save_cover_letter(metadata)
            print(f"💾 Cover Letter metadata saved to MongoDB with ID: {inserted_id}")
    else:
        print("\n⚠️ Pipeline executed, but PDF compilation encountered errors.")


if __name__ == "__main__":
    main()
