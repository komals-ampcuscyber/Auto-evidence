"""Map provider API errors to permission guidance."""

from app.db.models import ProviderType

PERMISSION_HINTS: dict[ProviderType, str] = {
    ProviderType.AWS: (
        "Ensure the IAM role trusts GRACE and includes read-only policies such as "
        "SecurityAudit or ReadOnlyAccess. For cross-account access, verify sts:AssumeRole "
        "with External ID on a least-privilege read-only role. Do not use AdministratorAccess "
        "or PowerUserAccess."
    ),
    ProviderType.AZURE: (
        "Assign read-only roles: Reader, Security Reader, and Log Analytics Reader on "
        "subscriptions. Use Global Reader only for tenant-level Entra ID posture "
        "(set fetch_tenant_identity=true). Do not assign Owner, Contributor, or admin roles."
    ),
    ProviderType.GCP: (
        "Grant read-only roles: Viewer, Security Reviewer, Logging Viewer, "
        "IAM Security Reviewer, and Cloud Asset Viewer. Do not assign Owner, Editor, "
        "Project IAM Admin, Service Account Admin, or Security Admin."
    ),
    ProviderType.GITHUB: (
        "For GitHub Apps, grant read-only permissions (Metadata, Administration, Members, "
        "Security events, Dependabot alerts, Secret scanning alerts, Code scanning alerts). "
        "Verify the app is installed on the target organization and the installation ID is correct. "
        "Do not grant write, push, or workflow write permissions."
    ),
    ProviderType.GOOGLE_WORKSPACE: (
        "Enable domain-wide delegation for the service account (or use an OAuth app) and "
        "authorize read-only Admin SDK scopes: admin.directory.user.readonly, "
        "admin.directory.group.readonly, admin.reports.audit.readonly. "
        "Do not grant write, delete, Gmail, or user-management scopes."
    ),
    ProviderType.GOOGLE_DRIVE: (
        "Authorize drive.metadata.readonly for policy and sharing evidence. "
        "Add drive.readonly only if fetch_file_content=true. "
        "Do not grant Gmail, write, or delete scopes."
    ),
    ProviderType.JIRA: (
        "Grant read-only Jira permissions (browse projects, view issues, workflows, users, comments). "
        "For OAuth 2.0 use read:jira-work and read:jira-user scopes. "
        "Do not grant write, delete, administer, or manage permissions."
    ),
}


def suggest_permission_hint(provider: ProviderType, error_message: str) -> str | None:
    """Return a permission hint when the error looks authorization-related."""
    default = PERMISSION_HINTS.get(provider)
    msg = error_message.lower()

    auth_signals = (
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
    if any(signal in msg for signal in auth_signals):
        return default

    if "assume role" in msg or "externalid" in msg.replace(" ", ""):
        return PERMISSION_HINTS[ProviderType.AWS]

    return None
