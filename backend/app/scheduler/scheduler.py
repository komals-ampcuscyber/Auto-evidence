"""Evidence job scheduler — provisions and runs scheduled collection jobs."""

import logging
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import (
    EvidenceJob,
    EvidenceJobRun,
    Integration,
    IntegrationStatus,
    JobFrequency,
    JobStatus,
    ScheduleStatus,
)
from app.scheduler.job_types import JOB_TYPE_RESOURCE_PREFIXES, job_types_for_provider

logger = logging.getLogger(__name__)

FREQUENCY_DELTA = {
    JobFrequency.DAILY: timedelta(days=1),
    JobFrequency.WEEKLY: timedelta(days=7),
}


def compute_next_run(frequency: JobFrequency, from_time: datetime | None = None) -> datetime:
    base = from_time or datetime.utcnow()
    return base + FREQUENCY_DELTA[frequency]


class EvidenceJobScheduler:
    def __init__(self, db: Session):
        self.db = db

    def provision_jobs_for_integration(self, integration: Integration) -> list[EvidenceJob]:
        """Create scheduled jobs for all job types supported by the provider."""
        definitions = job_types_for_provider(integration.provider)
        created: list[EvidenceJob] = []

        for job_type, (_, frequency) in definitions.items():
            existing = (
                self.db.query(EvidenceJob)
                .filter(
                    EvidenceJob.integration_id == integration.id,
                    EvidenceJob.job_type == job_type,
                )
                .first()
            )
            if existing:
                continue

            job = EvidenceJob(
                tenant_id=integration.tenant_id,
                integration_id=integration.id,
                provider=integration.provider,
                job_type=job_type,
                frequency=frequency,
                status=ScheduleStatus.ACTIVE,
                next_run_at=datetime.utcnow(),
            )
            self.db.add(job)
            created.append(job)

        if created:
            self.db.flush()
            logger.info(
                "Provisioned %d scheduled jobs for integration %s",
                len(created),
                integration.id,
            )
        return created

    def provision_all_active_integrations(self) -> int:
        integrations = (
            self.db.query(Integration)
            .filter(Integration.status == IntegrationStatus.ACTIVE)
            .all()
        )
        total = 0
        for integration in integrations:
            total += len(self.provision_jobs_for_integration(integration))
        self.db.commit()
        return total

    def get_due_jobs(self, limit: int = 100) -> list[EvidenceJob]:
        now = datetime.utcnow()
        return (
            self.db.query(EvidenceJob)
            .filter(
                EvidenceJob.status == ScheduleStatus.ACTIVE,
                EvidenceJob.next_run_at <= now,
            )
            .order_by(EvidenceJob.next_run_at)
            .limit(limit)
            .all()
        )

    def create_run(self, scheduled_job: EvidenceJob) -> EvidenceJobRun:
        run = EvidenceJobRun(
            scheduled_job_id=scheduled_job.id,
            integration_id=scheduled_job.integration_id,
            job_type=scheduled_job.job_type,
            status=JobStatus.QUEUED,
        )
        self.db.add(run)
        self.db.flush()
        return run

    def mark_job_completed(self, scheduled_job: EvidenceJob, success: bool) -> None:
        now = datetime.utcnow()
        scheduled_job.last_run_at = now
        scheduled_job.next_run_at = compute_next_run(scheduled_job.frequency, now)
        scheduled_job.updated_at = now
        if not success:
            logger.warning(
                "Scheduled job %s (%s) failed; next run at %s",
                scheduled_job.id,
                scheduled_job.job_type,
                scheduled_job.next_run_at,
            )

    def pause_job(self, job_id: UUID) -> EvidenceJob | None:
        job = self.db.query(EvidenceJob).filter(EvidenceJob.id == job_id).first()
        if not job:
            return None
        job.status = ScheduleStatus.PAUSED
        job.updated_at = datetime.utcnow()
        self.db.commit()
        return job

    def resume_job(self, job_id: UUID) -> EvidenceJob | None:
        job = self.db.query(EvidenceJob).filter(EvidenceJob.id == job_id).first()
        if not job:
            return None
        job.status = ScheduleStatus.ACTIVE
        if not job.next_run_at or job.next_run_at > datetime.utcnow():
            job.next_run_at = datetime.utcnow()
        job.updated_at = datetime.utcnow()
        self.db.commit()
        return job

    def list_jobs(
        self,
        tenant_id: str | None = None,
        integration_id: UUID | None = None,
    ) -> list[EvidenceJob]:
        query = self.db.query(EvidenceJob).order_by(EvidenceJob.next_run_at)
        if tenant_id:
            query = query.filter(EvidenceJob.tenant_id == tenant_id)
        if integration_id:
            query = query.filter(EvidenceJob.integration_id == integration_id)
        return query.all()


def filter_items_by_job_type(items: list, job_type: str) -> list:
    """Filter raw evidence items to those matching a scheduled job type."""
    prefixes = JOB_TYPE_RESOURCE_PREFIXES.get(job_type, [])
    if not prefixes:
        return items
    return [
        item
        for item in items
        if any(item.resource_type.startswith(p) or p in item.resource_type for p in prefixes)
    ]
