"""Connector registry and provider metadata."""

from app.connectors.base import ProviderConnector
from app.db.models import AuthType, ProviderType
from app.schemas import ProviderInfo

_CONNECTORS: dict[ProviderType, ProviderConnector] = {}
_CONNECTOR_CLASSES: dict[ProviderType, type] = {}


def _load_connector_class(provider: ProviderType) -> type:
    if provider in _CONNECTOR_CLASSES:
        return _CONNECTOR_CLASSES[provider]
    if provider == ProviderType.AWS:
        from app.connectors.aws.connector import AWSConnector

        cls = AWSConnector
    elif provider == ProviderType.AZURE:
        from app.connectors.azure.connector import AzureConnector

        cls = AzureConnector
    elif provider == ProviderType.GCP:
        from app.connectors.gcp.connector import GCPConnector

        cls = GCPConnector
    elif provider == ProviderType.GITHUB:
        from app.connectors.github.connector import GitHubConnector

        cls = GitHubConnector
    elif provider == ProviderType.GOOGLE_WORKSPACE:
        from app.connectors.google_workspace.connector import GoogleWorkspaceConnector

        cls = GoogleWorkspaceConnector
    elif provider == ProviderType.GOOGLE_DRIVE:
        from app.connectors.google_drive.connector import GoogleDriveConnector

        cls = GoogleDriveConnector
    elif provider == ProviderType.JIRA:
        from app.connectors.jira.connector import JiraConnector

        cls = JiraConnector
    else:
        raise ValueError(f"No connector registered for provider: {provider}")
    _CONNECTOR_CLASSES[provider] = cls
    return cls


def _ensure_connector(provider: ProviderType) -> ProviderConnector:
    if provider not in _CONNECTORS:
        _CONNECTORS[provider] = _load_connector_class(provider)()
    return _CONNECTORS[provider]
_PROVIDER_INFO: dict[ProviderType, ProviderInfo] = {
    ProviderType.AWS: ProviderInfo(
        provider=ProviderType.AWS,
        display_name="Amazon Web Services",
        description=(
            "Collect IAM, S3, CloudTrail, Config, KMS, Backup, GuardDuty, Security Hub, "
            "and EC2 evidence via cross-account STS AssumeRole (External ID required)."
        ),
        default_auth_type=AuthType.IAM_ROLE,
        required_credentials=["role_arn", "external_id"],
        optional_config=["region"],
        read_only_scopes=["SecurityAudit", "ReadOnlyAccess"],
    ),
    ProviderType.AZURE: ProviderInfo(
        provider=ProviderType.AZURE,
        display_name="Microsoft Azure",
        description=(
            "Collect subscription inventory, storage encryption, Key Vault settings, "
            "Azure Policy compliance, Defender recommendations, Monitor/Log Analytics, "
            "and Entra ID posture via service principal (read-only roles)."
        ),
        default_auth_type=AuthType.SERVICE_PRINCIPAL,
        required_credentials=["tenant_id", "client_id", "client_secret"],
        optional_config=["subscription_ids", "fetch_tenant_identity"],
        read_only_scopes=["Reader", "Security Reader", "Log Analytics Reader"],
    ),
    ProviderType.GCP: ProviderInfo(
        provider=ProviderType.GCP,
        display_name="Google Cloud Platform",
        description=(
            "Collect project inventory, IAM policies, storage encryption, Cloud Logging, "
            "KMS keys, Security Command Center findings, and firewall rules via service account."
        ),
        default_auth_type=AuthType.SERVICE_ACCOUNT,
        required_credentials=["service_account_json"],
        optional_config=["project_id", "project_ids", "organization_id"],
        read_only_scopes=[
            "Viewer",
            "Security Reviewer",
            "Logging Viewer",
            "IAM Security Reviewer",
            "Cloud Asset Viewer",
        ],
    ),
    ProviderType.GITHUB: ProviderInfo(
        provider=ProviderType.GITHUB,
        display_name="GitHub",
        description=(
            "Collect organization MFA, branch protection, secret scanning, Dependabot, "
            "and code scanning evidence via GitHub App installation token."
        ),
        default_auth_type=AuthType.GITHUB_APP,
        required_credentials=["app_id", "installation_id", "private_key"],
        optional_config=["organization", "repositories"],
        read_only_scopes=[
            "Metadata: Read",
            "Administration: Read",
            "Members: Read",
            "Security events: Read",
            "Dependabot alerts: Read",
            "Secret scanning alerts: Read",
            "Code scanning alerts: Read",
        ],
    ),
    ProviderType.GOOGLE_WORKSPACE: ProviderInfo(
        provider=ProviderType.GOOGLE_WORKSPACE,
        display_name="Google Workspace",
        description=(
            "Collect users, groups, 2-step verification status, login events, and admin audit "
            "events via OAuth app or service account with domain-wide delegation."
        ),
        default_auth_type=AuthType.SERVICE_ACCOUNT,
        required_credentials=["service_account_json", "admin_email"],
        optional_config=["domain", "lookback_days"],
        read_only_scopes=[
            "admin.directory.user.readonly",
            "admin.directory.group.readonly",
            "admin.reports.audit.readonly",
        ],
    ),
    ProviderType.GOOGLE_DRIVE: ProviderInfo(
        provider=ProviderType.GOOGLE_DRIVE,
        display_name="Google Drive",
        description=(
            "Collect policy folder documents, file sharing permissions, and publicly shared "
            "files via OAuth app or service account (drive.metadata.readonly by default)."
        ),
        default_auth_type=AuthType.SERVICE_ACCOUNT,
        required_credentials=["service_account_json", "admin_email"],
        optional_config=["drive_folder_ids", "fetch_file_content", "max_files_to_scan"],
        read_only_scopes=[
            "drive.metadata.readonly",
            "drive.readonly (only when fetch_file_content=true)",
        ],
    ),
    ProviderType.JIRA: ProviderInfo(
        provider=ProviderType.JIRA,
        display_name="Jira",
        description=(
            "Collect change requests, approvals, workflow history, remediation, "
            "incident, and risk acceptance tickets via read-only API/OAuth access."
        ),
        default_auth_type=AuthType.API_TOKEN,
        required_credentials=["server_url", "email", "api_token"],
        optional_config=["project_keys", "lookback_days", "jql_overrides", "include_attachments"],
        read_only_scopes=[
            "Read projects",
            "Read issues",
            "Read workflows",
            "Read users",
            "Read comments",
        ],
    ),
}


def get_connector(provider: ProviderType | str) -> ProviderConnector:
    if isinstance(provider, str):
        provider = ProviderType(provider)
    try:
        return _ensure_connector(provider)
    except ValueError as exc:
        raise ValueError(f"No connector registered for provider: {provider}") from exc

def list_providers() -> list[ProviderInfo]:
    return list(_PROVIDER_INFO.values())


def get_provider_info(provider: ProviderType) -> ProviderInfo:
    return _PROVIDER_INFO[provider]
