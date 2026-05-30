"""Map SCF matrix integration sources to fetch capabilities and provider job types."""

from __future__ import annotations

from app.db.models import ProviderType

SCF_FRAMEWORK = "SCF"

# Canonical evidence types used in control_evidence_mapping
CAPABILITY_EVIDENCE_TYPE: dict[str, str] = {
    "iam_identity_posture": "mfa_status",
    "audit_logging": "audit_logging",
    "storage_encryption": "storage_encryption",
    "github_governance": "mfa_status",
    "change_management": "change_ticket",
    "drive_sharing": "data_access_control",
    "drive_policy": "policy_document",
    "data_classification": "data_classification",
    "asset_inventory": "asset_inventory",
    "backup_recovery": "backup_recovery",
    "network_security": "network_security",
    "encryption_keys": "encryption_keys",
    "threat_detection": "threat_detection",
    "policy_compliance": "policy_compliance",
    "workspace_identity": "mfa_status",
    "workspace_audit": "audit_logging",
}

# (capability, provider) -> existing GRACE scheduled job type
CAPABILITY_JOBS: dict[tuple[str, ProviderType], str] = {
    ("iam_identity_posture", ProviderType.AWS): "aws_iam_mfa",
    ("iam_identity_posture", ProviderType.AZURE): "azure_identity_mfa",
    ("iam_identity_posture", ProviderType.GCP): "gcp_iam_review",
    ("audit_logging", ProviderType.AWS): "aws_cloudtrail_logging",
    ("audit_logging", ProviderType.AZURE): "azure_monitor_logs",
    ("audit_logging", ProviderType.GCP): "gcp_audit_logging",
    ("audit_logging", ProviderType.GOOGLE_WORKSPACE): "google_admin_audit_logs",
    ("storage_encryption", ProviderType.AWS): "aws_s3_encryption",
    ("storage_encryption", ProviderType.AZURE): "azure_storage_encryption",
    ("storage_encryption", ProviderType.GCP): "gcp_storage_encryption",
    ("github_governance", ProviderType.GITHUB): "github_mfa_enforcement",
    ("change_management", ProviderType.GITHUB): "github_branch_protection",
    ("change_management", ProviderType.JIRA): "jira_change_approval",
    ("drive_sharing", ProviderType.GOOGLE_DRIVE): "google_drive_file_sharing",
    ("drive_policy", ProviderType.GOOGLE_DRIVE): "google_drive_policy_documents",
    ("data_classification", ProviderType.AWS): "aws_macie_classification",
    ("data_classification", ProviderType.AZURE): "azure_purview_classification",
    ("data_classification", ProviderType.GCP): "gcp_dlp_classification",
    ("asset_inventory", ProviderType.AWS): "aws_config_status",
    ("backup_recovery", ProviderType.AWS): "aws_backup_status",
    ("network_security", ProviderType.AWS): "aws_ec2_security_groups",
    ("encryption_keys", ProviderType.AWS): "aws_kms_keys",
    ("encryption_keys", ProviderType.GCP): "gcp_kms_keys",
    ("threat_detection", ProviderType.AWS): "aws_guardduty_findings",
    ("threat_detection", ProviderType.AZURE): "azure_defender_findings",
    ("threat_detection", ProviderType.GCP): "gcp_security_findings",
    ("policy_compliance", ProviderType.AZURE): "azure_policy_compliance",
    ("workspace_identity", ProviderType.GOOGLE_WORKSPACE): "google_user_mfa",
    ("workspace_audit", ProviderType.GOOGLE_WORKSPACE): "google_admin_audit_logs",
}

# Substrings in matrix "Cloud Integration Source" (lowercase) -> capability
CAPABILITY_PATTERNS: list[tuple[tuple[str, ...], str]] = [
    (("aws iam", "azure entra", "gcp iam", "entra id"), "iam_identity_posture"),
    (("cloudtrail", "azure monitor", "cloud logging", "log analytics"), "audit_logging"),
    (("google workspace admin", "workspace admin audit", "admin audit"), "workspace_audit"),
    (("google workspace", "workspace mdm"), "workspace_identity"),
    (("aws s3", "azure storage", "gcs", "gcp storage"), "storage_encryption"),
    (("github", "gitlab"), "github_governance"),
    (("jira", "service now", "servicenow"), "change_management"),
    (("google drive",), "drive_sharing"),
    (("aws config", "resource manager", "cloud asset inventory", "inventory"), "asset_inventory"),
    (("aws backup", "azure backup", "cloud backup", "snapshot"), "backup_recovery"),
    (("vpc", "security group", "nsg", "firewall", "waf", "network acl"), "network_security"),
    (("aws kms", "key vault", "cloud kms", "encryption key"), "encryption_keys"),
    (("guardduty", "security hub", "defender", "sentinel", "chronicle", "scc", "security center"), "threat_detection"),
    (("azure policy", "policy compliance", "aws config rule"), "policy_compliance"),
    (("codepipeline", "azure devops", "branch protection", "codecommit"), "change_management"),
    (("macie", "purview", "cloud dlp", "sensitive data"), "data_classification"),
    (("cloudwatch", "monitor alert", "log retention"), "audit_logging"),
    (("s3 bucket", "blob storage", "object storage"), "storage_encryption"),
    (("iam policy", "role assignment", "privileged access"), "iam_identity_posture"),
    (("google drive policy", "sharing policy"), "drive_policy"),
]

PROVIDER_SOURCE_KEYWORDS: dict[ProviderType, tuple[str, ...]] = {
    ProviderType.AWS: ("aws ", "amazon ", "cloudtrail", "cloudwatch", "guardduty", "macie", "s3", "iam", "kms", "config", "backup", "vpc", "security group"),
    ProviderType.AZURE: ("azure ", "entra", "microsoft graph", "defender", "sentinel", "key vault", "blob", "monitor", "purview"),
    ProviderType.GCP: ("gcp ", "google cloud", "gcs ", "chronicle", "cloud logging", "cloud kms", "cloud asset", "cloud dlp", "dlp"),
    ProviderType.GITHUB: ("github", "gitlab"),
    ProviderType.GOOGLE_WORKSPACE: ("google workspace", "workspace mdm", "workspace admin"),
    ProviderType.GOOGLE_DRIVE: ("google drive",),
    ProviderType.JIRA: ("jira", "service now", "servicenow"),
}

# Excel column index -> reporting framework name
FRAMEWORK_COLUMNS: dict[int, str] = {
    9: "NIST_800_53",
    10: "NIST_CSF",
    11: "ISO27001",
    12: "ISO27002",
    13: "CIS_CSC",
    14: "SOC2",
    15: "PCI_DSS",
    16: "HIPAA",
    17: "FedRAMP",
    18: "CMMC",
    19: "GDPR",
    20: "CSA_CCM",
}


def is_manual_source(integration_source: str | None) -> bool:
    text = (integration_source or "").strip().lower()
    return not text or text.startswith("n/a") or "document management" in text or "grc platform" in text


def resolve_capabilities(integration_source: str | None) -> list[str]:
    source = (integration_source or "").lower()
    if is_manual_source(integration_source):
        return []
    found: list[str] = []
    for keywords, capability in CAPABILITY_PATTERNS:
        if any(keyword in source for keyword in keywords):
            if capability not in found:
                found.append(capability)
    return found


def provider_mentioned(integration_source: str | None, provider: ProviderType) -> bool:
    source = (integration_source or "").lower()
    return any(keyword in source for keyword in PROVIDER_SOURCE_KEYWORDS.get(provider, ()))


def providers_for_control(integration_source: str | None, capabilities: list[str]) -> list[ProviderType]:
    """Providers from the matrix source text that GRACE can fetch for given capabilities."""
    result: list[ProviderType] = []
    for capability in capabilities:
        for provider in ProviderType:
            if not provider_mentioned(integration_source, provider):
                continue
            if (capability, provider) not in CAPABILITY_JOBS:
                continue
            if provider not in result:
                result.append(provider)
    return result


def job_type_for(capability: str, provider: ProviderType) -> str | None:
    return CAPABILITY_JOBS.get((capability, provider))


def evidence_type_for(capability: str) -> str:
    return CAPABILITY_EVIDENCE_TYPE.get(capability, capability)
