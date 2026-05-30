"""SCF matrix import and matrix-driven evidence collection API."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.models import ComplianceControl, ControlAssessment
from app.db.session import get_db
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK
from app.scf.import_matrix import import_scf_matrix, resolve_matrix_path
from app.jobs.tasks import run_scf_evidence_pass
from app.queue.queue import EVIDENCE_QUEUE

router = APIRouter(prefix="/scf", tags=["scf"])


class ScfImportResponse(BaseModel):
    matrix_path: str
    controls_upserted: int
    cloud_fetchable: int
    evidence_mappings_upserted: int
    framework_views_upserted: int


class ScfEvidenceRunResponse(BaseModel):
    tenant_id: str
    controls_total: int
    manual_controls: int
    skipped_no_integration: int
    fetch_batches: int
    raw_items_stored: int
    assessments_updated: int
    completed_at: str


@router.get("/matrix/status")
def matrix_status():
    path = resolve_matrix_path()
    return {
        "matrix_path": str(path),
        "exists": path.exists(),
    }


@router.post("/import", response_model=ScfImportResponse)
def import_matrix(db: Session = Depends(get_db)):
    try:
        summary = import_scf_matrix(db)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ScfImportResponse(**summary)


@router.get("/{tenant_id}/stats")
def scf_tenant_stats(tenant_id: str, db: Session = Depends(get_db)):
    """Assessment status breakdown for the full SCF catalog."""
    from sqlalchemy import func

    status_counts = (
        db.query(ControlAssessment.status, func.count(ControlAssessment.assessment_id))
        .join(ComplianceControl, ControlAssessment.control_id == ComplianceControl.id)
        .filter(
            ControlAssessment.tenant_id == tenant_id,
            ComplianceControl.framework == SCF_FRAMEWORK,
        )
        .group_by(ControlAssessment.status)
        .all()
    )
    catalog = (
        db.query(ComplianceControl)
        .filter(ComplianceControl.framework == SCF_FRAMEWORK)
        .count()
    )
    fetchable = (
        db.query(ComplianceControl)
        .filter(
            ComplianceControl.framework == SCF_FRAMEWORK,
            ComplianceControl.cloud_fetchable.is_(True),
        )
        .count()
    )
    return {
        "tenant_id": tenant_id,
        "catalog_total": catalog,
        "cloud_fetchable": fetchable,
        "manual_only": catalog - fetchable,
        "assessed": sum(c for _, c in status_counts),
        "by_status": {status.value: count for status, count in status_counts},
    }


@router.post("/{tenant_id}/collect-evidence")
def collect_evidence_for_tenant(tenant_id: str, db: Session = Depends(get_db)):
    """Queue matrix-driven evidence collection for all cloud-fetchable SCF controls."""
    controls_count = db.query(ComplianceControl).filter(ComplianceControl.framework == "SCF").count()
    if controls_count == 0:
        raise HTTPException(
            status_code=400,
            detail="No SCF controls loaded. POST /api/v1/scf/import first.",
        )
    result = run_scf_evidence_pass.apply_async(args=[tenant_id], queue=EVIDENCE_QUEUE)
    return {
        "tenant_id": tenant_id,
        "task_id": result.id,
        "message": "SCF matrix evidence collection queued",
        "controls_in_catalog": controls_count,
    }
