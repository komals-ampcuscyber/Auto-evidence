"""Integration Service - manages provider connections and credentials."""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.connectors.base import ConnectorTestResult
from app.connectors.registry import get_connector, get_provider_info, list_providers
from app.db.models import (
    ControlMapping,
    EvidenceJobRun,
    EvidenceNormalized,
    EvidenceRaw,
    Integration,
    IntegrationStatus,
    ProviderType,
)
from app.scheduler.scheduler import EvidenceJobScheduler
from app.schemas import (
    DEFAULT_AUTH_TYPE,
    IntegrationCreate,
    IntegrationCreateResponse,
    IntegrationLogEntry,
    IntegrationResponse,
    IntegrationSummary,
    IntegrationTestResult,
    IntegrationUpdate,
    ProviderInfo,
    SyncIntegrationResponse,
)
from app.services.credentials.validator import CredentialValidationError, validate_credentials
from app.services.secrets import get_secret_manager, integration_secret_key

logger = logging.getLogger(__name__)


def _normalize_integration_config(provider: ProviderType, config: dict) -> dict:
    """Normalize provider-specific config shapes before persistence."""
    if not config:
        return config
    normalized = dict(config)
    if provider == ProviderType.AZURE and "subscription_ids" in normalized:
        from app.connectors.azure.evidence import normalize_subscription_ids

        ids = normalize_subscription_ids(normalized["subscription_ids"])
        if ids:
            normalized["subscription_ids"] = ids
        else:
            normalized.pop("subscription_ids", None)
    return normalized


def _format_test_result(
    provider: ProviderType, result: ConnectorTestResult, tested_at: datetime
) -> IntegrationTestResult:
    status = "success" if result.success else "failed"
    error_message = None if result.success else result.message
    message = result.message if result.success else (
        f"Connection test failed: {result.message}"
        + (f" — {result.permission_hint}" if result.permission_hint else "")
    )
    return IntegrationTestResult(
        provider=provider,
        status=status,
        account_id=result.account_id,
        tenant_id=result.tenant_id,
        org_id=result.org_id,
        error_message=error_message,
        permission_hint=result.permission_hint,
        tested_at=tested_at,
        success=result.success,
        message=message,
    )


def _to_response(integration: Integration) -> IntegrationResponse:
    return IntegrationResponse(
        integration_id=integration.id,
        tenant_id=integration.tenant_id,
        provider=integration.provider,
        auth_type=integration.auth_type,
        name=integration.name,
        status=integration.status,
        credentials_configured=bool(integration.secret_reference),
        config=integration.config,
        last_tested_at=integration.last_tested_at,
        last_sync_at=integration.last_sync_at,
        last_error=integration.last_error,
        created_at=integration.created_at,
        updated_at=integration.updated_at,
    )


class IntegrationService:
    def __init__(self, db: Session):
        self.db = db
        self.secret_manager = get_secret_manager()

    def list_providers(self) -> list[ProviderInfo]:
        return list_providers()

    def get_provider(self, provider: ProviderType) -> ProviderInfo:
        return get_provider_info(provider)

    def list_integrations(self, tenant_id: str) -> list[IntegrationSummary]:
        integrations = (
            self.db.query(Integration)
            .filter(Integration.tenant_id == tenant_id)
            .order_by(Integration.created_at.desc())
            .all()
        )
        return [self._build_summary(i) for i in integrations]

    def get_integration(self, integration_id: UUID) -> Integration | None:
        return self.db.query(Integration).filter(Integration.id == integration_id).first()

    def get_integration_summary(self, integration_id: UUID) -> IntegrationSummary | None:
        integration = self.get_integration(integration_id)
        if not integration:
            return None
        return self._build_summary(integration)

    def create_integration(self, data: IntegrationCreate) -> IntegrationCreateResponse:
        auth_type = data.auth_type or DEFAULT_AUTH_TYPE[data.provider]
        validated_credentials = validate_credentials(data.provider, auth_type, data.credentials)
        config = _normalize_integration_config(data.provider, data.config or {})

        integration = Integration(
            tenant_id=data.tenant_id,
            provider=data.provider,
            auth_type=auth_type,
            name=data.name,
            config=config,
            secret_reference="",
            status=IntegrationStatus.PENDING,
        )
        self.db.add(integration)
        self.db.flush()

        secret_key = integration_secret_key(data.tenant_id, integration.id)
        try:
            secret_reference = self.secret_manager.store_secret(secret_key, validated_credentials)
        except Exception as exc:
            self.db.rollback()
            logger.error(
                "Failed to store credentials for integration %s: %s",
                integration.id,
                type(exc).__name__,
            )
            raise

        integration.secret_reference = secret_reference
        logger.info(
            "Stored credentials for integration %s provider=%s tenant=%s",
            integration.id,
            data.provider.value,
            data.tenant_id,
        )

        connector_result, tested_at = self._run_connection_test(integration)
        connection_test = _format_test_result(integration.provider, connector_result, tested_at)

        if connector_result.success:
            integration.status = IntegrationStatus.ACTIVE
            integration.last_error = None
            EvidenceJobScheduler(self.db).provision_jobs_for_integration(integration)
        else:
            integration.status = IntegrationStatus.ERROR
            integration.last_error = connection_test.message

        self.db.commit()
        self.db.refresh(integration)
        return IntegrationCreateResponse(
            integration=_to_response(integration),
            connection_test=connection_test,
        )

    def update_integration(
        self, integration_id: UUID, data: IntegrationUpdate
    ) -> IntegrationResponse | None:
        integration = self.get_integration(integration_id)
        if not integration:
            return None
        if data.name is not None:
            integration.name = data.name
        if data.config is not None:
            integration.config = _normalize_integration_config(integration.provider, data.config)
        if data.status is not None:
            integration.status = data.status
        if data.credentials is not None:
            validated = validate_credentials(
                integration.provider, integration.auth_type, data.credentials
            )
            self.secret_manager.delete_secret(integration.secret_reference)
            secret_key = integration_secret_key(integration.tenant_id, integration.id)
            integration.secret_reference = self.secret_manager.store_secret(
                secret_key, validated
            )
            logger.info("Rotated credentials for integration %s", integration.id)
            connector_result, tested_at = self._run_connection_test(integration)
            if not connector_result.success:
                integration.last_error = _format_test_result(
                    integration.provider, connector_result, tested_at
                ).message
        integration.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(integration)
        return _to_response(integration)

    def delete_integration(self, integration_id: UUID) -> bool:
        integration = self.get_integration(integration_id)
        if not integration:
            return False
        self.secret_manager.delete_secret(integration.secret_reference)
        self.db.delete(integration)
        self.db.commit()
        logger.info("Deleted integration %s and its stored credentials", integration_id)
        return True

    def test_integration(self, integration_id: UUID) -> IntegrationTestResult:
        integration = self.get_integration(integration_id)
        if not integration:
            return IntegrationTestResult(
                provider=ProviderType.AWS,
                status="failed",
                error_message="Integration not found",
                tested_at=datetime.utcnow(),
                success=False,
                message="Integration not found",
            )

        connector_result, tested_at = self._run_connection_test(integration)
        self.db.commit()

        return _format_test_result(integration.provider, connector_result, tested_at)

    def trigger_sync(self, integration_id: UUID) -> SyncIntegrationResponse | None:
        from app.orchestrator.orchestrator import EvidenceOrchestrator
        from app.queue.messages import EvidenceJobMessage
        from app.queue.queue import EvidenceJobQueue

        integration = self.get_integration(integration_id)
        if not integration:
            return None
        if integration.status == IntegrationStatus.DISABLED:
            raise ValueError("Integration is disabled")

        orchestrator = EvidenceOrchestrator(self.db)
        run = orchestrator.create_run(integration_id)
        EvidenceJobQueue.enqueue_message(EvidenceJobMessage(run_id=str(run.id)), db=self.db)
        self.db.commit()
        return SyncIntegrationResponse(
            job_id=run.id,
            message="Evidence sync job queued",
        )

    def get_logs(self, integration_id: UUID, limit: int = 50) -> list[IntegrationLogEntry]:
        runs = (
            self.db.query(EvidenceJobRun)
            .filter(EvidenceJobRun.integration_id == integration_id)
            .order_by(EvidenceJobRun.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            IntegrationLogEntry(
                job_id=run.id,
                job_type=run.job_type,
                status=run.status,
                started_at=run.started_at,
                completed_at=run.completed_at,
                error_message=run.error_message,
                created_at=run.created_at,
            )
            for run in runs
        ]

    def get_credentials(self, integration: Integration) -> dict:
        return self.secret_manager.get_secret(integration.secret_reference)

    def persist_credential_updates(self, integration: Integration, updates: dict) -> dict:
        """Merge credential updates (e.g. refreshed OAuth tokens) into stored secrets."""
        if not updates:
            return self.get_credentials(integration)
        current = self.get_credentials(integration)
        merged = {**current, **updates}
        secret_key = integration_secret_key(integration.tenant_id, integration.id)
        integration.secret_reference = self.secret_manager.store_secret(secret_key, merged)
        integration.updated_at = datetime.utcnow()
        self.db.commit()
        return merged

    def mark_sync_complete(self, integration_id: UUID, error: str | None = None) -> None:
        integration = self.get_integration(integration_id)
        if not integration:
            return
        integration.last_sync_at = datetime.utcnow()
        if error:
            integration.status = IntegrationStatus.ERROR
            integration.last_error = error
        self.db.commit()

    def _run_connection_test(self, integration: Integration) -> tuple[ConnectorTestResult, datetime]:
        credentials = self.secret_manager.get_secret(integration.secret_reference)
        connector = get_connector(integration.provider)
        result = connector.test_connection(credentials, integration.config)
        tested_at = datetime.utcnow()
        integration.last_tested_at = tested_at
        if result.success:
            integration.status = IntegrationStatus.ACTIVE
            integration.last_error = None
            EvidenceJobScheduler(self.db).provision_jobs_for_integration(integration)
        else:
            integration.status = IntegrationStatus.ERROR
            hint = f" {result.permission_hint}" if result.permission_hint else ""
            integration.last_error = f"{result.message}{hint}".strip()
        return result, tested_at

    def _build_summary(self, integration: Integration) -> IntegrationSummary:
        evidence_count = (
            self.db.query(func.count(EvidenceRaw.evidence_id))
            .filter(EvidenceRaw.integration_id == integration.id)
            .scalar()
            or 0
        )
        controls_count = (
            self.db.query(func.count(func.distinct(ControlMapping.control_id)))
            .join(EvidenceNormalized, ControlMapping.evidence_normalized_id == EvidenceNormalized.normalized_id)
            .join(EvidenceRaw, EvidenceNormalized.evidence_id == EvidenceRaw.evidence_id)
            .filter(EvidenceRaw.integration_id == integration.id)
            .scalar()
            or 0
        )
        provider_info = get_provider_info(integration.provider)
        base = _to_response(integration)
        return IntegrationSummary(
            **base.model_dump(),
            provider_display_name=provider_info.display_name,
            evidence_collected=evidence_count,
            controls_covered=controls_count,
        )