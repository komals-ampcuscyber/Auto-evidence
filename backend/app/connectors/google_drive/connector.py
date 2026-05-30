"""Google Drive connector - read-only Drive metadata and sharing evidence."""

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
    DRIVE_METADATA_SCOPE,
    DRIVE_READONLY_SCOPE,
    FORBIDDEN_SCOPE_HINT,
    GoogleAuthSession,
    authenticate_google,
    build_api_service,
    drive_scopes_for_config,
)
from app.connectors.google_drive import evidence as drive_evidence
from app.db.models import AuthType, ProviderType

FULL_SYNC_STEPS = [
    "policy_documents",
    "file_permissions",
    "public_sharing",
    "shared_drives",
]

JOB_STEPS: dict[str, list[str]] = {
    "google_drive_policy_documents": ["policy_documents"],
    "google_drive_file_sharing": ["file_permissions", "public_sharing"],
}


class GoogleDriveConnector(StandardConnector):
    """
    Google Drive evidence via OAuth app or service account with domain-wide delegation.

    Uses drive.metadata.readonly by default. drive.readonly is added only when
    fetch_file_content=true in integration config.
    """

    provider = ProviderType.GOOGLE_DRIVE

    @property
    def required_credentials(self) -> list[str]:
        return ["service_account_json", "admin_email"]

    @property
    def read_only_scopes(self) -> list[str]:
        return [DRIVE_METADATA_SCOPE]

    def _scopes_for_config(self, config: dict) -> list[str]:
        return drive_scopes_for_config(config)

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        auth_type = AuthType.OAUTH if credentials.get("access_token") else AuthType.SERVICE_ACCOUNT
        session = authenticate_google(
            credentials,
            config,
            scopes=self._scopes_for_config(config),
            provider=self.provider,
            auth_type=auth_type,
        )
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            auth = self.authenticate(credentials, config)
            session: GoogleAuthSession = auth.client
            drive = build_api_service(session, "drive", "v3")
            about = drive.about().get(fields="user,canCreateDrives").execute()
            user = about.get("user", {})
            scopes = self._scopes_for_config(config)
            return ConnectorTestResult(
                success=True,
                message="Google Drive connection successful",
                account_id=user.get("emailAddress") or session.admin_email or credentials.get("admin_email"),
                details={
                    "display_name": user.get("displayName"),
                    "can_create_drives": about.get("canCreateDrives"),
                    "auth_method": session.auth_method,
                    "scopes": scopes,
                    "content_collection": DRIVE_READONLY_SCOPE in scopes,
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
                permission_hint=suggest_permission_hint(ProviderType.GOOGLE_DRIVE, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: GoogleAuthSession = auth.client
        now = datetime.utcnow()
        steps = JOB_STEPS.get(job_type, FULL_SYNC_STEPS)

        records: list[RawFetchResult] = []
        for step in steps:
            records.extend(
                drive_evidence._safe_fetch(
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
                f"{suggest_permission_hint(ProviderType.GOOGLE_DRIVE, str(error))} "
                f"{FORBIDDEN_SCOPE_HINT}"
            ),
        )

    def _run_step(
        self,
        step: str,
        session: GoogleAuthSession,
        now: datetime,
    ) -> list[RawFetchResult]:
        if step == "policy_documents":
            return drive_evidence.fetch_policy_documents(session, now)
        if step == "file_permissions":
            return drive_evidence.fetch_file_permissions(session, now)
        if step == "public_sharing":
            return drive_evidence.fetch_public_sharing(session, now)
        if step == "shared_drives":
            return drive_evidence.fetch_shared_drives(session, now)
        return []
