"""Evidence scheduler and job run API routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import EvidenceJob, EvidenceJobRun
from app.db.session import get_db
from app.jobs.tasks import process_due_scheduled_jobs, provision_scheduled_jobs
from app.orchestrator.orchestrator import EvidenceOrchestrator
from app.queue.messages import EvidenceJobMessage
from app.queue.queue import EvidenceJobQueue
from app.scheduler.job_types import controls_for_job_type, job_types_for_provider
from app.scheduler.scheduler import EvidenceJobScheduler
from app.schemas import EvidenceJobRunResponse, ScheduledEvidenceJobResponse

router = APIRouter(prefix="/evidence", tags=["evidence-scheduler"])


@router.get("/scheduled-jobs", response_model=list[ScheduledEvidenceJobResponse])
def list_scheduled_jobs(
    tenant_id: str | None = None,
    integration_id: UUID | None = None,
    db: Session = Depends(get_db),
):
    jobs = EvidenceJobScheduler(db).list_jobs(tenant_id=tenant_id, integration_id=integration_id)
    return [ScheduledEvidenceJobResponse.from_model(j) for j in jobs]


@router.get("/scheduled-jobs/{job_id}", response_model=ScheduledEvidenceJobResponse)
def get_scheduled_job(job_id: UUID, db: Session = Depends(get_db)):
    job = db.query(EvidenceJob).filter(EvidenceJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return ScheduledEvidenceJobResponse.from_model(job)


@router.post("/scheduled-jobs/{job_id}/run", response_model=EvidenceJobRunResponse)
def run_scheduled_job_now(job_id: UUID, db: Session = Depends(get_db)):
    orchestrator = EvidenceOrchestrator(db)
    try:
        run = orchestrator.create_run_for_scheduled_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    db.commit()
    EvidenceJobQueue.enqueue_message(EvidenceJobMessage(run_id=str(run.id)), db=db)
    db.commit()
    return run


@router.post("/scheduled-jobs/{job_id}/pause", response_model=ScheduledEvidenceJobResponse)
def pause_scheduled_job(job_id: UUID, db: Session = Depends(get_db)):
    job = EvidenceJobScheduler(db).pause_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return ScheduledEvidenceJobResponse.from_model(job)


@router.post("/scheduled-jobs/{job_id}/resume", response_model=ScheduledEvidenceJobResponse)
def resume_scheduled_job(job_id: UUID, db: Session = Depends(get_db)):
    job = EvidenceJobScheduler(db).resume_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return ScheduledEvidenceJobResponse.from_model(job)


@router.post("/scheduled-jobs/provision")
def provision_scheduled_jobs_endpoint(
    integration_id: UUID | None = None,
    db: Session = Depends(get_db),
):
    from app.db.models import Integration

    scheduler = EvidenceJobScheduler(db)
    if integration_id:
        integration = db.query(Integration).filter(Integration.id == integration_id).first()
        if not integration:
            raise HTTPException(status_code=404, detail="Integration not found")
        jobs = scheduler.provision_jobs_for_integration(integration)
        db.commit()
        return {"jobs_provisioned": len(jobs)}
    count = scheduler.provision_all_active_integrations()
    return {"jobs_provisioned": count}


@router.get("/scheduled-jobs/{job_id}/context")
def get_scheduled_job_context(job_id: UUID, db: Session = Depends(get_db)):
    from app.db.models import Integration

    job = db.query(EvidenceJob).filter(EvidenceJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    integration = db.query(Integration).filter(Integration.id == job.integration_id).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    orchestrator = EvidenceOrchestrator(db)
    run = EvidenceJobRun(
        integration_id=integration.id,
        job_type=job.job_type,
        scheduled_job_id=job.id,
    )
    context = orchestrator.build_job_context(run, integration)
    return context.to_dict()


@router.get("/runs/{run_id}/context")
def get_run_job_context(run_id: UUID, db: Session = Depends(get_db)):
    from app.db.models import Integration

    run = db.query(EvidenceJobRun).filter(EvidenceJobRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Job run not found")
    integration = db.query(Integration).filter(Integration.id == run.integration_id).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    context = EvidenceOrchestrator(db).build_job_context(run, integration)
    return context.to_dict()


@router.get("/job-types/{provider}/controls")
def list_job_type_controls(provider: str):
    from app.db.models import ProviderType

    try:
        pt = ProviderType(provider)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider}")
    types = job_types_for_provider(pt)
    return {
        "provider": provider,
        "job_types": [
            {
                "job_type": k,
                "display_name": v[0],
                "frequency": v[1].value,
                "controls": controls_for_job_type(k),
            }
            for k, v in types.items()
        ],
    }


@router.get("/job-types/{provider}")
def list_job_types_for_provider(provider: str):
    from app.db.models import ProviderType

    try:
        pt = ProviderType(provider)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider}")
    types = job_types_for_provider(pt)
    return {
        "provider": provider,
        "job_types": [
            {"job_type": k, "display_name": v[0], "frequency": v[1].value}
            for k, v in types.items()
        ],
    }


@router.post("/scheduler/process-due")
def trigger_process_due_jobs():
    result = process_due_scheduled_jobs.delay()
    return {"message": "Due job processing queued", "task_id": result.id}


@router.post("/scheduler/provision-all")
def trigger_provision_all():
    result = provision_scheduled_jobs.delay()
    return {"message": "Job provisioning queued", "task_id": result.id}
