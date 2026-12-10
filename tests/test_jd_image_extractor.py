"""
Unit tests for hybrid screenshot/image extraction (Cloud Gemini Vision vs. Local
Tesseract OCR) and local image path validation.
"""

import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from src.utils.jd_image_extractor import (
    ExtractedJobPosting,
    JobDescriptionImageExtractor,
    decode_and_validate_image,
    extract_text_with_tesseract,
    load_and_validate_local_image,
    parse_extraction_response,
)


def _build_valid_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


_VALID_PNG_BYTES = _build_valid_png_bytes()
_VALID_PNG_B64 = base64.b64encode(_VALID_PNG_BYTES).decode("ascii")
_TINY_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF").decode("ascii")
_TINY_WEBP_B64 = base64.b64encode(b"RIFF\x12\x00\x00\x00WEBP").decode("ascii")


class TestJobDescriptionImageExtractor(unittest.TestCase):
    """Test image validation, local path safety, Gemini Vision, and Tesseract OCR."""

    def test_decode_and_validate_image_accepts_png_jpeg_webp_and_rejects_bad_data(
        self,
    ) -> None:
        """Verify PNG/JPEG/WebP magic bytes and data URL stripping."""
        png_bytes = decode_and_validate_image(f"data:image/png;base64,{_VALID_PNG_B64}")
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        self.assertTrue(
            decode_and_validate_image(_TINY_JPEG_B64).startswith(b"\xff\xd8\xff")
        )
        self.assertEqual(decode_and_validate_image(_TINY_WEBP_B64)[8:12], b"WEBP")

        with self.assertRaises(ValueError):
            decode_and_validate_image("not-valid-base64!!!")
        with self.assertRaises(ValueError):
            decode_and_validate_image(
                base64.b64encode(b"plain text file").decode("ascii")
            )

    def test_load_and_validate_local_image_supports_file_uris_and_blocks_non_images(
        self,
    ) -> None:
        """Verify file:// URIs work for valid images and non-image extensions/bytes are rejected."""
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "recruiter note.png"
            img_path.write_bytes(_VALID_PNG_BYTES)

            fake_png = Path(tmp) / "spoofed.png"
            fake_png.write_text("SECRET_ENV=123", encoding="utf-8")

            secret_env = Path(tmp) / ".env"
            secret_env.write_text("SECRET_ENV=123", encoding="utf-8")

            uri = f"file://{str(img_path).replace(' ', '%20')}"
            self.assertEqual(load_and_validate_local_image(uri), _VALID_PNG_BYTES)
            self.assertEqual(
                load_and_validate_local_image(str(img_path)), _VALID_PNG_BYTES
            )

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

    def test_gemini_provider_routes_base64_and_local_paths_to_vision_agent(
        self,
    ) -> None:
        """Verify Gemini mode routes screenshots to native Gemini Vision."""
        mock_agent = MagicMock()
        mock_agent.generate.return_value = (
            '{"content_type": "mixed", '
            '"job_description": "Design distributed payment APIs.", '
            '"role": "Backend Intern", "company": "Stripe", "country": "Ireland"}'
        )

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "company_slide.png"
            img_path.write_bytes(_VALID_PNG_BYTES)

            extractor = JobDescriptionImageExtractor(
                agent_factory=lambda: mock_agent, model_name="gemini-4-hydrogen"
            )
            result = extractor.extract_from_inputs(
                encoded_images=[f"data:image/png;base64,{_VALID_PNG_B64}"],
                local_paths=[str(img_path)],
                provider="gemini",
            )

        self.assertEqual(result.role, "Backend Intern")
        self.assertEqual(result.content_type, "mixed")
        call_kwargs = mock_agent.generate.call_args.kwargs
        self.assertEqual(call_kwargs["model_name"], "gemini-4-hydrogen")
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(len(call_kwargs["images"]), 2)

    @patch("src.utils.jd_image_extractor.pytesseract.image_to_string")
    @patch("src.utils.jd_image_extractor.pytesseract.get_languages")
    @patch("src.utils.jd_image_extractor.is_tesseract_available", return_value=True)
    def test_ollama_provider_routes_strictly_to_local_tesseract_ocr(
        self,
        _mock_available: MagicMock,
        mock_langs: MagicMock,
        mock_ocr: MagicMock,
    ) -> None:
        """Verify Ollama mode uses Tesseract OCR and never invokes an LLM vision model."""
        mock_langs.return_value = ["eng", "fra", "osd"]
        mock_ocr.side_effect = ["Embedded Systems Intern", "C++, Linux, RTOS"]
        mock_agent_factory = MagicMock()

        extractor = JobDescriptionImageExtractor(agent_factory=mock_agent_factory)
        result = extractor.extract_from_inputs(
            encoded_images=[_VALID_PNG_B64, _VALID_PNG_B64],
            provider="ollama",
        )

        mock_agent_factory.assert_not_called()
        self.assertEqual(
            result.job_description,
            "Embedded Systems Intern\n\n---\n\nC++, Linux, RTOS",
        )
        self.assertEqual(mock_ocr.call_args_list[0].kwargs["lang"], "eng+fra")

    @patch("src.utils.jd_image_extractor.is_tesseract_available", return_value=False)
    def test_missing_tesseract_raises_clear_install_instructions(
        self, _mock_available: MagicMock
    ) -> None:
        """Verify missing tesseract binary yields an actionable install error."""
        with self.assertRaises(ValueError) as ctx:
            extract_text_with_tesseract([_VALID_PNG_BYTES])
        self.assertIn("sudo apt install -y tesseract-ocr", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
