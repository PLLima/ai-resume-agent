"""
Unit tests for local multimodal vision extraction of job postings from screenshots.
"""

import base64
import unittest
from unittest.mock import MagicMock

from src.utils.jd_image_extractor import (
    ExtractedJobPosting,
    JobDescriptionImageExtractor,
    decode_and_validate_image,
    parse_extraction_response,
)

_TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
).decode("ascii")
_TINY_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF").decode("ascii")
_TINY_WEBP_B64 = base64.b64encode(b"RIFF\x12\x00\x00\x00WEBP").decode("ascii")


class TestJobDescriptionImageExtractor(unittest.TestCase):
    """Test image validation, structured JSON parsing, and Ollama vision delegation."""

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

    def test_parse_extraction_response_handles_fenced_json_and_plain_text_fallback(
        self,
    ) -> None:
        """Verify fenced JSON parsing and resilient fallback to plain text."""
        fenced = (
            "```json\n"
            '{"job_description": "Build real-time C++ systems.", '
            '"role": "Embedded Engineer", "company": "Thales", "country": "France"}\n'
            "```"
        )
        self.assertEqual(
            parse_extraction_response(fenced),
            ExtractedJobPosting(
                job_description="Build real-time C++ systems.",
                role="Embedded Engineer",
                company="Thales",
                country="France",
            ),
        )

        plain = parse_extraction_response("Full-stack Python internship in Paris.")
        self.assertEqual(plain.job_description, "Full-stack Python internship in Paris.")
        self.assertEqual(plain.role, "")

    def test_extract_from_base64_images_invokes_vision_agent_without_thinking(
        self,
    ) -> None:
        """Verify screenshots are decoded and passed to BaseAgent.generate(images=...)."""
        mock_agent = MagicMock()
        mock_agent.generate.return_value = (
            '{"job_description": "Design distributed payment APIs.", '
            '"role": "Backend Intern", "company": "Stripe", "country": "Ireland"}'
        )

        extractor = JobDescriptionImageExtractor(
            agent_factory=lambda: mock_agent, model_name="qwen3.5:9b"
        )
        result = extractor.extract_from_base64_images(
            [f"data:image/png;base64,{_TINY_PNG_B64}"]
        )

        self.assertEqual(result.role, "Backend Intern")
        self.assertEqual(result.company, "Stripe")
        self.assertEqual(result.country, "Ireland")
        self.assertEqual(result.job_description, "Design distributed payment APIs.")
        call_kwargs = mock_agent.generate.call_args.kwargs
        self.assertIs(call_kwargs["think"], False)
        self.assertEqual(len(call_kwargs["images"]), 1)
        self.assertTrue(call_kwargs["images"][0].startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
