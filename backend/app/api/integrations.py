"""Integration management API routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas import (
    IntegrationCreate,
    IntegrationCreateResponse,
    IntegrationLogEntry,
    IntegrationResponse,
    IntegrationSummary,
    IntegrationTestResult,
    IntegrationUpdate,
    SyncIntegrationResponse,
)
from app.services.credentials.validator import CredentialValidationError
from app.services.integration_service import IntegrationService

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("", response_model=list[IntegrationSummary])
def list_integrations(tenant_id: str, db: Session = Depends(get_db)):
    return IntegrationService(db).list_integrations(tenant_id)


@router.post("", response_model=IntegrationCreateResponse, status_code=201)
def create_integration(data: IntegrationCreate, db: Session = Depends(get_db)):
    try:
        return IntegrationService(db).create_integration(data)
    except CredentialValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{integration_id}", response_model=IntegrationSummary)
def get_integration(integration_id: UUID, db: Session = Depends(get_db)):
    integration = IntegrationService(db).get_integration_summary(integration_id)
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")
    return integration


@router.patch("/{integration_id}", response_model=IntegrationResponse)
def update_integration(
    integration_id: UUID, data: IntegrationUpdate, db: Session = Depends(get_db)
):
    try:
        integration = IntegrationService(db).update_integration(integration_id, data)
    except CredentialValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")
    return integration


@router.delete("/{integration_id}", status_code=204)
def delete_integration(integration_id: UUID, db: Session = Depends(get_db)):
    if not IntegrationService(db).delete_integration(integration_id):
        raise HTTPException(status_code=404, detail="Integration not found")


@router.post("/{integration_id}/test", response_model=IntegrationTestResult)
def test_integration(integration_id: UUID, db: Session = Depends(get_db)):
    result = IntegrationService(db).test_integration(integration_id)
    if result.error_message == "Integration not found":
        raise HTTPException(status_code=404, detail=result.error_message)
    return result


@router.post("/{integration_id}/sync", response_model=SyncIntegrationResponse)
def sync_integration(integration_id: UUID, db: Session = Depends(get_db)):
    service = IntegrationService(db)
    try:
        result = service.trigger_sync(integration_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not result:
        raise HTTPException(status_code=404, detail="Integration not found")
    return result


@router.get("/{integration_id}/logs", response_model=list[IntegrationLogEntry])
def get_integration_logs(integration_id: UUID, db: Session = Depends(get_db)):
    service = IntegrationService(db)
    if not service.get_integration(integration_id):
        raise HTTPException(status_code=404, detail="Integration not found")
    return service.get_logs(integration_id)
