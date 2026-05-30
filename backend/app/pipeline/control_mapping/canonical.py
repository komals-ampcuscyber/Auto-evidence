"""Map normalized GRACE evidence types to canonical control-mapping categories."""

# Canonical evidence types used by control_evidence_mapping rules
MFA_STATUS = "mfa_status"
STORAGE_ENCRYPTION = "storage_encryption"
AUDIT_LOGGING = "audit_logging"
BRANCH_PROTECTION = "branch_protection"
CHANGE_TICKET = "change_ticket"
DATA_ACCESS_CONTROL = "data_access_control"
POLICY_DOCUMENT = "policy_document"
ACCESS_MANAGEMENT = "access_management"

# Normalized evidence_type -> canonical evidence_type
EVIDENCE_TYPE_TO_CANONICAL: dict[str, str] = {
    "iam_mfa_device": MFA_STATUS,
    "two_step_verification": MFA_STATUS,
    "entra_mfa_registration": MFA_STATUS,
    "github_org_mfa": MFA_STATUS,
    "s3_bucket_encryption": STORAGE_ENCRYPTION,
    "gcs_bucket_encryption": STORAGE_ENCRYPTION,
    "storage_account_encryption": STORAGE_ENCRYPTION,
    "s3_public_access_block": STORAGE_ENCRYPTION,
    "cloudtrail_trail": AUDIT_LOGGING,
    "cloudtrail_status": AUDIT_LOGGING,
    "s3_status": STORAGE_ENCRYPTION,
    "iam_status": MFA_STATUS,
    "logging_status": AUDIT_LOGGING,
    "monitor_status": AUDIT_LOGGING,
    "iam_mfa_policy": MFA_STATUS,
    "iam_policy_binding": ACCESS_MANAGEMENT,
    "asset_inventory": ACCESS_MANAGEMENT,
    "backup_recovery": ACCESS_MANAGEMENT,
    "network_security": ACCESS_MANAGEMENT,
    "encryption_keys": STORAGE_ENCRYPTION,
    "policy_compliance": ACCESS_MANAGEMENT,
    "github_status": BRANCH_PROTECTION,
    "jira_status": CHANGE_TICKET,
    "logging_sink": AUDIT_LOGGING,
    "log_analytics_workspace": AUDIT_LOGGING,
    "login_event": AUDIT_LOGGING,
    "admin_audit_event": AUDIT_LOGGING,
    "branch_protection": BRANCH_PROTECTION,
    "change_request": CHANGE_TICKET,
    "public_file_sharing": DATA_ACCESS_CONTROL,
    "file_sharing_permission": DATA_ACCESS_CONTROL,
    "policy_folder_document": POLICY_DOCUMENT,
    "service_account": ACCESS_MANAGEMENT,
    "drive_status": DATA_ACCESS_CONTROL,
}

# control_key fallback when evidence_type is ambiguous
CONTROL_KEY_TO_CANONICAL: dict[str, str] = {
    "mfa_enforcement": MFA_STATUS,
    "encryption_at_rest": STORAGE_ENCRYPTION,
    "audit_logging": AUDIT_LOGGING,
    "change_management": BRANCH_PROTECTION,
    "data_access_control": DATA_ACCESS_CONTROL,
    "policy_management": POLICY_DOCUMENT,
    "access_management": ACCESS_MANAGEMENT,
}


def resolve_canonical_evidence_type(evidence_type: str, control_key: str) -> str:
    """Resolve normalized evidence to a canonical type for rule matching."""
    if evidence_type in EVIDENCE_TYPE_TO_CANONICAL:
        return EVIDENCE_TYPE_TO_CANONICAL[evidence_type]
    if control_key in CONTROL_KEY_TO_CANONICAL:
        canonical = CONTROL_KEY_TO_CANONICAL[control_key]
        if canonical == BRANCH_PROTECTION and evidence_type != "branch_protection":
            if evidence_type == "change_request":
                return CHANGE_TICKET
        return canonical
    return evidence_type
