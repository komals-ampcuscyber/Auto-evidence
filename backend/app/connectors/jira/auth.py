"""Jira authentication via API token or OAuth 2.0."""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from jira import JIRA
from jira.exceptions import JIRAError

from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

READ_ONLY_SCOPES = [
    "Read projects",
    "Read issues",
    "Read workflows",
    "Read users",
    "Read comments",
    "Read attachments (metadata only when enabled)",
]

FORBIDDEN_PERMISSION_HINT = (
    "Do not grant write, delete, administer, manage project/workflow, or create/update permissions."
)


@dataclass
class JiraAuthSession:
    """Authenticated Jira client context."""

    client: JIRA
    server_url: str
    auth_method: str
    config: dict[str, Any]
    account_id: str | None = None
    display_name: str | None = None


def _normalize_server_url(server_url: str) -> str:
    url = server_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConnectorFetchError(
            ConnectorError(code="InvalidServerUrl", message="server_url must be a valid HTTP(S) URL")
        )
    return url


def authenticate_jira(credentials: dict, config: dict) -> JiraAuthSession:
    server_url = _normalize_server_url(credentials["server_url"])

    try:
        if credentials.get("oauth_token"):
            client = JIRA(server=server_url, oauth={"access_token": credentials["oauth_token"]})
            auth_method = "oauth2"
        elif credentials.get("access_token"):
            client = JIRA(server=server_url, oauth={"access_token": credentials["access_token"]})
            auth_method = "oauth2"
        else:
            client = JIRA(
                server=server_url,
                basic_auth=(credentials["email"], credentials["api_token"]),
            )
            auth_method = "api_token"

        myself = client.myself()
        return JiraAuthSession(
            client=client,
            server_url=server_url,
            auth_method=auth_method,
            config=config,
            account_id=myself.get("accountId"),
            display_name=myself.get("displayName"),
        )
    except JIRAError as exc:
        msg = str(exc)
        raise ConnectorFetchError(
            ConnectorError(
                code=str(exc.status_code) if exc.status_code else "JiraAuthFailed",
                message=msg,
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.JIRA, msg)} {FORBIDDEN_PERMISSION_HINT}"
                ),
            )
        ) from exc
    except Exception as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code=exc.__class__.__name__,
                message=str(exc),
                permission_hint=suggest_permission_hint(ProviderType.JIRA, str(exc)),
            )
        ) from exc
