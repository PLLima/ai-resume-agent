"""
GitHub Actions workflow_dispatch client for triggering PLL-Portfolio rebuilds
whenever a new public `generalist_online_resume` PDF is published.
"""

import logging

import httpx

from src.config import Config

logger = logging.getLogger(__name__)


class GitHubDeployClient:
    """Minimal, strongly-typed GitHub Actions workflow_dispatch trigger client."""

    def __init__(
        self,
        *,
        token: str | None = None,
        repo: str | None = None,
        workflow: str | None = None,
        ref: str | None = None,
        timeout: float = Config.GITHUB_API_TIMEOUT,
        http_client: httpx.Client | None = None,
    ):
        self.token = (token if token is not None else Config.GITHUB_DEPLOY_TOKEN).strip()
        self.repo = (repo if repo is not None else Config.GITHUB_PORTFOLIO_REPO).strip()
        self.workflow = (
            workflow if workflow is not None else Config.GITHUB_PORTFOLIO_WORKFLOW
        ).strip()
        self.ref = (ref if ref is not None else Config.GITHUB_PORTFOLIO_REF).strip()
        self.timeout = timeout
        self._http_client = http_client

    def is_configured(self) -> bool:
        """Return True when token, owner/repo, workflow filename, and ref are all set."""
        return all((self.token, self.repo, self.workflow, self.ref)) and "/" in self.repo

    def trigger_portfolio_deploy(self) -> bool:
        """
        Fire a `workflow_dispatch` request to rebuild and redeploy PLL-Portfolio.
        Returns True when GitHub responds with HTTP 204 No Content.
        """
        if not self.is_configured():
            raise RuntimeError(
                "GitHub deploy client is not configured. Set GITHUB_DEPLOY_TOKEN, "
                "GITHUB_PORTFOLIO_REPO, and GITHUB_PORTFOLIO_WORKFLOW in .env."
            )

        endpoint = (
            f"https://api.github.com/repos/{self.repo}/actions/workflows/"
            f"{self.workflow}/dispatches"
        )
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        payload = {"ref": self.ref}

        if self._http_client is not None:
            response = self._http_client.post(endpoint, headers=headers, json=payload)
        else:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(endpoint, headers=headers, json=payload)

        response.raise_for_status()
        logger.info(
            "Triggered GitHub Actions workflow '%s' on %s (ref=%s).",
            self.workflow,
            self.repo,
            self.ref,
        )
        return response.status_code == 204
