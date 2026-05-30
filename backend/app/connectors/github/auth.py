"""GitHub App authentication via installation access tokens."""

from dataclasses import dataclass, field
from typing import Any

import httpx
from github import Auth, Github, GithubException, GithubIntegration

from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

API_VERSION = "2022-11-28"
API_BASE = "https://api.github.com"

READ_ONLY_PERMISSIONS = [
    "Metadata: Read",
    "Administration: Read",
    "Members: Read",
    "Organization administration: Read",
    "Security events: Read",
    "Dependabot alerts: Read",
    "Secret scanning alerts: Read",
    "Code scanning alerts: Read",
]

FORBIDDEN_PERMISSION_HINT = (
    "Do not grant write permissions (Contents: Write, Administration: Write, "
    "Workflow: Write, or repository push/delete access)."
)


@dataclass
class GitHubAuthSession:
    """Authenticated GitHub App installation context."""

    github: Github
    token: str
    installation_id: int
    app_id: str
    config: dict[str, Any]
    account_login: str
    account_type: str
    organization: str | None = None
    authenticated_at: str = field(default="")


def authenticate_github_app(credentials: dict, config: dict) -> GitHubAuthSession:
    """
    Generate a GitHub App installation access token.

    Requires app_id, installation_id, and private_key. Personal access tokens
    are not used for production evidence collection.
    """
    app_id = str(credentials.get("app_id", "")).strip()
    private_key = (credentials.get("private_key") or "").strip()
    installation_raw = credentials.get("installation_id")

    if not app_id or not private_key or installation_raw is None:
        raise ConnectorFetchError(
            ConnectorError(
                code="MissingGitHubAppCredentials",
                message="GitHub App requires app_id, installation_id, and private_key",
                permission_hint=(
                    "Install a GitHub App with read-only permissions and provide the "
                    "installation ID. Avoid personal access tokens where possible."
                ),
            )
        )

    if "BEGIN" not in private_key:
        raise ConnectorFetchError(
            ConnectorError(
                code="InvalidPrivateKey",
                message="private_key must be a PEM-encoded RSA key",
            )
        )

    installation_id = int(installation_raw)

    try:
        integration = GithubIntegration(app_id, private_key)
        installation_auth = Auth.AppAuth(app_id, private_key).get_installation_auth(installation_id)
        gh = Github(auth=installation_auth)
        installation = integration.get_app_installation(installation_id)
        account = installation.raw_data.get("account", {})
        account_login = account.get("login", "")
        account_type = account.get("type", "")
        org = config.get("organization") or (account_login if account_type == "Organization" else None)

        return GitHubAuthSession(
            github=gh,
            token=installation_auth.token,
            installation_id=installation_id,
            app_id=app_id,
            config=config,
            account_login=account_login,
            account_type=account_type,
            organization=org,
        )
    except GithubException as exc:
        msg = exc.data.get("message", str(exc)) if exc.data else str(exc)
        raise ConnectorFetchError(
            ConnectorError(
                code=str(exc.status),
                message=msg,
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.GITHUB, msg)} {FORBIDDEN_PERMISSION_HINT}"
                ),
            )
        ) from exc


def api_get(token: str, path: str, params: dict | None = None) -> Any:
    response = httpx.get(
        f"{API_BASE}{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        },
        params=params,
        timeout=30.0,
    )
    response.raise_for_status()
    return response.json()


def api_paginate(token: str, path: str, params: dict | None = None) -> list[Any]:
    items: list[Any] = []
    page = 1
    params = dict(params or {})
    while True:
        params["page"] = page
        params.setdefault("per_page", 100)
        response = httpx.get(
            f"{API_BASE}{path}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
            },
            params=params,
            timeout=30.0,
        )
        response.raise_for_status()
        batch = response.json()
        if not batch:
            break
        if isinstance(batch, dict):
            return [batch]
        items.extend(batch)
        if "next" not in response.links:
            break
        page += 1
    return items
