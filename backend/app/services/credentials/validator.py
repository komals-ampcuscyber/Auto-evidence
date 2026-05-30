"""Provider-specific credential format validation."""

import json
import re
from typing import Any
from urllib.parse import urlparse

from app.db.models import AuthType, ProviderType

UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
AWS_ARN_PATTERN = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@-]+$")
AWS_ACCESS_KEY_PATTERN = re.compile(r"^AKIA[0-9A-Z]{16}$")


class CredentialValidationError(ValueError):
    """Raised when credential format is invalid."""


SENSITIVE_FIELD_NAMES = frozenset(
    {
        "secret_access_key",
        "client_secret",
        "private_key",
        "api_token",
        "oauth_token",
        "token",
        "password",
        "service_account_json",
        "certificate",
        "certificate_password",
    }
)


def validate_credentials(
    provider: ProviderType,
    auth_type: AuthType,
    credentials: dict[str, Any],
) -> dict[str, Any]:
    """Validate credential shape and return a normalized copy (no logging)."""
    if not credentials or not isinstance(credentials, dict):
        raise CredentialValidationError("Credentials must be a non-empty object")

    validators = {
        ProviderType.AWS: _validate_aws,
        ProviderType.AZURE: _validate_azure,
        ProviderType.GCP: _validate_gcp,
        ProviderType.GITHUB: _validate_github,
        ProviderType.GOOGLE_WORKSPACE: _validate_google_workspace,
        ProviderType.GOOGLE_DRIVE: _validate_google_drive,
        ProviderType.JIRA: _validate_jira,
    }
    validator = validators.get(provider)
    if not validator:
        raise CredentialValidationError(f"Unsupported provider: {provider}")

    return validator(auth_type, credentials)


def _require_fields(credentials: dict, fields: list[str]) -> None:
    missing = [f for f in fields if not _non_empty(credentials.get(f))]
    if missing:
        raise CredentialValidationError(f"Missing required credential fields: {', '.join(missing)}")


def _non_empty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def _parse_json_field(value: Any, field_name: str) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise CredentialValidationError(f"{field_name} must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise CredentialValidationError(f"{field_name} must be a JSON object")
        return parsed
    raise CredentialValidationError(f"{field_name} must be a JSON object or string")


def _validate_service_account_json(value: Any) -> dict:
    sa = _parse_json_field(value, "service_account_json")
    required = {"type", "project_id", "private_key", "client_email"}
    missing = required - set(sa.keys())
    if missing:
        raise CredentialValidationError(
            f"service_account_json missing fields: {', '.join(sorted(missing))}"
        )
    if sa.get("type") != "service_account":
        raise CredentialValidationError("service_account_json type must be 'service_account'")
    return sa


def _validate_aws(auth_type: AuthType, credentials: dict) -> dict:
    normalized = dict(credentials)
    if auth_type == AuthType.IAM_ROLE:
        _require_fields(normalized, ["role_arn", "external_id"])
        role_arn = normalized["role_arn"].strip()
        if not AWS_ARN_PATTERN.match(role_arn):
            raise CredentialValidationError("role_arn must be a valid IAM role ARN")
        normalized["role_arn"] = role_arn
        external_id = str(normalized["external_id"]).strip()
        if not external_id:
            raise CredentialValidationError("external_id is required for cross-account IAM role access")
        normalized["external_id"] = external_id
        return normalized

    _require_fields(normalized, ["access_key_id", "secret_access_key"])
    access_key = normalized["access_key_id"].strip()
    if not AWS_ACCESS_KEY_PATTERN.match(access_key):
        raise CredentialValidationError("access_key_id format is invalid")
    normalized["access_key_id"] = access_key
    normalized["secret_access_key"] = normalized["secret_access_key"].strip()
    return normalized


def _validate_azure(auth_type: AuthType, credentials: dict) -> dict:
    normalized = dict(credentials)
    _require_fields(normalized, ["tenant_id", "client_id"])
    tenant_id = normalized["tenant_id"].strip()
    client_id = normalized["client_id"].strip()
    if not UUID_PATTERN.match(tenant_id):
        raise CredentialValidationError("tenant_id must be a valid UUID")
    if not UUID_PATTERN.match(client_id):
        raise CredentialValidationError("client_id must be a valid UUID")
    normalized["tenant_id"] = tenant_id
    normalized["client_id"] = client_id

    has_secret = _non_empty(normalized.get("client_secret"))
    has_cert = _non_empty(normalized.get("certificate"))
    if auth_type == AuthType.CERTIFICATE or has_cert:
        if not has_cert:
            raise CredentialValidationError("certificate is required for certificate auth")
        normalized["certificate"] = normalized["certificate"].strip()
        return normalized

    if not has_secret:
        raise CredentialValidationError("client_secret or certificate is required")
    normalized["client_secret"] = normalized["client_secret"].strip()
    return normalized


def _validate_gcp(auth_type: AuthType, credentials: dict) -> dict:
    normalized = dict(credentials)
    if auth_type == AuthType.WORKLOAD_IDENTITY:
        _require_fields(normalized, ["project_id", "pool_id", "provider_id", "service_account_email"])
        return normalized

    _require_fields(normalized, ["service_account_json"])
    sa = _validate_service_account_json(normalized["service_account_json"])
    normalized["service_account_json"] = sa
    return normalized


def _validate_github(auth_type: AuthType, credentials: dict) -> dict:
    normalized = dict(credentials)
    if auth_type == AuthType.GITHUB_APP:
        _require_fields(normalized, ["app_id", "installation_id", "private_key"])
        normalized["app_id"] = str(normalized["app_id"]).strip()
        normalized["installation_id"] = str(normalized["installation_id"]).strip()
        key = normalized["private_key"].strip()
        if "BEGIN" not in key:
            raise CredentialValidationError("private_key must be a PEM-encoded RSA key")
        normalized["private_key"] = key
        return normalized

    _require_fields(normalized, ["token"])
    normalized["token"] = normalized["token"].strip()
    if len(normalized["token"]) < 20:
        raise CredentialValidationError("token format is invalid")
    return normalized


def _validate_google_workspace(auth_type: AuthType, credentials: dict) -> dict:
    if auth_type == AuthType.OAUTH:
        normalized = dict(credentials)
        _require_fields(normalized, ["access_token"])
        normalized["access_token"] = normalized["access_token"].strip()
        if refresh := normalized.get("refresh_token"):
            normalized["refresh_token"] = str(refresh).strip()
        if email := normalized.get("email"):
            normalized["email"] = str(email).strip()
        return normalized

    normalized = dict(credentials)
    _require_fields(normalized, ["service_account_json", "admin_email"])
    sa = _validate_service_account_json(normalized["service_account_json"])
    normalized["service_account_json"] = sa
    email = normalized["admin_email"].strip()
    if "@" not in email:
        raise CredentialValidationError("admin_email must be a valid email address")
    normalized["admin_email"] = email
    return normalized


def _validate_google_drive(auth_type: AuthType, credentials: dict) -> dict:
    if auth_type == AuthType.OAUTH:
        normalized = dict(credentials)
        _require_fields(normalized, ["access_token"])
        normalized["access_token"] = normalized["access_token"].strip()
        if refresh := normalized.get("refresh_token"):
            normalized["refresh_token"] = str(refresh).strip()
        return normalized
    return _validate_google_workspace(AuthType.SERVICE_ACCOUNT, credentials)


def _validate_jira(auth_type: AuthType, credentials: dict) -> dict:
    normalized = dict(credentials)
    _require_fields(normalized, ["server_url"])
    url = normalized["server_url"].strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CredentialValidationError("server_url must be a valid HTTP(S) URL")
    normalized["server_url"] = url

    if auth_type == AuthType.OAUTH:
        token = normalized.get("oauth_token") or normalized.get("access_token")
        if not token:
            raise CredentialValidationError("oauth_token or access_token is required for OAuth")
        normalized["oauth_token"] = str(token).strip()
        return normalized

    _require_fields(normalized, ["email", "api_token"])
    normalized["email"] = normalized["email"].strip()
    normalized["api_token"] = normalized["api_token"].strip()
    return normalized
