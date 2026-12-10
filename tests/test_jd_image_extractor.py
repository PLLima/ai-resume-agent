"""
Unit tests for local multimodal vision extraction of application context from screenshots
and validated local image file paths.
"""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from src.utils.jd_image_extractor import (
    ExtractedJobPosting,
    JobDescriptionImageExtractor,
    decode_and_validate_image,
    load_and_validate_local_image,
    parse_extraction_response,
)

_TINY_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
_TINY_PNG_B64 = base64.b64encode(_TINY_PNG_BYTES).decode("ascii")
_TINY_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF").decode("ascii")
_TINY_WEBP_B64 = base64.b64encode(b"RIFF\x12\x00\x00\x00WEBP").decode("ascii")


class TestJobDescriptionImageExtractor(unittest.TestCase):
    """Test image validation, local path safety, JSON parsing, and Ollama vision delegation."""

    def test_decode_and_validate_image_accepts_png_jpeg_webp_and_rejects_bad_data(
        self,
    ) -> None:
        """Verify PNG/JPEG/WebP magic bytes and data URL stripping."""
        png_bytes = decode_and_validate_image(f"data:image/png;base64,{_TINY_PNG_B64}")
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertTrue(decode_and_validate_image(_TINY_JPEG_B64).startswith(b"\xff\xd8\xff"))
        self.assertEqual(decode_and_validate_image(_TINY_WEBP_B64)[8:12], b"WEBP")

        with self.assertRaises(ValueError):
            decode_and_validate_image("not-valid-base64!!!")
        with self.assertRaises(ValueError):
            decode_and_validate_image(base64.b64encode(b"plain text file").decode("ascii"))

    def test_load_and_validate_local_image_supports_file_uris_and_blocks_non_images(
        self,
    ) -> None:
        """Verify file:// URIs work for valid images and non-image extensions/bytes are rejected."""
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "recruiter note.png"
            img_path.write_bytes(_TINY_PNG_BYTES)

            fake_png = Path(tmp) / "spoofed.png"
            fake_png.write_text("SECRET_ENV=123", encoding="utf-8")

            secret_env = Path(tmp) / ".env"
            secret_env.write_text("SECRET_ENV=123", encoding="utf-8")

            uri = f"file://{str(img_path).replace(' ', '%20')}"
            self.assertEqual(load_and_validate_local_image(uri), _TINY_PNG_BYTES)
            self.assertEqual(load_and_validate_local_image(str(img_path)), _TINY_PNG_BYTES)

            with self.assertRaises(ValueError):
                load_and_validate_local_image(str(fake_png))
            with self.assertRaises(ValueError):
                load_and_validate_local_image(str(secret_env))

    def test_parse_extraction_response_handles_content_type_and_plain_text_fallback(
        self,
    ) -> None:
        """Verify fenced JSON parsing with content_type and resilient plain-text fallback."""
        fenced = (
            "```json\n"
            '{"content_type": "recruiter_message", '
            '"job_description": "Hiring manager Marc looking for C++ RTOS intern.", '
            '"role": "Embedded Engineer", "company": "Thales", "country": "France"}\n'
            "```"
        )
        self.assertEqual(
            parse_extraction_response(fenced),
            ExtractedJobPosting(
                job_description="Hiring manager Marc looking for C++ RTOS intern.",
                role="Embedded Engineer",
                company="Thales",
                country="France",
                content_type="recruiter_message",
            ),
        )

        plain = parse_extraction_response("Full-stack Python internship in Paris.")
        self.assertEqual(plain.job_description, "Full-stack Python internship in Paris.")
        self.assertEqual(plain.content_type, "job_posting")

    def test_extract_from_inputs_combines_base64_and_local_paths(self) -> None:
        """Verify both uploaded base64 screenshots and local paths flow into vision agent."""
        mock_agent = MagicMock()
        mock_agent.generate.return_value = (
            '{"content_type": "mixed", '
            '"job_description": "Design distributed payment APIs.", '
            '"role": "Backend Intern", "company": "Stripe", "country": "Ireland"}'
        )

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "company_slide.png"
            img_path.write_bytes(_TINY_PNG_BYTES)

            extractor = JobDescriptionImageExtractor(
                agent_factory=lambda: mock_agent, model_name="qwen3.5:9b"
            )
            result = extractor.extract_from_inputs(
                encoded_images=[f"data:image/png;base64,{_TINY_PNG_B64}"],
                local_paths=[str(img_path)],
            )

        self.assertEqual(result.role, "Backend Intern")
        self.assertEqual(result.content_type, "mixed")
        call_kwargs = mock_agent.generate.call_args.kwargs
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(len(call_kwargs["images"]), 2)


if __name__ == "__main__":
    unittest.main()
