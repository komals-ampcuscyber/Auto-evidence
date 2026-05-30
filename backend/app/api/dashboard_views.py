"""Dashboard view API routes."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.reports.service import EXPORT_FORMATS, REPORT_TYPES, ReportExportService
from app.schemas.dashboard_views import (
    ControlDashboardItem,
    ControlDashboardPage,
    EvidenceExplorerItem,
    FailedResourceItem,
    IntegrationStatusItem,
    ReviewDecisionRequest,
    ReviewQueueItem,
)
from app.services.dashboard_service import DashboardService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["dashboard-views"])


@router.get("/{tenant_id}/integration-status", response_model=list[IntegrationStatusItem])
def get_integration_status(tenant_id: str, db: Session = Depends(get_db)):
    return DashboardService(db).integration_status(tenant_id)


@router.get("/{tenant_id}/controls", response_model=ControlDashboardPage)
def get_control_dashboard(
    tenant_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    cloud_fetchable: bool | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
):
    return DashboardService(db).control_dashboard(
        tenant_id,
        limit=limit,
        offset=offset,
        search=search,
        cloud_fetchable=cloud_fetchable,
        status=status,
    )


@router.get("/{tenant_id}/evidence", response_model=list[EvidenceExplorerItem])
def get_evidence_explorer(
    tenant_id: str,
    control_id: str | None = None,
    provider: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        return DashboardService(db).evidence_explorer(
            tenant_id,
            control_id=control_id,
            provider=provider,
            limit=limit,
        )
    except Exception as exc:
        logger.exception("Evidence explorer failed for tenant %s", tenant_id)
        raise HTTPException(status_code=500, detail="Failed to load evidence explorer data") from exc


@router.get("/{tenant_id}/failed-resources", response_model=list[FailedResourceItem])
def get_failed_resources(
    tenant_id: str,
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return DashboardService(db).failed_resources(tenant_id, limit=limit)


@router.get("/{tenant_id}/review-queue", response_model=list[ReviewQueueItem])
def get_review_queue(tenant_id: str, db: Session = Depends(get_db)):
    return DashboardService(db).review_queue(tenant_id)


@router.post("/{tenant_id}/review-queue/{control_id}", response_model=ReviewQueueItem)
def submit_review_decision(
    tenant_id: str,
    control_id: str,
    body: ReviewDecisionRequest,
    db: Session = Depends(get_db),
):
    result = DashboardService(db).submit_review(tenant_id, control_id, body)
    if not result:
        raise HTTPException(status_code=404, detail="Control assessment not found")
    return result


@router.get("/{tenant_id}/reports/{report_type}")
def export_report(
    tenant_id: str,
    report_type: str,
    format: str = Query("json", pattern="^(json|csv|excel|pdf)$"),
    db: Session = Depends(get_db),
):
    if report_type not in REPORT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown report type. Choose from: {', '.join(sorted(REPORT_TYPES))}",
        )
    if format not in EXPORT_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown format. Choose from: {', '.join(sorted(EXPORT_FORMATS))}",
        )

    service = ReportExportService(db)
    try:
        filename, content_type, content = service.export(tenant_id, report_type, format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
