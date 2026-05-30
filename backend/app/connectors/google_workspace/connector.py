"""Google Workspace connector - read-only directory and audit evidence."""

from datetime import datetime

from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.connectors.google_common.auth import (
    FORBIDDEN_SCOPE_HINT,
    WORKSPACE_SCOPES,
    GoogleAuthSession,
    authenticate_google,
    build_api_service,
)
from app.connectors.google_workspace import evidence as ws_evidence
from app.db.models import AuthType, ProviderType

FULL_SYNC_STEPS = [
    "users",
    "groups",
    "two_step_verification",
    "login_events",
    "admin_audit",
]

JOB_STEPS: dict[str, list[str]] = {
    "google_user_mfa": ["users", "groups", "two_step_verification"],
    "google_admin_audit_logs": ["login_events", "admin_audit"],
}


class GoogleWorkspaceConnector(StandardConnector):
    """
    Google Workspace evidence via OAuth app or service account with domain-wide delegation.

    Collects users, groups, 2-step verification status, login events, and admin audit events.
    """

    provider = ProviderType.GOOGLE_WORKSPACE

    @property
    def required_credentials(self) -> list[str]:
        return ["service_account_json", "admin_email"]

    @property
    def read_only_scopes(self) -> list[str]:
        return WORKSPACE_SCOPES

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        auth_type = AuthType.OAUTH if credentials.get("access_token") or credentials.get("refresh_token") else AuthType.SERVICE_ACCOUNT
        session = authenticate_google(
            credentials,
            config,
            scopes=WORKSPACE_SCOPES,
            provider=self.provider,
            auth_type=auth_type,
        )
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            auth = self.authenticate(credentials, config)
            session: GoogleAuthSession = auth.client
            directory = build_api_service(session, "admin", "directory_v1")
            params: dict = {"maxResults": 1, "orderBy": "email"}
            if config.get("domain"):
                params["domain"] = config["domain"]
            else:
                params["customer"] = "my_customer"
            result = directory.users().list(**params).execute()
            users = result.get("users", [])
            return ConnectorTestResult(
                success=True,
                message="Google Workspace connection successful",
                account_id=session.admin_email or credentials.get("admin_email"),
                tenant_id=config.get("domain"),
                details={
                    "auth_method": session.auth_method,
                    "users_visible": len(users),
                    "read_only_scopes": self.read_only_scopes,
                },
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                account_id=credentials.get("admin_email"),
                permission_hint=exc.error.permission_hint,
            )
        except Exception as exc:
            msg = str(exc)
            return ConnectorTestResult(
                success=False,
                message=msg,
                account_id=credentials.get("admin_email"),
                permission_hint=suggest_permission_hint(ProviderType.GOOGLE_WORKSPACE, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: GoogleAuthSession = auth.client
        now = datetime.utcnow()
        steps = JOB_STEPS.get(job_type, FULL_SYNC_STEPS)

        records: list[RawFetchResult] = []
        for step in steps:
            records.extend(
                ws_evidence._safe_fetch(
                    step,
                    lambda s=step: self._run_step(s, session, now),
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
        return ConnectorError(
            code=error.__class__.__name__,
            message=str(error),
            permission_hint=(
                f"{suggest_permission_hint(ProviderType.GOOGLE_WORKSPACE, str(error))} "
                f"{FORBIDDEN_SCOPE_HINT}"
            ),
        )

    def _run_step(
        self,
        step: str,
        session: GoogleAuthSession,
        now: datetime,
    ) -> list[RawFetchResult]:
        if step == "users":
            return ws_evidence.fetch_users(session, now)
        if step == "groups":
            return ws_evidence.fetch_groups(session, now)
        if step == "two_step_verification":
            return ws_evidence.fetch_two_step_verification(session, now)
        if step == "login_events":
            return ws_evidence.fetch_login_events(session, now)
        if step == "admin_audit":
            return ws_evidence.fetch_admin_audit(session, now)
        return []
