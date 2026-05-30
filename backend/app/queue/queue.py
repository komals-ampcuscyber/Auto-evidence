"""Celery-backed evidence job queue."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import EvidenceJobRun
from app.queue.messages import EvidenceJobMessage

EVIDENCE_QUEUE = "evidence_jobs"


class EvidenceJobQueue:
    """Pushes evidence job runs onto the Celery queue for worker processing."""

    @staticmethod
    def enqueue(run_id: str | UUID, db: Session | None = None) -> str:
        from app.jobs.tasks import run_evidence_job

        run_id_str = str(run_id)
        result = run_evidence_job.apply_async(
            args=[run_id_str],
            queue=EVIDENCE_QUEUE,
        )

        if db is not None:
            run = db.query(EvidenceJobRun).filter(EvidenceJobRun.id == UUID(run_id_str)).first()
            if run:
                run.celery_task_id = result.id
                db.flush()

        return result.id

    @staticmethod
    def enqueue_message(message: EvidenceJobMessage, db: Session | None = None) -> str:
        return EvidenceJobQueue.enqueue(message.run_id, db=db)

    @staticmethod
    def enqueue_batch(run_ids: list[str | UUID], db: Session | None = None) -> list[str]:
        return [EvidenceJobQueue.enqueue(run_id, db=db) for run_id in run_ids]
