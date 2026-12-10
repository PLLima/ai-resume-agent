"""
Unit tests for Cloudinary raw PDF uploads, versionless URL normalization, and cleanup.
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from src.utils.cloudinary_client import (
    CloudinaryClient,
    CloudinaryCredentials,
    build_cloudinary_asset_folder,
    build_cloudinary_public_id,
    extract_asset_info_from_url,
    extract_public_id_from_url,
    parse_cloudinary_url,
    sign_cloudinary_params,
    strip_cloudinary_version,
)


class TestCloudinaryClient(unittest.TestCase):
    """Test cases for Cloudinary asset paths, signatures, uploads, and deletions."""

    def test_parse_cloudinary_url_valid_and_invalid(self):
        """Verify CLOUDINARY_URL parsing supports valid URIs and rejects invalid ones."""
        creds = parse_cloudinary_url("cloudinary://mykey:mysecret@mycloud")
        self.assertEqual(
            creds,
            CloudinaryCredentials(
                cloud_name="mycloud",
                api_key="mykey",
                api_secret="mysecret",
            ),
        )
        self.assertIsNone(parse_cloudinary_url(""))
        self.assertIsNone(parse_cloudinary_url("https://example.com"))
        self.assertIsNone(parse_cloudinary_url("cloudinary://onlycloud"))

    def test_public_id_and_version_stripping_follow_spec(self):
        """Verify paths match def-cloudinary-structure.md and strip version numbers."""
        resume_id = build_cloudinary_public_id(
            "output/resumes/pt-br/2026-12-09_22-00-00_swe_acme_france_pt-br_resume.pdf",
            document_type="resume",
            language="pt-br",
        )
        self.assertEqual(
            resume_id,
            "portfolio/resumes/pt-br/2026-12-09_22-00-00_swe_acme_france_pt-br_resume.pdf",
        )

        cl_id = build_cloudinary_public_id(
            "/tmp/2026-12-09_22-00-00_swe_acme_france_fr_cover-letter.pdf",
            document_type="cover_letter",
            language="FR",
        )
        self.assertEqual(
            cl_id,
            "portfolio/cover-letters/fr/2026-12-09_22-00-00_swe_acme_france_fr_cover-letter.pdf",
        )

        versioned = (
            "https://res.cloudinary.com/demo/raw/upload/v1730001234/"
            "portfolio/resumes/en/test_resume.pdf"
        )
        versionless = (
            "https://res.cloudinary.com/demo/raw/upload/"
            "portfolio/resumes/en/test_resume.pdf"
        )
        self.assertEqual(strip_cloudinary_version(versioned), versionless)
        self.assertEqual(strip_cloudinary_version(versionless), versionless)
        self.assertEqual(
            extract_public_id_from_url(versioned),
            "portfolio/resumes/en/test_resume.pdf",
        )
        self.assertEqual(
            extract_public_id_from_url(versionless),
            "portfolio/resumes/en/test_resume.pdf",
        )
        self.assertEqual(
            build_cloudinary_asset_folder("resume", "pt-br"),
            "portfolio/resumes/pt-br",
        )
        self.assertEqual(
            build_cloudinary_asset_folder("cover_letter", "FR"),
            "portfolio/cover-letters/fr",
        )
        self.assertEqual(
            extract_asset_info_from_url(versioned),
            ("raw", "portfolio/resumes/en/test_resume.pdf"),
        )
        legacy_image_pdf = (
            "https://res.cloudinary.com/demo/image/upload/v1730001234/"
            "2026-12-07_19-49-03_generalist-online-resume_none_none_en_resume.pdf"
        )
        self.assertEqual(
            strip_cloudinary_version(legacy_image_pdf),
            "https://res.cloudinary.com/demo/image/upload/"
            "2026-12-07_19-49-03_generalist-online-resume_none_none_en_resume.pdf",
        )
        self.assertEqual(
            extract_asset_info_from_url(legacy_image_pdf),
            (
                "image",
                "2026-12-07_19-49-03_generalist-online-resume_none_none_en_resume",
            ),
        )
        self.assertIsNone(extract_public_id_from_url("output/resumes/en/local.pdf"))

    def test_sign_cloudinary_params_is_deterministic(self):
        """Verify SHA-1 signature sorts parameters alphabetically and ignores empties."""
        sig_a = sign_cloudinary_params(
            {"timestamp": "1700000000", "public_id": "portfolio/resumes/en/a.pdf", "empty": ""},
            "secret123",
        )
        sig_b = sign_cloudinary_params(
            {"public_id": "portfolio/resumes/en/a.pdf", "timestamp": "1700000000"},
            "secret123",
        )
        self.assertEqual(sig_a, sig_b)
        self.assertEqual(len(sig_a), 40)

    def test_upload_document_uses_raw_endpoint_and_strips_version(self) -> None:
        """Verify upload_document posts to /raw/upload and returns a versionless URL."""
        captured: dict[str, object] = {}

        def _handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["method"] = request.method
            return httpx.Response(
                200,
                json={
                    "public_id": "portfolio/resumes/en/sample_resume.pdf",
                    "secure_url": (
                        "https://res.cloudinary.com/demo/raw/upload/v999999999/"
                        "portfolio/resumes/en/sample_resume.pdf"
                    ),
                    "bytes": 42000,
                },
            )

        transport = httpx.MockTransport(_handler)
        creds = CloudinaryCredentials("demo", "key123", "secret456")

        with (
            tempfile.TemporaryDirectory() as tmp_dir,
            httpx.Client(transport=transport) as mock_http,
        ):
            pdf_file = Path(tmp_dir) / "sample_resume.pdf"
            pdf_file.write_bytes(b"%PDF-1.4 mock")

            client = CloudinaryClient(credentials=creds, http_client=mock_http)
            self.assertTrue(client.is_configured())
            result = client.upload_document(
                str(pdf_file), document_type="resume", language="en"
            )

        self.assertEqual(
            captured["url"], "https://api.cloudinary.com/v1_1/demo/raw/upload"
        )
        self.assertEqual(
            result.secure_url,
            "https://res.cloudinary.com/demo/raw/upload/portfolio/resumes/en/sample_resume.pdf",
        )
        self.assertEqual(result.bytes_uploaded, 42000)

    def test_delete_document_by_url_handles_cloudinary_and_local_paths(self):
        """Verify delete_document_by_url destroys Cloudinary URLs and ignores local paths."""
        mock_http = MagicMock(spec=httpx.Client)
        mock_response = MagicMock()
        mock_response.json.return_value = {"result": "ok"}
        mock_http.post.return_value = mock_response

        creds = CloudinaryCredentials("demo", "key123", "secret456")
        client = CloudinaryClient(credentials=creds, http_client=mock_http)

        # Local path must not trigger network calls
        self.assertFalse(client.delete_document_by_url("output/resumes/en/doc.pdf"))
        mock_http.post.assert_not_called()

        # Cloudinary raw URL triggers signed /raw/destroy with invalidate=true
        deleted = client.delete_document_by_url(
            "https://res.cloudinary.com/demo/raw/upload/portfolio/resumes/en/old.pdf"
        )
        self.assertTrue(deleted)
        call_args = mock_http.post.call_args
        self.assertEqual(
            call_args.args[0], "https://api.cloudinary.com/v1_1/demo/raw/destroy"
        )
        self.assertEqual(
            call_args.kwargs["data"]["public_id"],
            "portfolio/resumes/en/old.pdf",
        )
        self.assertEqual(call_args.kwargs["data"]["invalidate"], "true")

        # Legacy Cloudinary image-typed PDF triggers /image/destroy without .pdf extension
        deleted_legacy = client.delete_document_by_url(
            "https://res.cloudinary.com/demo/image/upload/2026-12-07_old_resume.pdf"
        )
        self.assertTrue(deleted_legacy)
        legacy_call = mock_http.post.call_args
        self.assertEqual(
            legacy_call.args[0], "https://api.cloudinary.com/v1_1/demo/image/destroy"
        )
        self.assertEqual(
            legacy_call.kwargs["data"]["public_id"],
            "2026-12-07_old_resume",
        )
        self.assertEqual(legacy_call.kwargs["data"]["invalidate"], "true")

    def test_sync_latex_assets_downloads_and_caches_profile_and_signature_files(
        self,
    ) -> None:
        """
        Verify sync_latex_assets resolves URLs from Cloudinary `portfolio/images/profile`,
        validates JPEG/PDF magic bytes, writes locally, and skips already-cached assets.
        """
        calls: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            calls.append(url)
            if "/resources/by_asset_folder" in url:
                return httpx.Response(
                    200,
                    json={
                        "resources": [
                            {
                                "display_name": "profile-photo-default-light",
                                "public_id": "profile-photo-default-light",
                                "secure_url": (
                                    "https://res.cloudinary.com/demo/image/upload/"
                                    "v100/profile-photo-default-light.jpg"
                                ),
                            },
                            {
                                "display_name": "signature",
                                "public_id": "signature",
                                "secure_url": (
                                    "https://res.cloudinary.com/demo/image/upload/"
                                    "v100/signature.pdf"
                                ),
                            },
                        ]
                    },
                )
            if url.endswith("profile-photo-default-light.jpg"):
                return httpx.Response(200, content=b"\xff\xd8\xff\xe0MOCKJPEG")
            if url.endswith("signature.pdf"):
                return httpx.Response(200, content=b"%PDF-1.4\n%MOCKSIGNATURE\n")
            return httpx.Response(404)

        creds = CloudinaryCredentials("demo", "key123", "secret456")
        with (
            tempfile.TemporaryDirectory() as tmp_dir,
            httpx.Client(transport=httpx.MockTransport(_handler)) as mock_http,
        ):
            client = CloudinaryClient(credentials=creds, http_client=mock_http)
            synced = client.sync_latex_assets(
                tmp_dir, filenames=("ProfilePhoto_light.jpg", "Signature.pdf")
            )
            self.assertIn("ProfilePhoto_light.jpg", synced)
            self.assertIn("Signature.pdf", synced)
            self.assertTrue(
                (Path(tmp_dir) / "ProfilePhoto_light.jpg").read_bytes().startswith(b"\xff\xd8\xff")
            )
            self.assertTrue(
                (Path(tmp_dir) / "Signature.pdf").read_bytes().startswith(b"%PDF-")
            )

            # Second sync skips already-cached files without any HTTP calls
            calls.clear()
            cached = client.sync_latex_assets(
                tmp_dir, filenames=("ProfilePhoto_light.jpg", "Signature.pdf")
            )
            self.assertEqual(set(cached.keys()), {"ProfilePhoto_light.jpg", "Signature.pdf"})
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
