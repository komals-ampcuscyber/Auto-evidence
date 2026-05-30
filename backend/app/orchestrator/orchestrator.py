"""Orchestrator - queue-driven evidence collection workflow."""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session, joinedload

from app.connectors.errors import ConnectorFetchError
from app.connectors.google_common.oauth_refresh import ensure_fresh_google_credentials
from app.connectors.registry import get_connector
from app.db.models import EvidenceJob, EvidenceJobRun, Integration, IntegrationStatus, JobStatus
from app.orchestrator.context import EvidenceJobContext
from app.pipeline.assessment import ControlAssessmentEngine
from app.pipeline.control_mapping import ControlMappingEngine
from app.pipeline.evidence_pipeline import NormalizationEngine
from app.storage import RawEvidenceStore
from app.scheduler.job_types import controls_for_job_type
from app.scheduler.scheduler import EvidenceJobScheduler, filter_items_by_job_type
from app.services.integration_service import IntegrationService
from app.services.secrets import get_secret_manager

logger = logging.getLogger(__name__)


class EvidenceOrchestrator:
    """
    Queue-based orchestration pipeline:

    1. Worker receives run_id from queue
    2. Load job run and integration details
    3. Build EvidenceJobContext
    4. Retrieve credentials from Secret Manager
    5. Call provider connector with job context
    6. Store raw evidence
    7. Normalize and map controls
    8. Run tenant assessment
    """

    def __init__(self, db: Session):
        self.db = db
        self.integration_service = IntegrationService(db)
        self.scheduler = EvidenceJobScheduler(db)
        self.secret_manager = get_secret_manager()
        self.raw_store = RawEvidenceStore(db)
        self.normalizer = NormalizationEngine(db)
        self.mapper = ControlMappingEngine(db)
        self.assessor = ControlAssessmentEngine(db)

    def run_job(self, run_id: UUID) -> EvidenceJobRun:
        """Execute the full orchestration pipeline for a queued job run."""
        run = self._load_run(run_id)
        if not run:
            raise ValueError(f"Job run not found: {run_id}")

        integration = self._load_integration(run)
        if not integration:
            self._fail_run(run, "Integration not found")
            return run

        if integration.status == IntegrationStatus.DISABLED:
            self._fail_run(run, "Integration is disabled")
            return run

        self._mark_running(run)
        scheduled_job = run.scheduled_job
        success = False

        try:
            job_context = self.build_job_context(run, integration)
            credentials = self._retrieve_credentials(job_context, integration)
            raw_items = self._fetch_from_provider(job_context, credentials, integration.config)
            raw_records = self._store_raw_evidence(
                run=run,
                integration=integration,
                job_context=job_context,
                items=raw_items,
            )
            self._normalize_and_map(raw_records, job_context.controls)
            self._assess_tenant(integration.tenant_id)

            run.status = JobStatus.COMPLETED
            run.completed_at = datetime.utcnow()
            self.integration_service.mark_sync_complete(integration.id)
            success = True
            self.db.commit()

            logger.info(
                "Run %s completed: %d evidence items for job_type=%s controls=%s",
                run.id,
                len(raw_records),
                job_context.job_type,
                job_context.controls,
            )
        except Exception as exc:
            logger.exception("Run %s failed", run.id)
            self._fail_run(run, str(exc))
            self.integration_service.mark_sync_complete(integration.id, error=str(exc))

        if scheduled_job:
            self.scheduler.mark_job_completed(scheduled_job, success)
            self.db.commit()

        return run

    def build_job_context(
        self,
        run: EvidenceJobRun,
        integration: Integration,
    ) -> EvidenceJobContext:
        job_type = run.job_type or "full_sync"
        return EvidenceJobContext.from_integration(
            tenant_id=integration.tenant_id,
            integration_id=integration.id,
            provider=integration.provider.value,
            job_type=job_type,
            secret_reference=integration.secret_reference,
            controls=controls_for_job_type(run.job_type),
            run_id=run.id,
            config=integration.config,
        )

    def _load_run(self, run_id: UUID) -> EvidenceJobRun | None:
        return (
            self.db.query(EvidenceJobRun)
            .options(joinedload(EvidenceJobRun.scheduled_job))
            .filter(EvidenceJobRun.id == run_id)
            .first()
        )

    def _load_integration(self, run: EvidenceJobRun) -> Integration | None:
        return self.integration_service.get_integration(run.integration_id)

    def _mark_running(self, run: EvidenceJobRun) -> None:
        run.status = JobStatus.RUNNING
        run.started_at = datetime.utcnow()
        self.db.commit()

    def _retrieve_credentials(self, job: EvidenceJobContext, integration: Integration) -> dict:
        """Step 6: retrieve credentials from Secret Manager using secret_reference."""
        if not job.secret_reference:
            raise ValueError("Integration has no secret_reference configured")
        credentials = self.secret_manager.get_secret(job.secret_reference)
        return ensure_fresh_google_credentials(
            self.db,
            integration,
            credentials,
            integration.config or {},
        )

    def _fetch_from_provider(
        self,
        job: EvidenceJobContext,
        credentials: dict,
        config: dict,
    ) -> list:
        """Steps 7-8: invoke connector lifecycle and fetch from provider API."""
        connector = get_connector(job.provider)
        logger.info(
            "Fetching evidence provider=%s integration=%s job_type=%s controls=%s",
            job.provider,
            job.integration_id,
            job.job_type,
            job.controls,
        )
        try:
            raw_items = connector.collect_evidence(job, credentials, config)
        except ConnectorFetchError as exc:
            raise RuntimeError(exc.error.message) from exc

        if job.job_type and job.job_type != "full_sync":
            filtered = filter_items_by_job_type(raw_items, job.job_type)
            if filtered:
                return filtered
        return raw_items

    def _store_raw_evidence(
        self,
        *,
        run: EvidenceJobRun,
        integration: Integration,
        job_context: EvidenceJobContext,
        items: list,
    ):
        """Step 9: persist raw evidence records before interpretation."""
        return self.raw_store.store_batch(
            tenant_id=integration.tenant_id,
            integration_id=integration.id,
            job_run_id=run.id,
            provider=integration.provider,
            items=items,
            job_type=job_context.job_type if job_context.job_type != "full_sync" else None,
            config=integration.config,
        )

    def _normalize_and_map(self, raw_records: list, target_controls: list[str]) -> None:
        """Step 10: GRACE normalization and control mapping (raw evidence is never modified)."""
        normalized_records = self.normalizer.normalize_batch(raw_records)
        for record in normalized_records:
            self.mapper.map_normalized(record, target_controls=target_controls)

    def _assess_tenant(self, tenant_id: str) -> None:
        """Step 11: control assessment."""
        self.assessor.assess_tenant(tenant_id)

    def _fail_run(self, run: EvidenceJobRun, message: str) -> None:
        run.status = JobStatus.FAILED
        run.error_message = message
        run.completed_at = datetime.utcnow()
        self.db.commit()

    def create_run(
        self,
        integration_id: UUID,
        job_type: str | None = None,
        scheduled_job_id: UUID | None = None,
    ) -> EvidenceJobRun:
        run = EvidenceJobRun(
            integration_id=integration_id,
            job_type=job_type,
            scheduled_job_id=scheduled_job_id,
            status=JobStatus.QUEUED,
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run

    def create_run_for_scheduled_job(self, scheduled_job_id: UUID) -> EvidenceJobRun:
        scheduled = self.db.query(EvidenceJob).filter(EvidenceJob.id == scheduled_job_id).first()
        if not scheduled:
            raise ValueError(f"Scheduled job not found: {scheduled_job_id}")
        return self.scheduler.create_run(scheduled)

    def create_runs_for_tenant(self, tenant_id: str) -> list[EvidenceJobRun]:
        integrations = (
            self.db.query(Integration)
            .filter(
                Integration.tenant_id == tenant_id,
                Integration.status == IntegrationStatus.ACTIVE,
            )
            .all()
        )
        return [self.create_run(i.id) for i in integrations]

    def create_runs_for_all_active(self) -> list[EvidenceJobRun]:
        integrations = (
            self.db.query(Integration)
            .filter(Integration.status == IntegrationStatus.ACTIVE)
            .all()
        )
        return [self.create_run(i.id) for i in integrations]

    def process_due_scheduled_jobs(self) -> list[EvidenceJobRun]:
        """Create runs for due scheduled jobs (scheduler pushes these to the queue)."""
        due_jobs = self.scheduler.get_due_jobs()
        runs = []
        for job in due_jobs:
            run = self.scheduler.create_run(job)
            runs.append(run)
        if runs:
            self.db.commit()
        return runs
