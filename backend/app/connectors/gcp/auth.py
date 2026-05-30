"""GCP service account authentication."""

import json
from dataclasses import dataclass
from typing import Any

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

READ_ONLY_SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"

READ_ONLY_ROLES = [
    "Viewer",
    "Security Reviewer",
    "Logging Viewer",
    "IAM Security Reviewer",
    "Cloud Asset Viewer",
]

FORBIDDEN_ROLE_HINT = (
    "Do not assign Owner, Editor, Project IAM Admin, Service Account Admin, "
    "Security Admin, or any write/delete permissions."
)


@dataclass
class GCPAuthSession:
    """Authenticated GCP service account context."""

    credentials: Any
    project_id: str
    config: dict[str, Any]
    organization_id: str | None = None


def _parse_service_account(credentials: dict) -> dict:
    sa_info = credentials["service_account_json"]
    if isinstance(sa_info, str):
        sa_info = json.loads(sa_info)
    return sa_info


def authenticate_gcp(credentials: dict, config: dict) -> GCPAuthSession:
    try:
        sa_info = _parse_service_account(credentials)
        creds = service_account.Credentials.from_service_account_info(
            sa_info,
            scopes=[READ_ONLY_SCOPE],
        )
        creds.refresh(Request())
        project_id = config.get("project_id") or sa_info.get("project_id")
        if not project_id:
            raise ConnectorFetchError(
                ConnectorError(
                    code="MissingProjectId",
                    message="project_id is required in config or service account JSON",
                )
            )
        return GCPAuthSession(
            credentials=creds,
            project_id=project_id,
            config=config,
            organization_id=config.get("organization_id"),
        )
    except ConnectorFetchError:
        raise
    except GoogleAuthError as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code="AuthenticationFailed",
                message=str(exc),
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.GCP, str(exc))} {FORBIDDEN_ROLE_HINT}"
                ),
            )
        ) from exc
    except Exception as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code=exc.__class__.__name__,
                message=str(exc),
                permission_hint=suggest_permission_hint(ProviderType.GCP, str(exc)),
            )
        ) from exc


def get_access_token(session: GCPAuthSession) -> str:
    if not session.credentials.valid:
        session.credentials.refresh(Request())
    return session.credentials.token
