"""Azure connector - read-only evidence via service principal (App Registration)."""

from datetime import datetime

from app.connectors.azure import evidence as azure_evidence
from app.connectors.azure.auth import (
    FORBIDDEN_ROLE_HINT,
    READ_ONLY_ROLES,
    AzureAuthSession,
    authenticate_azure,
    get_token,
)
from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

FULL_SYNC_STEPS = [
    "subscriptions",
    "inventory",
    "storage_encryption",
    "key_vaults",
    "policy_compliance",
    "defender",
    "monitor",
    "entra_identity",
]

JOB_STEPS: dict[str, list[str]] = {
    "azure_storage_encryption": ["storage_encryption", "key_vaults"],
    "azure_policy_compliance": ["policy_compliance"],
    "azure_defender_findings": ["defender"],
    "azure_monitor_logs": ["monitor"],
    "azure_identity_mfa": ["entra_identity"],
    "azure_purview_classification": ["purview"],
}


class AzureConnector(StandardConnector):
    """
    Azure evidence connector using App Registration service principal.

    Supports client secret or certificate authentication with read-only roles:
    Reader, Security Reader, Log Analytics Reader, and optionally Global Reader
    for tenant-level Entra ID posture.
    """

    provider = ProviderType.AZURE

    @property
    def required_credentials(self) -> list[str]:
        return ["tenant_id", "client_id", "client_secret"]

    @property
    def read_only_scopes(self) -> list[str]:
        return READ_ONLY_ROLES

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        session = authenticate_azure(credentials, config)
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        tenant_id = credentials["tenant_id"]
        try:
            session = authenticate_azure(credentials, config)
            token = get_token(session)
            subs = azure_evidence.list_subscriptions(session)
            return ConnectorTestResult(
                success=True,
                message="Azure service principal authentication successful",
                tenant_id=tenant_id,
                account_id=subs[0] if subs else None,
                details={
                    "subscription_count": len(subs),
                    "auth_method": session.auth_method,
                    "client_id": session.client_id,
                    "read_only_roles": self.read_only_scopes,
                },
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                tenant_id=tenant_id,
                permission_hint=exc.error.permission_hint,
            )
        except Exception as exc:
            msg = str(exc)
            return ConnectorTestResult(
                success=False,
                message=msg,
                tenant_id=tenant_id,
                permission_hint=suggest_permission_hint(ProviderType.AZURE, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: AzureAuthSession = auth.client
        now = datetime.utcnow()
        if job_type == "azure_identity_mfa":
            session.config["fetch_tenant_identity"] = True
        subscription_ids = azure_evidence.list_subscriptions(session)
        steps = JOB_STEPS.get(job_type, FULL_SYNC_STEPS)

        records: list[RawFetchResult] = []
        for step in steps:
            records.extend(
                azure_evidence._safe_fetch(
                    step,
                    lambda s=step: self._run_step(s, session, subscription_ids, now),
                )
            )
        return records

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict:
        metadata = super().normalize_basic_metadata(record, job_type)
        metadata["collection_scope"] = "read_only"
        metadata["auth_method"] = "service_principal"
        return metadata

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        if isinstance(error, ConnectorFetchError):
            return error.error
        return ConnectorError(
            code=error.__class__.__name__,
            message=str(error),
            permission_hint=(
                f"{suggest_permission_hint(ProviderType.AZURE, str(error))} {FORBIDDEN_ROLE_HINT}"
            ),
        )

    def _run_step(
        self,
        step: str,
        session: AzureAuthSession,
        subscription_ids: list[str],
        now: datetime,
    ) -> list[RawFetchResult]:
        if step == "subscriptions":
            return azure_evidence.fetch_subscriptions(session, now)
        if step == "inventory":
            return azure_evidence.fetch_resource_inventory(session, subscription_ids, now)
        if step == "storage_encryption":
            return azure_evidence.fetch_storage_encryption(session, subscription_ids, now)
        if step == "key_vaults":
            return azure_evidence.fetch_key_vaults(session, subscription_ids, now)
        if step == "policy_compliance":
            return azure_evidence.fetch_policy_compliance(session, subscription_ids, now)
        if step == "defender":
            return azure_evidence.fetch_defender_recommendations(session, subscription_ids, now)
        if step == "monitor":
            return azure_evidence.fetch_monitor_log_analytics(session, subscription_ids, now)
        if step == "entra_identity":
            return azure_evidence.fetch_entra_identity(session, now)
        if step == "purview":
            return azure_evidence.fetch_purview_accounts(session, subscription_ids, now)
        return []
