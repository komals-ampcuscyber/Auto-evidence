"""Scheduled evidence job type definitions and default frequencies."""

from app.db.models import JobFrequency, ProviderType

# job_type -> (display name, frequency)
AWS_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "aws_iam_mfa": ("AWS IAM MFA", JobFrequency.DAILY),
    "aws_s3_encryption": ("AWS S3 Encryption", JobFrequency.DAILY),
    "aws_cloudtrail_logging": ("AWS CloudTrail Logging", JobFrequency.DAILY),
    "aws_config_status": ("AWS Config Status", JobFrequency.DAILY),
    "aws_backup_status": ("AWS Backup Status", JobFrequency.DAILY),
    "aws_kms_keys": ("AWS KMS Keys", JobFrequency.DAILY),
    "aws_guardduty_findings": ("AWS GuardDuty Findings", JobFrequency.DAILY),
    "aws_security_hub_findings": ("AWS Security Hub Findings", JobFrequency.DAILY),
    "aws_ec2_security_groups": ("AWS EC2 Security Groups", JobFrequency.DAILY),
    "aws_macie_classification": ("AWS Macie Classification", JobFrequency.DAILY),
}

GITHUB_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "github_mfa_enforcement": ("GitHub MFA Enforcement", JobFrequency.DAILY),
    "github_branch_protection": ("GitHub Branch Protection", JobFrequency.DAILY),
    "github_secret_scanning": ("GitHub Secret Scanning", JobFrequency.DAILY),
    "github_dependabot_alerts": ("GitHub Dependabot Alerts", JobFrequency.DAILY),
    "github_code_scanning": ("GitHub Code Scanning", JobFrequency.DAILY),
}

JIRA_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "jira_change_approval": ("Jira Change Approval", JobFrequency.DAILY),
    "jira_remediation_tickets": ("Jira Remediation Tickets", JobFrequency.WEEKLY),
    "jira_incident_tickets": ("Jira Incident Tickets", JobFrequency.DAILY),
    "jira_risk_acceptance_tickets": ("Jira Risk Acceptance Tickets", JobFrequency.WEEKLY),
}

GOOGLE_WORKSPACE_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "google_user_mfa": ("Google User MFA", JobFrequency.DAILY),
    "google_admin_audit_logs": ("Google Admin Audit Logs", JobFrequency.DAILY),
}

AZURE_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "azure_identity_mfa": ("Azure Identity MFA", JobFrequency.DAILY),
    "azure_storage_encryption": ("Azure Storage Encryption", JobFrequency.DAILY),
    "azure_policy_compliance": ("Azure Policy Compliance", JobFrequency.DAILY),
    "azure_defender_findings": ("Azure Defender Findings", JobFrequency.DAILY),
    "azure_monitor_logs": ("Azure Monitor Logs", JobFrequency.DAILY),
    "azure_purview_classification": ("Azure Purview Classification", JobFrequency.DAILY),
}

GCP_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "gcp_iam_review": ("GCP IAM Review", JobFrequency.DAILY),
    "gcp_storage_encryption": ("GCP Storage Encryption", JobFrequency.DAILY),
    "gcp_audit_logging": ("GCP Audit Logging", JobFrequency.DAILY),
    "gcp_security_findings": ("GCP Security Findings", JobFrequency.DAILY),
    "gcp_kms_keys": ("GCP KMS Keys", JobFrequency.DAILY),
    "gcp_dlp_classification": ("GCP DLP Classification", JobFrequency.DAILY),
}

GOOGLE_DRIVE_JOB_TYPES: dict[str, tuple[str, JobFrequency]] = {
    "google_drive_policy_documents": ("Google Drive Policy Documents", JobFrequency.WEEKLY),
    "google_drive_file_sharing": ("Google Drive File Sharing", JobFrequency.DAILY),
}

PROVIDER_JOB_TYPES: dict[ProviderType, dict[str, tuple[str, JobFrequency]]] = {
    ProviderType.AWS: AWS_JOB_TYPES,
    ProviderType.AZURE: AZURE_JOB_TYPES,
    ProviderType.GCP: GCP_JOB_TYPES,
    ProviderType.GITHUB: GITHUB_JOB_TYPES,
    ProviderType.GOOGLE_WORKSPACE: GOOGLE_WORKSPACE_JOB_TYPES,
    ProviderType.GOOGLE_DRIVE: GOOGLE_DRIVE_JOB_TYPES,
    ProviderType.JIRA: JIRA_JOB_TYPES,
}

# Maps job_type to connector resource_type prefixes for filtering
JOB_TYPE_RESOURCE_PREFIXES: dict[str, list[str]] = {
    "aws_iam_mfa": ["aws.iam."],
    "aws_s3_encryption": ["aws.s3."],
    "aws_cloudtrail_logging": ["aws.cloudtrail."],
    "aws_config_status": ["aws.config."],
    "aws_backup_status": ["aws.backup."],
    "aws_kms_keys": ["aws.kms."],
    "aws_guardduty_findings": ["aws.guardduty."],
    "aws_security_hub_findings": ["aws.securityhub."],
    "aws_ec2_security_groups": ["aws.ec2."],
    "aws_macie_classification": ["aws.macie."],
    "github_mfa_enforcement": ["github.organization", "github.organization.admins"],
    "github_branch_protection": ["github.branch_protection", "github.repository"],
    "github_secret_scanning": ["github.secret_scanning", "github.repository"],
    "github_dependabot_alerts": ["github.dependabot", "github.repository"],
    "github_code_scanning": ["github.code_scanning", "github.repository"],
    "jira_change_approval": ["jira.change_issue", "jira.issue_search"],
    "jira_remediation_tickets": ["jira.remediation_issue", "jira.issue_search"],
    "jira_incident_tickets": ["jira.incident_issue", "jira.issue_search"],
    "jira_risk_acceptance_tickets": ["jira.risk_acceptance_issue", "jira.issue_search"],
    "google_user_mfa": [
        "google_workspace.user",
        "google_workspace.groups",
        "google_workspace.two_step_verification",
    ],
    "google_admin_audit_logs": [
        "google_workspace.login_events",
        "google_workspace.admin_audit",
    ],
    "google_drive_policy_documents": ["google_drive.folder"],
    "google_drive_file_sharing": [
        "google_drive.file_permissions",
        "google_drive.public_sharing",
    ],
    "azure_identity_mfa": ["azure.entra.", "azure.resource"],
    "azure_storage_encryption": ["azure.storage.", "azure.keyvault."],
    "azure_policy_compliance": ["azure.policy."],
    "azure_defender_findings": ["azure.defender."],
    "azure_monitor_logs": ["azure.monitor."],
    "azure_purview_classification": ["azure.purview."],
    "gcp_iam_review": ["gcp.iam.", "gcp.project"],
    "gcp_storage_encryption": ["gcp.storage."],
    "gcp_audit_logging": ["gcp.logging."],
    "gcp_security_findings": ["gcp.security."],
    "gcp_kms_keys": ["gcp.kms."],
    "gcp_dlp_classification": ["gcp.dlp."],
}


def job_types_for_provider(provider: ProviderType) -> dict[str, tuple[str, JobFrequency]]:
    return PROVIDER_JOB_TYPES.get(provider, {})


# Maps job_type to SCF control IDs targeted by the job (SCF is source of truth)
JOB_TYPE_CONTROLS: dict[str, list[str]] = {
    "aws_iam_mfa": ["IAC-15"],
    "aws_s3_encryption": ["CRY-01"],
    "aws_cloudtrail_logging": ["MON-01"],
    "aws_config_status": ["MON-03"],
    "aws_backup_status": ["BKP-04"],
    "aws_kms_keys": ["CRY-01"],
    "aws_guardduty_findings": ["VUL-10"],
    "aws_security_hub_findings": ["VUL-11"],
    "aws_ec2_security_groups": ["NET-01"],
    "aws_macie_classification": ["DCH-01"],
    "github_mfa_enforcement": ["IAC-15"],
    "github_branch_protection": ["CHG-02"],
    "github_secret_scanning": ["VUL-06"],
    "github_dependabot_alerts": ["VUL-07"],
    "github_code_scanning": ["VUL-05"],
    "jira_change_approval": ["CHG-01"],
    "jira_remediation_tickets": ["CHG-09"],
    "jira_incident_tickets": ["IR-02"],
    "jira_risk_acceptance_tickets": ["RSK-01"],
    "google_user_mfa": ["IAC-15"],
    "google_admin_audit_logs": ["MON-01"],
    "google_drive_policy_documents": ["POL-03"],
    "google_drive_file_sharing": ["DAC-04"],
    "azure_identity_mfa": ["IAC-15"],
    "azure_storage_encryption": ["CRY-01"],
    "azure_policy_compliance": ["MON-04"],
    "azure_defender_findings": ["VUL-08"],
    "azure_monitor_logs": ["MON-01"],
    "azure_purview_classification": ["DCH-01"],
    "gcp_iam_review": ["IAC-16"],
    "gcp_storage_encryption": ["CRY-01"],
    "gcp_audit_logging": ["MON-01"],
    "gcp_security_findings": ["VUL-09"],
    "gcp_kms_keys": ["CRY-01"],
    "gcp_dlp_classification": ["DCH-01"],
}


def controls_for_job_type(job_type: str | None) -> list[str]:
    if not job_type:
        return []
    return list(JOB_TYPE_CONTROLS.get(job_type, []))
