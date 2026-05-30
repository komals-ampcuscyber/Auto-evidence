"""Refresh Google OAuth tokens before evidence collection."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.connectors.google_common.auth import (
    WORKSPACE_SCOPES,
    GoogleAuthSession,
    authenticate_google,
    drive_scopes_for_config,
)
from app.db.models import AuthType, Integration, ProviderType
from app.services.integration_service import IntegrationService


def _scopes_for_integration(integration: Integration, config: dict) -> list[str]:
    if integration.provider == ProviderType.GOOGLE_DRIVE:
        return drive_scopes_for_config(config)
    return list(WORKSPACE_SCOPES)


def ensure_fresh_google_credentials(
    db: Session,
    integration: Integration,
    credentials: dict,
    config: dict,
) -> dict:
    """Refresh expired Google OAuth tokens and persist updates when possible."""
    if integration.provider not in (ProviderType.GOOGLE_DRIVE, ProviderType.GOOGLE_WORKSPACE):
        return credentials
    if not credentials.get("refresh_token") and not credentials.get("access_token"):
        return credentials

    scopes = _scopes_for_integration(integration, config)
    auth_type = AuthType.OAUTH if credentials.get("access_token") or credentials.get("refresh_token") else None
    session: GoogleAuthSession = authenticate_google(
        credentials,
        config,
        scopes=scopes,
        provider=integration.provider,
        auth_type=auth_type,
    )
    if not session.updated_credentials:
        return credentials
    return IntegrationService(db).persist_credential_updates(integration, session.updated_credentials)
