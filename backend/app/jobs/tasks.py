"""Celery job queue and scheduled evidence fetch tasks."""

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings
from app.queue.queue import EVIDENCE_QUEUE

settings = get_settings()

celery_app = Celery(
    "grace",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue=EVIDENCE_QUEUE,
    task_routes={
        "app.jobs.tasks.run_evidence_job": {"queue": EVIDENCE_QUEUE},
        "app.jobs.tasks.run_scf_evidence_pass": {"queue": EVIDENCE_QUEUE},
        "app.jobs.tasks.run_scf_evidence_all_tenants": {"queue": "scheduler"},
        "app.jobs.tasks.process_due_scheduled_jobs": {"queue": "scheduler"},
        "app.jobs.tasks.provision_scheduled_jobs": {"queue": "scheduler"},
        "app.jobs.tasks.scheduled_fetch_all": {"queue": "scheduler"},
    },
)

celery_app.conf.beat_schedule = {
    "process-due-evidence-jobs": {
        "task": "app.jobs.tasks.process_due_scheduled_jobs",
        "schedule": crontab(minute="*/15"),
        "options": {"queue": "scheduler"},
    },
    "provision-missing-scheduled-jobs": {
        "task": "app.jobs.tasks.provision_scheduled_jobs",
        "schedule": crontab(minute=0, hour="*/6"),
        "options": {"queue": "scheduler"},
    },
    "scf-evidence-daily": {
        "task": "app.jobs.tasks.run_scf_evidence_all_tenants",
        "schedule": crontab(minute=0, hour=2),
        "options": {"queue": "scheduler"},
    },
}


@celery_app.task(bind=True, name="app.jobs.tasks.run_evidence_job", max_retries=3)
def run_evidence_job(self, run_id: str) -> dict:
    """
    Worker task: pick job from queue and execute orchestration pipeline.

    Flow: load run -> build context -> fetch credentials -> connector -> store -> assess
    """
    from uuid import UUID

    from app.db.session import SessionLocal
    from app.orchestrator.orchestrator import EvidenceOrchestrator

    db = SessionLocal()
    try:
        orchestrator = EvidenceOrchestrator(db)
        run = orchestrator.run_job(UUID(run_id))
        return {
            "run_id": str(run.id),
            "job_type": run.job_type,
            "status": run.status.value,
            "error": run.error_message,
        }
    except Exception as exc:
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
    finally:
        db.close()


@celery_app.task(name="app.jobs.tasks.process_due_scheduled_jobs")
def process_due_scheduled_jobs() -> dict:
    """Scheduler task: find due jobs and push run IDs onto the evidence queue."""
    from app.db.session import SessionLocal
    from app.orchestrator.orchestrator import EvidenceOrchestrator
    from app.queue.messages import EvidenceJobMessage
    from app.queue.queue import EvidenceJobQueue

    db = SessionLocal()
    try:
        orchestrator = EvidenceOrchestrator(db)
        runs = orchestrator.process_due_scheduled_jobs()
        task_ids = []
        for run in runs:
            message = EvidenceJobMessage(run_id=str(run.id))
            task_id = EvidenceJobQueue.enqueue_message(message, db=db)
            task_ids.append(task_id)
        db.commit()
        return {"runs_created": len(runs), "task_ids": task_ids}
    finally:
        db.close()


@celery_app.task(name="app.jobs.tasks.provision_scheduled_jobs")
def provision_scheduled_jobs() -> dict:
    from app.db.session import SessionLocal
    from app.scheduler.scheduler import EvidenceJobScheduler

    db = SessionLocal()
    try:
        count = EvidenceJobScheduler(db).provision_all_active_integrations()
        return {"jobs_provisioned": count}
    finally:
        db.close()


@celery_app.task(name="app.jobs.tasks.scheduled_fetch_all")
def scheduled_fetch_all() -> dict:
    """Legacy: full fetch for all active integrations."""
    from app.db.session import SessionLocal
    from app.orchestrator.orchestrator import EvidenceOrchestrator
    from app.queue.messages import EvidenceJobMessage
    from app.queue.queue import EvidenceJobQueue

    db = SessionLocal()
    try:
        orchestrator = EvidenceOrchestrator(db)
        runs = orchestrator.create_runs_for_all_active()
        for run in runs:
            EvidenceJobQueue.enqueue_message(EvidenceJobMessage(run_id=str(run.id)), db=db)
        db.commit()
        return {"runs_created": len(runs)}
    finally:
        db.close()


@celery_app.task(name="app.jobs.tasks.run_scf_evidence_all_tenants")
def run_scf_evidence_all_tenants() -> dict:
    """Daily: run SCF matrix evidence pass for every tenant with active integrations."""
    from app.db.models import Integration, IntegrationStatus
    from app.db.session import SessionLocal
    from app.scf.control_agent import ControlEvidenceAgent

    db = SessionLocal()
    try:
        tenant_ids = [
            row[0]
            for row in db.query(Integration.tenant_id)
            .filter(Integration.status == IntegrationStatus.ACTIVE)
            .distinct()
            .all()
        ]
        results = []
        for tenant_id in tenant_ids:
            results.append(ControlEvidenceAgent(db).run_tenant_pass(tenant_id))
        return {"tenants": len(tenant_ids), "results": results}
    finally:
        db.close()


@celery_app.task(name="app.jobs.tasks.run_scf_evidence_pass")
def run_scf_evidence_pass(tenant_id: str) -> dict:
    """Matrix-driven evidence collection for all cloud-fetchable SCF controls."""
    from app.db.session import SessionLocal
    from app.scf.control_agent import ControlEvidenceAgent

    db = SessionLocal()
    try:
        return ControlEvidenceAgent(db).run_tenant_pass(tenant_id)
    finally:
        db.close()


def enqueue_evidence_job(run_id: str) -> str:
    """Push a job run onto the evidence queue."""
    from app.queue.queue import EvidenceJobQueue

    return EvidenceJobQueue.enqueue(run_id)
