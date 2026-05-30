"""Shared helpers for recording failed API calls as evidence collection errors."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from botocore.exceptions import ClientError

from app.connectors.base import RawFetchResult, make_raw_result
from app.db.models import ProviderType
from app.pipeline.collection_errors import extract_error_message, is_permission_error

# fetch_label -> canonical evidence_type used when an API call fails
FETCH_EVIDENCE_TYPES: dict[tuple[str, str], str] = {
    ("aws", "cloudtrail"): "cloudtrail_status",
    ("aws", "s3"): "s3_status",
    ("aws", "iam"): "iam_status",
    ("aws", "config"): "config_status",
    ("aws", "kms"): "kms_status",
    ("aws", "backup"): "backup_status",
    ("aws", "guardduty"): "guardduty_status",
    ("aws", "securityhub"): "securityhub_status",
    ("aws", "ec2_security_groups"): "ec2_security_groups_status",
    ("aws", "macie"): "macie_status",
    ("azure", "purview"): "purview_status",
    ("gcp", "dlp"): "dlp_status",
    ("azure", "storage"): "storage_status",
    ("azure", "entra"): "entra_status",
    ("azure", "defender"): "defender_status",
    ("azure", "monitor"): "monitor_status",
    ("gcp", "project"): "project_status",
    ("gcp", "storage"): "storage_status",
    ("gcp", "logging"): "logging_status",
    ("gcp", "iam"): "iam_status",
    ("gcp", "kms"): "kms_status",
    ("gcp", "security"): "security_status",
    ("gcp", "compute"): "compute_status",
    ("github", "organization"): "github_status",
    ("github", "branch_protection"): "github_status",
    ("github", "repository"): "github_status",
    ("google_workspace", "users"): "workspace_status",
    ("google_workspace", "groups"): "workspace_status",
    ("google_workspace", "two_step_verification"): "workspace_status",
    ("google_workspace", "login_events"): "workspace_status",
    ("google_workspace", "admin_audit"): "workspace_status",
    ("google_drive", "permissions"): "drive_status",
    ("google_drive", "public_sharing"): "drive_status",
    ("google_drive", "policy_folder"): "drive_status",
    ("jira", "changes"): "jira_status",
    ("jira", "incidents"): "jira_status",
    ("jira", "remediation"): "jira_status",
}


AWS_JOB_LABELS: dict[str, str] = {
    "aws_cloudtrail_logging": "cloudtrail",
    "aws_s3_encryption": "s3",
    "aws_iam_mfa": "iam",
    "aws_config_status": "config",
    "aws_kms_keys": "kms",
    "aws_backup_status": "backup",
    "aws_guardduty_findings": "guardduty",
    "aws_security_hub_findings": "securityhub",
    "aws_ec2_security_groups": "ec2_security_groups",
    "aws_macie_classification": "macie",
}


def normalize_fetch_label(provider: ProviderType, label: str) -> str:
    if provider == ProviderType.AWS:
        return AWS_JOB_LABELS.get(label, label)
    return label


def resolve_evidence_type(provider: ProviderType, fetch_label: str) -> str:
    label = normalize_fetch_label(provider, fetch_label)
    key = (provider.value, label)
    if key in FETCH_EVIDENCE_TYPES:
        return FETCH_EVIDENCE_TYPES[key]
    return f"{fetch_label}_status"


def make_collection_error_result(
    *,
    provider: ProviderType,
    fetch_label: str,
    api_source: str,
    error_message: str,
    error_payload: dict[str, Any] | None = None,
    fetched_at: datetime | None = None,
) -> RawFetchResult:
    """Record a failed API call as structured collection-error evidence."""
    evidence_type = resolve_evidence_type(provider, fetch_label)
    permission_denied = is_permission_error(error_message)
    payload: dict[str, Any] = {
        "error": error_message,
        "error_type": "permission_denied" if permission_denied else "api_error",
    }
    if error_payload:
        payload.update(error_payload)

    return make_raw_result(
        api_source=api_source,
        resource_type=evidence_type,
        resource_id="collection_error",
        raw_response=payload,
        fetched_at=fetched_at or datetime.utcnow(),
    )


def aws_safe_fetch(
    label: str,
    fn: Callable[[], list[RawFetchResult]],
) -> list[RawFetchResult]:
    fetch_label = normalize_fetch_label(ProviderType.AWS, label)
    try:
        return fn()
    except ClientError as exc:
        err = exc.response.get("Error", {})
        code = err.get("Code", "ClientError")
        message = err.get("Message", str(exc))
        error_message = f"{code}: {message}"
        return [
            make_collection_error_result(
                provider=ProviderType.AWS,
                fetch_label=fetch_label,
                api_source=f"aws.{fetch_label}",
                error_message=error_message,
                error_payload={"error_code": code, "aws_error": err},
            )
        ]


def http_safe_fetch(
    provider: ProviderType,
    label: str,
    fn: Callable[[], list[RawFetchResult]],
) -> list[RawFetchResult]:
    import httpx

    try:
        return fn()
    except httpx.HTTPStatusError as exc:
        error_message = extract_error_message(
            {"error": exc.response.text, "status_code": exc.response.status_code}
        )
        return [
            make_collection_error_result(
                provider=provider,
                fetch_label=label,
                api_source=f"{provider.value}.{label}",
                error_message=error_message,
                error_payload={"status_code": exc.response.status_code, "body": exc.response.text},
            )
        ]
    except Exception as exc:
        return [
            make_collection_error_result(
                provider=provider,
                fetch_label=label,
                api_source=f"{provider.value}.{label}",
                error_message=str(exc),
                error_payload={"exception": exc.__class__.__name__},
            )
        ]


def generic_safe_fetch(
    provider: ProviderType,
    label: str,
    fn: Callable[[], list[RawFetchResult]],
) -> list[RawFetchResult]:
    try:
        return fn()
    except Exception as exc:
        return [
            make_collection_error_result(
                provider=provider,
                fetch_label=label,
                api_source=f"{provider.value}.{label}",
                error_message=str(exc),
                error_payload={"exception": exc.__class__.__name__},
            )
        ]


def github_safe_fetch(
    label: str,
    fn: Callable[[], list[RawFetchResult]],
) -> list[RawFetchResult]:
    from github import GithubException
    import httpx

    try:
        return fn()
    except GithubException as exc:
        error_message = str(exc.data if exc.data else exc)
        if exc.status:
            error_message = f"HTTP {exc.status}: {error_message}"
        return [
            make_collection_error_result(
                provider=ProviderType.GITHUB,
                fetch_label=label,
                api_source=f"github.{label}",
                error_message=error_message,
                error_payload={"status": exc.status, "github_error": exc.data},
            )
        ]
    except httpx.HTTPError as exc:
        return [
            make_collection_error_result(
                provider=ProviderType.GITHUB,
                fetch_label=label,
                api_source=f"github.{label}",
                error_message=str(exc),
                error_payload={"exception": exc.__class__.__name__},
            )
        ]


def jira_safe_fetch(
    label: str,
    fn: Callable[[], list[RawFetchResult]],
) -> list[RawFetchResult]:
    from jira.exceptions import JIRAError

    try:
        return fn()
    except JIRAError as exc:
        error_message = str(exc)
        if exc.status_code:
            error_message = f"HTTP {exc.status_code}: {error_message}"
        return [
            make_collection_error_result(
                provider=ProviderType.JIRA,
                fetch_label=label,
                api_source=f"jira.{label}",
                error_message=error_message,
                error_payload={"status_code": exc.status_code},
            )
        ]
