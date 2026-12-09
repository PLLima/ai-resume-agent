"""
Unit tests for GitHub Actions workflow_dispatch portfolio redeploy client.
"""

import json
import unittest

import httpx

from src.utils.github_deploy import GitHubDeployClient


class TestGitHubDeployClient(unittest.TestCase):
    """Test cases for GitHubDeployClient configuration and dispatch behavior."""

    def test_is_configured_validates_required_fields(self) -> None:
        """Verify client reports configured only when token, owner/repo, workflow, ref exist."""
        configured = GitHubDeployClient(
            token="ghp_test",
            repo="PLLima/PLL-Portfolio",
            workflow="deploy.yml",
            ref="main",
        )
        self.assertTrue(configured.is_configured())

        missing_token = GitHubDeployClient(
            token="",
            repo="PLLima/PLL-Portfolio",
            workflow="deploy.yml",
            ref="main",
        )
        self.assertFalse(missing_token.is_configured())

        invalid_repo = GitHubDeployClient(
            token="ghp_test",
            repo="PLL-Portfolio",
            workflow="deploy.yml",
            ref="main",
        )
        self.assertFalse(invalid_repo.is_configured())

    def test_trigger_portfolio_deploy_posts_workflow_dispatch(self) -> None:
        """Verify trigger_portfolio_deploy calls GitHub workflow_dispatch with Bearer auth."""
        captured: dict[str, object] = {}

        def _handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["method"] = request.method
            captured["auth"] = request.headers.get("authorization")
            captured["body"] = json.loads(request.content.decode())
            return httpx.Response(204)

        transport = httpx.MockTransport(_handler)
        with httpx.Client(transport=transport) as mock_http:
            client = GitHubDeployClient(
                token="pat_secret_123",
                repo="PLLima/PLL-Portfolio",
                workflow="deploy.yml",
                ref="main",
                http_client=mock_http,
            )
            triggered = client.trigger_portfolio_deploy()

        self.assertTrue(triggered)
        self.assertEqual(
            captured["url"],
            "https://api.github.com/repos/PLLima/PLL-Portfolio/"
            "actions/workflows/deploy.yml/dispatches",
        )
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["auth"], "Bearer pat_secret_123")
        self.assertEqual(captured["body"], {"ref": "main"})

    def test_trigger_raises_when_unconfigured(self) -> None:
        """Verify unconfigured client fails explicitly if invoked directly."""
        client = GitHubDeployClient(token="", repo="", workflow="", ref="")
        with self.assertRaises(RuntimeError):
            client.trigger_portfolio_deploy()


if __name__ == "__main__":
    unittest.main()
