"""Jira connector - read-only change and incident evidence via REST API."""

from datetime import datetime

from jira.exceptions import JIRAError

from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.connectors.jira import evidence as jira_evidence
from app.connectors.jira.auth import (
    FORBIDDEN_PERMISSION_HINT,
    READ_ONLY_SCOPES,
    JiraAuthSession,
    authenticate_jira,
)
from app.connectors.jira.queries import FULL_SYNC_QUERY_KEYS, JOB_QUERY_KEYS
from app.db.models import ProviderType


class JiraConnector(StandardConnector):
    """
    Jira evidence connector using OAuth 2.0 or API token (read-only).

    Collects change requests, approvals, workflow history, remediation,
    incident, and risk acceptance tickets with timestamps and comments.
    """

    provider = ProviderType.JIRA

    @property
    def required_credentials(self) -> list[str]:
        return ["server_url", "email", "api_token"]

    @property
    def read_only_scopes(self) -> list[str]:
        return READ_ONLY_SCOPES

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        session = authenticate_jira(credentials, config)
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            session = authenticate_jira(credentials, config)
            projects = session.client.projects()[:5]
            return ConnectorTestResult(
                success=True,
                message="Jira connection successful",
                account_id=session.account_id,
                tenant_id=session.server_url,
                details={
                    "display_name": session.display_name,
                    "auth_method": session.auth_method,
                    "project_count_sampled": len(projects),
                    "project_keys": [p.key for p in projects],
                    "read_only_permissions": self.read_only_scopes,
                },
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                tenant_id=credentials.get("server_url"),
                permission_hint=exc.error.permission_hint,
            )
        except JIRAError as exc:
            msg = str(exc)
            return ConnectorTestResult(
                success=False,
                message=msg,
                tenant_id=credentials.get("server_url"),
                permission_hint=suggest_permission_hint(ProviderType.JIRA, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: JiraAuthSession = auth.client
        now = datetime.utcnow()
        project_keys = jira_evidence.resolve_project_keys(session)

        query_keys = JOB_QUERY_KEYS.get(job_type, FULL_SYNC_QUERY_KEYS)
        records: list[RawFetchResult] = []

        records.extend(
            jira_evidence._safe_fetch(
                "projects",
                lambda: jira_evidence.fetch_projects(session, project_keys, now),
            )
        )
        records.extend(
            jira_evidence._safe_fetch(
                "issues",
                lambda: jira_evidence.fetch_query_keys(session, project_keys, query_keys, now),
            )
        )
        if job_type not in JOB_QUERY_KEYS:
            records.extend(
                jira_evidence._safe_fetch(
                    "workflows",
                    lambda: jira_evidence.fetch_workflows(session, now),
                )
            )
        return records

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict:
        metadata = super().normalize_basic_metadata(record, job_type)
        metadata["collection_scope"] = "read_only"
        return metadata

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        if isinstance(error, ConnectorFetchError):
            return error.error
        if isinstance(error, JIRAError):
            return ConnectorError(
                code=str(error.status_code) if error.status_code else "JiraError",
                message=str(error),
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.JIRA, str(error))} "
                    f"{FORBIDDEN_PERMISSION_HINT}"
                ),
            )
        return super().handle_errors(error)
