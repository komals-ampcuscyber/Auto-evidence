"""Shared Google API authentication for Workspace and Drive connectors."""

from app.connectors.google_common.auth import (
    DRIVE_METADATA_SCOPE,
    DRIVE_READONLY_SCOPE,
    FORBIDDEN_SCOPE_HINT,
    GoogleAuthSession,
    READ_ONLY_SCOPES,
    WORKSPACE_SCOPES,
    authenticate_google,
    build_api_service,
    drive_scopes_for_config,
)

__all__ = [
    "DRIVE_METADATA_SCOPE",
    "DRIVE_READONLY_SCOPE",
    "FORBIDDEN_SCOPE_HINT",
    "GoogleAuthSession",
    "READ_ONLY_SCOPES",
    "WORKSPACE_SCOPES",
    "authenticate_google",
    "build_api_service",
    "drive_scopes_for_config",
]
