"""GRACE standard name mappings from provider-specific raw evidence types."""

from collections.abc import Callable

from app.db.models import CollectionStatus, EvidenceRaw
from app.pipeline.normalization.types import GraceNormalizedItem

# raw evidence_type -> (control_key, grace_evidence_type, grace_resource_type)
STANDARD_TYPE_MAP: dict[str, tuple[str, str, str]] = {
    # AWS
    "aws.iam.user": ("access_management", "iam_user", "iam_user"),
    "aws.iam.role": ("access_management", "iam_role", "iam_role"),
    "aws.iam.policy": ("access_management", "iam_policy", "iam_policy"),
    "aws.iam.mfa_devices": ("mfa_enforcement", "iam_mfa_device", "iam_user"),
    "aws.iam.password_policy": ("password_policy", "iam_password_policy", "aws_account"),
    "aws.s3.bucket": ("encryption_at_rest", "s3_bucket_encryption", "s3_bucket"),
    "aws.s3.bucket_list": ("encryption_at_rest", "s3_bucket_inventory", "aws_account"),
    "aws.cloudtrail.trail": ("audit_logging", "cloudtrail_trail", "cloudtrail_trail"),
    "aws.config.rule": ("continuous_monitoring", "config_rule", "config_rule"),
    "aws.config.recorder": ("continuous_monitoring", "config_recorder", "config_recorder"),
    "aws.kms.key": ("encryption_at_rest", "kms_key", "kms_key"),
    "aws.backup.plan": ("backup_recovery", "backup_plan", "backup_plan"),
    "aws.backup.vaults": ("backup_recovery", "backup_vault", "backup_vault"),
    "aws.guardduty.findings": ("threat_detection", "guardduty_finding", "guardduty_finding"),
    "aws.securityhub.findings": ("threat_detection", "security_hub_finding", "security_finding"),
    "aws.ec2.security_group": ("network_security", "ec2_security_group", "security_group"),
    "aws.macie.session": ("data_classification", "macie_session", "aws_account"),
    "aws.macie.classification_jobs": ("data_classification", "macie_classification_jobs", "aws_account"),
    "aws.macie.sensitive_data_jobs": ("data_classification", "macie_sensitive_data_jobs", "aws_account"),
    "aws.macie.status": ("data_classification", "macie_status", "aws_account"),
    # Azure
    "azure.storage.account": ("encryption_at_rest", "storage_account_encryption", "storage_account"),
    "azure.keyvault.vault": ("encryption_at_rest", "key_vault", "key_vault"),
    "azure.policy.compliance": ("policy_compliance", "policy_compliance_state", "subscription"),
    "azure.defender.assessments": ("threat_detection", "defender_assessment", "security_assessment"),
    "azure.monitor.workspace": ("audit_logging", "log_analytics_workspace", "log_workspace"),
    "azure.entra.mfa_registration": ("mfa_enforcement", "entra_mfa_registration", "tenant"),
    "azure.entra.identity": ("access_management", "entra_identity_posture", "tenant"),
    "azure.purview.account": ("data_classification", "purview_account", "subscription"),
    # GCP
    "gcp.storage.bucket": ("encryption_at_rest", "gcs_bucket_encryption", "gcs_bucket"),
    "gcp.kms.crypto_key": ("encryption_at_rest", "kms_crypto_key", "kms_key"),
    "gcp.logging.sinks": ("audit_logging", "logging_sink", "logging_sink"),
    "gcp.logging.status": ("audit_logging", "logging_status", "gcp_project"),
    "gcp.security.finding": ("threat_detection", "scc_finding", "security_finding"),
    "gcp.compute.firewall": ("network_security", "firewall_rule", "firewall_rule"),
    "gcp.iam.policy": ("access_management", "iam_policy_binding", "gcp_project"),
    "gcp.iam.service_account": ("access_management", "service_account", "service_account"),
    "gcp.dlp.inspect_templates": ("data_classification", "dlp_inspect_templates", "gcp_project"),
    "gcp.dlp.job_triggers": ("data_classification", "dlp_job_triggers", "gcp_project"),
    # GitHub
    "github.organization": ("access_management", "org_settings", "github_organization"),
    "github.branch_protection": ("change_management", "branch_protection", "repository_branch"),
    "github.secret_scanning": ("vulnerability_management", "secret_scanning_alert", "repository"),
    "github.dependabot": ("vulnerability_management", "dependabot_alert", "repository"),
    "github.code_scanning": ("vulnerability_management", "code_scanning_alert", "repository"),
    # Google Workspace / Drive
    "google_workspace.user": ("access_management", "workspace_user", "user"),
    "google_workspace.two_step_verification": ("mfa_enforcement", "two_step_verification", "user"),
    "google_workspace.groups": ("access_management", "workspace_group", "group"),
    "google_workspace.login_events": ("audit_logging", "login_event", "user"),
    "google_workspace.admin_audit": ("audit_logging", "admin_audit_event", "admin_event"),
    "google_drive.file_permissions": ("data_access_control", "file_sharing_permission", "drive_file"),
    "google_drive.public_sharing": ("data_access_control", "public_file_sharing", "drive_file"),
    "google_drive.folder": ("policy_management", "policy_folder_document", "drive_folder"),
    # Jira
    "jira.change_issue": ("change_management", "change_request", "jira_issue"),
    "jira.incident_issue": ("incident_management", "incident_ticket", "jira_issue"),
    "jira.remediation_issue": ("remediation_tracking", "remediation_ticket", "jira_issue"),
    # Collection error evidence (failed API / permission gap)
    "cloudtrail_status": ("audit_logging", "cloudtrail_status", "cloudtrail_status"),
    "s3_status": ("encryption_at_rest", "s3_status", "s3_status"),
    "iam_status": ("access_management", "iam_status", "iam_status"),
    "config_status": ("continuous_monitoring", "config_status", "config_status"),
    "kms_status": ("encryption_at_rest", "kms_status", "kms_status"),
    "backup_status": ("backup_recovery", "backup_status", "backup_status"),
    "guardduty_status": ("threat_detection", "guardduty_status", "guardduty_status"),
    "securityhub_status": ("threat_detection", "securityhub_status", "securityhub_status"),
    "ec2_security_groups_status": ("network_security", "ec2_security_groups_status", "security_group"),
    "storage_status": ("encryption_at_rest", "storage_status", "storage_account"),
    "entra_status": ("access_management", "entra_status", "tenant"),
    "defender_status": ("threat_detection", "defender_status", "security_assessment"),
    "monitor_status": ("audit_logging", "monitor_status", "log_workspace"),
    "project_status": ("access_management", "project_status", "gcp_project"),
    "iam_mfa_policy": ("mfa_enforcement", "iam_mfa_policy", "gcp_project"),
    "iam_policy_binding": ("access_management", "iam_policy_binding", "gcp_project"),
    "github_status": ("change_management", "github_status", "repository"),
    "workspace_status": ("access_management", "workspace_status", "tenant"),
    "drive_status": ("data_access_control", "drive_status", "drive_file"),
    "jira_status": ("change_management", "jira_status", "jira_project"),
}

# control_key -> GRACE compliance control IDs (from job_types)
CONTROL_KEY_TO_GRACE: dict[str, list[str]] = {
    "mfa_enforcement": ["IAC-15"],
    "encryption_at_rest": ["ENC-01", "ENC-02", "ENC-03", "ENC-05", "ENC-06"],
    "audit_logging": ["LOG-01", "LOG-02", "LOG-03", "LOG-04"],
    "access_management": ["IAC-15", "IAC-16"],
    "change_management": ["CHG-01", "CHG-08", "CHG-09"],
    "data_access_control": ["DAC-04"],
    "policy_management": ["POL-03"],
    "threat_detection": ["VUL-05", "VUL-06", "VUL-07", "VUL-08", "VUL-09", "VUL-10", "VUL-11"],
    "network_security": ["NET-01"],
    "continuous_monitoring": ["MON-03", "MON-04"],
    "backup_recovery": ["BKP-04"],
    "password_policy": ["IAC-15"],
    "policy_compliance": ["MON-04"],
    "vulnerability_management": ["VUL-05", "VUL-06", "VUL-07"],
    "incident_management": ["IR-02"],
    "remediation_tracking": ["CHG-09"],
}

Evaluator = Callable[[EvidenceRaw, dict], list[GraceNormalizedItem]]


def default_mapping(raw_type: str) -> tuple[str, str, str]:
    if raw_type in STANDARD_TYPE_MAP:
        return STANDARD_TYPE_MAP[raw_type]
    suffix = raw_type.split(".")[-1] if "." in raw_type else raw_type
    return ("general_posture", suffix, suffix)
