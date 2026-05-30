"""GCP connector - read-only evidence via service account."""

from datetime import datetime

import httpx

from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.connectors.gcp import evidence as gcp_evidence
from app.connectors.gcp.auth import (
    FORBIDDEN_ROLE_HINT,
    READ_ONLY_ROLES,
    GCPAuthSession,
    authenticate_gcp,
    get_access_token,
)
from app.db.models import ProviderType

FULL_SYNC_STEPS = [
    "projects",
    "iam",
    "service_accounts",
    "storage",
    "logging",
    "kms",
    "security",
    "firewalls",
]

JOB_STEPS: dict[str, list[str]] = {
    "gcp_iam_review": ["projects", "iam", "service_accounts"],
    "gcp_storage_encryption": ["storage"],
    "gcp_audit_logging": ["logging"],
    "gcp_security_findings": ["security"],
    "gcp_kms_keys": ["kms"],
    "gcp_dlp_classification": ["dlp"],
}


class GCPConnector(StandardConnector):
    """
    GCP evidence connector using service account with read-only IAM roles.

    Required roles: Viewer, Security Reviewer, Logging Viewer,
    IAM Security Reviewer, Cloud Asset Viewer.
    """

    provider = ProviderType.GCP

    @property
    def required_credentials(self) -> list[str]:
        return ["service_account_json"]

    @property
    def read_only_scopes(self) -> list[str]:
        return READ_ONLY_ROLES

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        session = authenticate_gcp(credentials, config)
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            session = authenticate_gcp(credentials, config)
            token = get_access_token(session)
            project_id = session.project_id
            resp = httpx.get(
                f"https://cloudresourcemanager.googleapis.com/v1/projects/{project_id}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=30.0,
            )
            resp.raise_for_status()
            project = resp.json()
            return ConnectorTestResult(
                success=True,
                message="GCP service account authentication successful",
                account_id=project_id,
                details={
                    "project_name": project.get("name"),
                    "project_number": project.get("projectNumber"),
                    "lifecycle_state": project.get("lifecycleState"),
                    "auth_method": "service_account",
                    "read_only_roles": self.read_only_scopes,
                },
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                account_id=config.get("project_id"),
                permission_hint=exc.error.permission_hint,
            )
        except Exception as exc:
            msg = str(exc)
            return ConnectorTestResult(
                success=False,
                message=msg,
                account_id=config.get("project_id"),
                permission_hint=suggest_permission_hint(ProviderType.GCP, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: GCPAuthSession = auth.client
        now = datetime.utcnow()
        project_ids = gcp_evidence.resolve_project_ids(session)
        steps = JOB_STEPS.get(job_type, FULL_SYNC_STEPS)

        records: list[RawFetchResult] = []
        for step in steps:
            records.extend(
                gcp_evidence._safe_fetch(
                    step,
                    lambda s=step: self._run_step(s, session, project_ids, now),
                )
            )
        return records

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict:
        metadata = super().normalize_basic_metadata(record, job_type)
        metadata["collection_scope"] = "read_only"
        metadata["auth_method"] = "service_account"
        return metadata

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        if isinstance(error, ConnectorFetchError):
            return error.error
        return ConnectorError(
            code=error.__class__.__name__,
            message=str(error),
            permission_hint=(
                f"{suggest_permission_hint(ProviderType.GCP, str(error))} {FORBIDDEN_ROLE_HINT}"
            ),
        )

    def _run_step(
        self,
        step: str,
        session: GCPAuthSession,
        project_ids: list[str],
        now: datetime,
    ) -> list[RawFetchResult]:
        if step == "projects":
            return gcp_evidence.fetch_projects(session, project_ids, now)
        if step == "iam":
            return gcp_evidence.fetch_iam_policies(session, project_ids, now)
        if step == "service_accounts":
            return gcp_evidence.fetch_service_accounts(session, project_ids, now)
        if step == "storage":
            return gcp_evidence.fetch_storage_buckets(session, project_ids, now)
        if step == "logging":
            return gcp_evidence.fetch_logging(session, project_ids, now)
        if step == "kms":
            return gcp_evidence.fetch_kms_keys(session, project_ids, now)
        if step == "security":
            return gcp_evidence.fetch_security_findings(session, project_ids, now)
        if step == "firewalls":
            return gcp_evidence.fetch_firewall_rules(session, project_ids, now)
        if step == "dlp":
            return gcp_evidence.fetch_dlp(session, project_ids, now)
        return []
