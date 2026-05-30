"""API route handlers."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import ControlAssessment, EvidenceJobRun
from app.db.session import get_db
from app.orchestrator.orchestrator import EvidenceOrchestrator
from app.queue.messages import EvidenceJobMessage
from app.queue.queue import EvidenceJobQueue
from app.schemas import (
    CollectionErrorSummary,
    ControlAssessmentSummary,
    DashboardResponse,
    EvidenceJobRunResponse,
    ProviderInfo,
    TriggerFetchRequest,
    TriggerFetchResponse,
)
from app.services.integration_service import IntegrationService

router = APIRouter()


# --- Providers ---


@router.get("/providers", response_model=list[ProviderInfo])
def list_providers(db: Session = Depends(get_db)):
    return IntegrationService(db).list_providers()


@router.get("/providers/{provider}", response_model=ProviderInfo)
def get_provider(provider: str, db: Session = Depends(get_db)):
    from app.db.models import ProviderType

    try:
        pt = ProviderType(provider)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {provider}")
    return IntegrationService(db).get_provider(pt)


# --- Evidence fetch (manual runs) ---


@router.post("/evidence/fetch", response_model=TriggerFetchResponse)
def trigger_evidence_fetch(data: TriggerFetchRequest, db: Session = Depends(get_db)):
    orchestrator = EvidenceOrchestrator(db)

    if data.integration_id:
        run = orchestrator.create_run(data.integration_id)
        runs = [run]
    elif data.tenant_id:
        runs = orchestrator.create_runs_for_tenant(data.tenant_id)
    else:
        runs = orchestrator.create_runs_for_all_active()

    run_ids = []
    for run in runs:
        EvidenceJobQueue.enqueue_message(EvidenceJobMessage(run_id=str(run.id)), db=db)
        run_ids.append(run.id)
    db.commit()

    return TriggerFetchResponse(
        job_ids=run_ids,
        message=f"Queued {len(run_ids)} evidence fetch run(s)",
    )


@router.get("/evidence/runs", response_model=list[EvidenceJobRunResponse])
def list_evidence_runs(
    integration_id: UUID | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(EvidenceJobRun).order_by(EvidenceJobRun.created_at.desc())
    if integration_id:
        query = query.filter(EvidenceJobRun.integration_id == integration_id)
    return query.limit(100).all()


@router.get("/evidence/runs/{run_id}", response_model=EvidenceJobRunResponse)
def get_evidence_run(run_id: UUID, db: Session = Depends(get_db)):
    run = db.query(EvidenceJobRun).filter(EvidenceJobRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Job run not found")
    return run


# Legacy paths
@router.get("/evidence/jobs", response_model=list[EvidenceJobRunResponse])
def list_evidence_jobs_legacy(
    integration_id: UUID | None = None,
    db: Session = Depends(get_db),
):
    return list_evidence_runs(integration_id=integration_id, db=db)


@router.get("/evidence/jobs/{job_id}", response_model=EvidenceJobRunResponse)
def get_evidence_job_legacy(job_id: UUID, db: Session = Depends(get_db)):
    return get_evidence_run(run_id=job_id, db=db)


# --- Dashboard ---


@router.get("/dashboard/{tenant_id}", response_model=DashboardResponse)
def get_dashboard(tenant_id: str, db: Session = Depends(get_db)):
    from app.db.models import AssessmentStatus, ComplianceControl

    assessments = (
        db.query(ControlAssessment)
        .filter(ControlAssessment.tenant_id == tenant_id)
        .all()
    )

    summaries = []
    for a in assessments:
        control = db.query(ComplianceControl).filter(ComplianceControl.id == a.control_id).first()
        if control:
            collection_errors = _extract_collection_errors(a.findings)
            summaries.append(
                ControlAssessmentSummary(
                    control_id=control.control_id,
                    framework=control.framework,
                    title=control.title,
                    status=a.status,
                    confidence=a.confidence.value if a.confidence else None,
                    confidence_reason=a.confidence_reason,
                    coverage_percent=a.coverage_percent,
                    score=a.score or a.coverage_percent,
                    evidence_count=a.evidence_count,
                    failed_count=a.failed_count,
                    reason=a.reason,
                    remediation_action=a.remediation_action,
                    collection_errors=collection_errors,
                    last_assessed_at=a.last_assessed_at,
                    assessed_at=a.assessed_at or a.last_assessed_at,
                )
            )

    pass_count = sum(1 for s in summaries if s.status == AssessmentStatus.PASS)
    fail_count = sum(1 for s in summaries if s.status == AssessmentStatus.FAIL)
    partial_count = sum(1 for s in summaries if s.status == AssessmentStatus.PARTIAL)
    no_evidence_count = sum(1 for s in summaries if s.status == AssessmentStatus.NO_EVIDENCE)
    manual_review_count = sum(
        1 for s in summaries if s.status == AssessmentStatus.MANUAL_REVIEW_REQUIRED
    )
    not_applicable_count = sum(1 for s in summaries if s.status == AssessmentStatus.NOT_APPLICABLE)

    last_updated = max((s.last_assessed_at for s in summaries), default=None)

    return DashboardResponse(
        tenant_id=tenant_id,
        total_controls=len(summaries),
        pass_count=pass_count,
        fail_count=fail_count,
        partial_count=partial_count,
        no_evidence_count=no_evidence_count,
        manual_review_count=manual_review_count,
        not_applicable_count=not_applicable_count,
        not_assessed_count=no_evidence_count,
        assessments=summaries,
        last_updated=last_updated,
    )


def _extract_collection_errors(findings: list | None) -> list[CollectionErrorSummary]:
    if not findings:
        return []
    for entry in findings:
        if isinstance(entry, dict) and "collection_errors" in entry:
            errors = entry["collection_errors"]
            return [CollectionErrorSummary(**err) for err in errors if isinstance(err, dict)]
    return []
