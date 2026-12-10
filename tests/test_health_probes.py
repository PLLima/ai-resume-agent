"""
Unit tests for live and static backend component health probes.
"""

import unittest
from unittest.mock import MagicMock, patch

import httpx

from src.config import Config
from src.utils.cloudinary_client import CloudinaryClient, CloudinaryCredentials
from src.utils.github_deploy import GitHubDeployClient
from src.utils.health_probes import run_health_probes


class TestHealthProbes(unittest.TestCase):
    """Verify real connectivity probes and failure diagnostics without leaking secrets."""

    def test_static_mode_returns_all_components_without_network_calls(self) -> None:
        """Verify live_probe=False reports local/config readiness with zero network I/O."""
        cloudinary = CloudinaryClient(
            credentials=CloudinaryCredentials("demo", "key", "secret")
        )
        github = GitHubDeployClient(
            token="ghp_test", repo="user/repo", workflow="deploy.yml", ref="main"
        )

        results = run_health_probes(
            cloudinary_client=cloudinary,
            github_deploy=github,
            live_probe=False,
        )
        by_id = {item.component_id: item for item in results}
        self.assertEqual(
            list(by_id.keys()),
            [
                "mongodb",
                "gemini",
                "ollama",
                "pdflatex",
                "tesseract",
                "cloudinary",
                "github_deploy",
            ],
        )
        self.assertEqual(by_id["cloudinary"].status, "ok")
        self.assertEqual(by_id["github_deploy"].status, "ok")

    @patch("src.utils.health_probes.is_tesseract_available", return_value=False)
    @patch("src.utils.health_probes.shutil.which", return_value="/usr/bin/pdflatex")
    @patch("src.utils.health_probes.httpx.Client")
    @patch("src.utils.health_probes.genai.Client")
    @patch("src.utils.health_probes.MongoClient")
    def test_live_probe_executes_real_checks_and_reports_exact_failures(
        self,
        mock_mongo_cls: MagicMock,
        mock_genai_cls: MagicMock,
        mock_httpx_cls: MagicMock,
        _mock_which: MagicMock,
        _mock_tess: MagicMock,
    ) -> None:
        """Verify live_probe=True pings MongoDB, Gemini, Ollama, Cloudinary, and GitHub."""
        mock_mongo = MagicMock()
        mock_mongo.admin.command.return_value = {"ok": 1}
        mock_mongo_cls.return_value = mock_mongo

        mock_genai = MagicMock()
        mock_genai.models.get.side_effect = RuntimeError("401 invalid key")
        mock_genai_cls.return_value = mock_genai

        mock_ollama_resp = MagicMock()
        mock_ollama_resp.status_code = 200
        mock_ollama_resp.json.return_value = {"models": [{"name": "other:7b"}]}
        mock_http_ctx = MagicMock()
        mock_http_ctx.__enter__.return_value.get.return_value = mock_ollama_resp
        mock_httpx_cls.return_value = mock_http_ctx

        cloud_http = MagicMock()
        cloud_http.get.return_value = MagicMock(status_code=200)
        cloudinary = CloudinaryClient(
            credentials=CloudinaryCredentials("demo", "key", "secret"),
            http_client=cloud_http,
        )

        gh_http = MagicMock()
        gh_http.get.return_value = MagicMock(status_code=403)
        github = GitHubDeployClient(
            token="ghp_secret_value",
            repo="user/repo",
            workflow="deploy.yml",
            ref="main",
            http_client=gh_http,
        )

        with (
            patch.object(Config, "GEMINI_API_KEY", "secret-gemini-key"),
            patch.object(Config, "REASONER_MODEL", "qwen3.5:4b"),
        ):
            results = run_health_probes(
                cloudinary_client=cloudinary,
                github_deploy=github,
                live_probe=True,
            )

        by_id = {item.component_id: item for item in results}
        self.assertEqual(by_id["mongodb"].status, "ok")
        mock_mongo.admin.command.assert_called_once_with("ping")
        mock_mongo.close.assert_called_once()

        self.assertEqual(by_id["gemini"].status, "error")
        self.assertNotIn("secret-gemini-key", by_id["gemini"].detail)

        self.assertEqual(by_id["ollama"].status, "degraded")
        self.assertIn("qwen3.5:4b", by_id["ollama"].detail)

        self.assertEqual(by_id["pdflatex"].status, "ok")
        self.assertEqual(by_id["tesseract"].status, "degraded")

        self.assertEqual(by_id["cloudinary"].status, "ok")
        self.assertEqual(by_id["github_deploy"].status, "error")
        self.assertIn("HTTP 403", by_id["github_deploy"].detail)
        self.assertNotIn("ghp_secret_value", by_id["github_deploy"].detail)

    def test_cloudinary_and_github_ping_handle_unconfigured_and_errors(self) -> None:
        """Verify ping helpers report clean messages when unconfigured or unreachable."""
        with (
            patch.object(Config, "CLOUDINARY_URL", ""),
            patch.object(Config, "CLOUDINARY_CLOUD_NAME", ""),
            patch.object(Config, "CLOUDINARY_API_KEY", ""),
            patch.object(Config, "CLOUDINARY_API_SECRET", ""),
        ):
            unconfigured_cloud = CloudinaryClient(credentials=None)
            ok, detail = unconfigured_cloud.ping()
            self.assertFalse(ok)
            self.assertIn("not configured", detail)

        failing_http = MagicMock(spec=httpx.Client)
        failing_http.get.side_effect = httpx.ConnectError("offline")
        cloud = CloudinaryClient(
            credentials=CloudinaryCredentials("demo", "key", "secret"),
            http_client=failing_http,
        )
        ok_c, detail_c = cloud.ping()
        self.assertFalse(ok_c)
        self.assertIn("ConnectError", detail_c)

        gh = GitHubDeployClient(
            token="tok",
            repo="org/repo",
            workflow="deploy.yml",
            ref="main",
            http_client=failing_http,
        )
        ok_g, detail_g = gh.ping()
        self.assertFalse(ok_g)
        self.assertIn("ConnectError", detail_g)


if __name__ == "__main__":
    unittest.main()
