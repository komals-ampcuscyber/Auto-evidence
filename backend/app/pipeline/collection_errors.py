"""Classify collection failures and build remediation guidance."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.connectors.connection_errors import suggest_permission_hint
from app.db.models import CollectionStatus, ProviderType

PERMISSION_SIGNALS = (
    "accessdenied",
    "access denied",
    "unauthorized",
    "403",
    "401",
    "forbidden",
    "permission",
    "insufficient",
    "not authorized",
    "consent",
    "invalid_client",
    "invalid_grant",
    "scope",
    "bad credentials",
)

EVIDENCE_DISPLAY_NAMES: dict[str, str] = {
    "cloudtrail_status": "CloudTrail",
    "s3_status": "S3",
    "iam_status": "IAM",
    "config_status": "AWS Config",
    "kms_status": "KMS",
    "backup_status": "AWS Backup",
    "guardduty_status": "GuardDuty",
    "securityhub_status": "Security Hub",
    "ec2_security_groups_status": "EC2 security groups",
    "storage_status": "Azure Storage",
    "entra_status": "Entra ID",
    "defender_status": "Microsoft Defender",
    "monitor_status": "Log Analytics",
    "project_status": "GCP projects",
    "logging_status": "Cloud Logging",
    "github_status": "GitHub",
    "workspace_status": "Google Workspace",
    "drive_status": "Google Drive",
    "jira_status": "Jira",
}

PROVIDER_REMEDIATION: dict[ProviderType, str] = {
    ProviderType.AWS: "Update AWS IAM role permissions",
    ProviderType.AZURE: "Update Azure service principal role assignments",
    ProviderType.GCP: "Grant read-only IAM roles to the GCP service account",
    ProviderType.GITHUB: "Update GitHub App permissions and installation scope",
    ProviderType.GOOGLE_WORKSPACE: "Update domain-wide delegation scopes for the service account",
    ProviderType.GOOGLE_DRIVE: "Update Drive API OAuth or domain-wide delegation scopes",
    ProviderType.JIRA: "Grant read-only Jira API permissions to the integration",
}

DISCONNECTED_REMEDIATION: dict[ProviderType, str] = {
    ProviderType.AWS: "Reconnect the AWS integration and verify the IAM role trust policy",
    ProviderType.AZURE: "Reconnect the Azure integration and verify the service principal credentials",
    ProviderType.GCP: "Reconnect the GCP integration and verify the service account key",
    ProviderType.GITHUB: "Reconnect the GitHub App integration and verify installation access",
    ProviderType.GOOGLE_WORKSPACE: "Reconnect the Google Workspace integration and verify admin consent",
    ProviderType.GOOGLE_DRIVE: "Reconnect the Google Drive integration and verify OAuth or delegation",
    ProviderType.JIRA: "Reconnect the Jira integration and verify API token or OAuth credentials",
}


def is_permission_error(message: str | None) -> bool:
    if not message:
        return False
    msg = message.lower()
    return any(signal in msg for signal in PERMISSION_SIGNALS)


def extract_error_message(payload: dict[str, Any]) -> str:
    """Build a human-readable error message from a failed API payload."""
    if not payload:
        return "Evidence collection failed"

    if isinstance(payload.get("error"), str):
        return payload["error"]

    err = payload.get("error")
    if isinstance(err, dict):
        code = err.get("Code") or err.get("code") or err.get("error_code")
        message = err.get("Message") or err.get("message") or err.get("detail")
        if code and message:
            return f"{code}: {message}"
        if code:
            return str(code)
        if message:
            return str(message)

    if payload.get("error_type"):
        base = str(payload["error_type"])
        if payload.get("error_code"):
            return f"{payload['error_code']}: {base}"
        return base

    if payload.get("status_code"):
        return f"HTTP {payload['status_code']}: {payload.get('error', 'request failed')}"

    return "Evidence collection failed"


def classify_collection(payload: dict[str, Any], error_message: str | None = None) -> CollectionStatus:
    """Return failed or permission_gap based on payload and message."""
    message = error_message or extract_error_message(payload)
    if payload.get("error_type") == "permission_denied" or is_permission_error(message):
        return CollectionStatus.PERMISSION_GAP
    return CollectionStatus.FAILED


def evidence_display_name(evidence_type: str) -> str:
    if evidence_type in EVIDENCE_DISPLAY_NAMES:
        return EVIDENCE_DISPLAY_NAMES[evidence_type]
    if evidence_type.endswith("_status"):
        return evidence_type.replace("_status", "").replace("_", " ").title()
    if "." in evidence_type:
        return evidence_type.split(".")[-1].replace("_", " ").title()
    return evidence_type.replace("_", " ").title()


def build_remediation_action(
    *,
    provider: ProviderType | str | None,
    evidence_type: str | None = None,
    error_message: str | None = None,
    disconnected: bool = False,
) -> str:
    if isinstance(provider, str):
        try:
            provider = ProviderType(provider)
        except ValueError:
            provider = None

    if disconnected and provider:
        return DISCONNECTED_REMEDIATION.get(provider, "Reconnect the provider integration")

    if provider and error_message:
        hint = suggest_permission_hint(provider, error_message)
        if hint:
            return PROVIDER_REMEDIATION.get(provider, hint)

    if provider:
        return PROVIDER_REMEDIATION.get(provider, "Review and update provider integration permissions")

    return "Review integration permissions and retry evidence collection"


def build_permission_gap_reason(evidence_type: str) -> str:
    return f"{evidence_display_name(evidence_type)} permission missing"


def build_disconnected_reason(provider: ProviderType) -> str:
    label = provider.value.replace("_", " ").upper() if provider == ProviderType.AWS else provider.value.replace("_", " ").title()
    if provider == ProviderType.AWS:
        label = "AWS"
    elif provider == ProviderType.GCP:
        label = "GCP"
    return f"{label} provider disconnected"


def collection_error_record(
    *,
    provider: ProviderType,
    evidence_type: str,
    collection_status: CollectionStatus,
    error_message: str | None,
    collected_at: datetime,
) -> dict[str, Any]:
    """Dashboard/API-friendly collection error payload."""
    return {
        "provider": provider.value,
        "evidence_type": evidence_type,
        "collection_status": collection_status.value,
        "error_message": error_message,
        "collected_at": collected_at.isoformat(),
    }
