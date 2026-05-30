"""Google OAuth and service account (domain-wide delegation) authentication."""

import json
from dataclasses import dataclass
from typing import Any

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import credentials as oauth_credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build

from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import AuthType, ProviderType

# Admin SDK + Reports (Workspace)
ADMIN_DIRECTORY_USER_READONLY = "https://www.googleapis.com/auth/admin.directory.user.readonly"
ADMIN_DIRECTORY_GROUP_READONLY = "https://www.googleapis.com/auth/admin.directory.group.readonly"
ADMIN_REPORTS_AUDIT_READONLY = "https://www.googleapis.com/auth/admin.reports.audit.readonly"

# Drive (metadata by default; full read only when content collection is enabled)
DRIVE_METADATA_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"
DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"

WORKSPACE_SCOPES = [
    ADMIN_DIRECTORY_USER_READONLY,
    ADMIN_DIRECTORY_GROUP_READONLY,
    ADMIN_REPORTS_AUDIT_READONLY,
]

READ_ONLY_SCOPES = {
    "admin_directory_user_readonly": ADMIN_DIRECTORY_USER_READONLY,
    "admin_directory_group_readonly": ADMIN_DIRECTORY_GROUP_READONLY,
    "admin_reports_audit_readonly": ADMIN_REPORTS_AUDIT_READONLY,
    "drive_metadata_readonly": DRIVE_METADATA_SCOPE,
    "drive_readonly": DRIVE_READONLY_SCOPE,
}

FORBIDDEN_SCOPE_HINT = (
    "Do not request Gmail, write, delete, or user-management scopes. "
    "Use drive.readonly only when document content must be collected "
    "(set fetch_file_content=true)."
)


@dataclass
class GoogleAuthSession:
    """Authenticated Google API context for Workspace or Drive."""

    creds: Any
    config: dict[str, Any]
    auth_method: str
    provider: ProviderType
    admin_email: str | None = None
    domain: str | None = None
    updated_credentials: dict[str, Any] | None = None


def drive_scopes_for_config(config: dict) -> list[str]:
    """Return Drive scopes; include drive.readonly only when content is required."""
    scopes = [DRIVE_METADATA_SCOPE]
    if config.get("fetch_file_content"):
        scopes.append(DRIVE_READONLY_SCOPE)
    return scopes


def _parse_service_account_json(credentials: dict) -> dict:
    sa_info = credentials["service_account_json"]
    if isinstance(sa_info, str):
        sa_info = json.loads(sa_info)
    return sa_info


def _build_service_account_creds(
    credentials: dict,
    scopes: list[str],
    *,
    subject: str | None,
) -> Any:
    sa_info = _parse_service_account_json(credentials)
    kwargs: dict[str, Any] = {"scopes": scopes}
    if subject:
        kwargs["subject"] = subject
    return service_account.Credentials.from_service_account_info(sa_info, **kwargs)


def _build_oauth_creds(credentials: dict, scopes: list[str]) -> tuple[Any, dict[str, Any] | None]:
    token = credentials.get("access_token", "").strip()
    refresh_token = credentials.get("refresh_token")
    if not token and not refresh_token:
        raise ConnectorFetchError(
            ConnectorError(
                code="MissingAccessToken",
                message="OAuth credentials require access_token or refresh_token",
            )
        )
    creds = oauth_credentials.Credentials(
        token=token or None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=credentials.get("client_id"),
        client_secret=credentials.get("client_secret"),
        scopes=scopes,
    )
    updated: dict[str, Any] | None = None
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except GoogleAuthError as exc:
            raise ConnectorFetchError(
                ConnectorError(
                    code="GoogleOAuthRefreshFailed",
                    message=str(exc),
                    permission_hint=(
                        "Re-authorize the Google OAuth app and update refresh_token in integrations.local.json "
                        "or the Integration Setup page."
                    ),
                )
            ) from exc
        updated = dict(credentials)
        updated["access_token"] = creds.token
        if creds.refresh_token:
            updated["refresh_token"] = creds.refresh_token
    return creds, updated


def authenticate_google(
    credentials: dict,
    config: dict,
    *,
    scopes: list[str],
    provider: ProviderType,
    auth_type: AuthType | None = None,
) -> GoogleAuthSession:
    """
    Authenticate via service account (domain-wide delegation) or OAuth app.

    Service account requires admin_email as the delegated super-admin subject.
    """
    domain = config.get("domain")
    admin_email = credentials.get("admin_email", "").strip() or None

    updated_credentials: dict[str, Any] | None = None
    try:
        if auth_type == AuthType.OAUTH or credentials.get("access_token") or credentials.get("refresh_token"):
            creds, updated_credentials = _build_oauth_creds(credentials, scopes)
            method = "oauth"
            if not admin_email and credentials.get("email"):
                admin_email = credentials["email"].strip()
        else:
            if not admin_email:
                raise ConnectorFetchError(
                    ConnectorError(
                        code="MissingAdminEmail",
                        message="Service account with domain-wide delegation requires admin_email",
                        permission_hint=(
                            "Authorize the service account in Google Admin Console with read-only "
                            "Admin SDK and Reports scopes, then provide a super-admin email for delegation."
                        ),
                    )
                )
            creds = _build_service_account_creds(
                credentials,
                scopes,
                subject=admin_email,
            )
            method = "service_account_dwd"

        return GoogleAuthSession(
            creds=creds,
            config=config,
            auth_method=method,
            provider=provider,
            admin_email=admin_email,
            domain=domain,
            updated_credentials=updated_credentials,
        )
    except ConnectorFetchError:
        raise
    except GoogleAuthError as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code="GoogleAuthError",
                message=str(exc),
                permission_hint=suggest_permission_hint(provider, str(exc)),
            )
        ) from exc
    except Exception as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code=exc.__class__.__name__,
                message=str(exc),
                permission_hint=suggest_permission_hint(provider, str(exc)),
            )
        ) from exc


def build_api_service(session: GoogleAuthSession, service: str, version: str):
    """Build a Google API client for the authenticated session."""
    return build(service, version, credentials=session.creds, cache_discovery=False)
