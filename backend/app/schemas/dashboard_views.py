"""Pydantic schemas for dashboard view APIs."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import AssessmentStatus, CollectionStatus, IntegrationStatus, NormalizedResult, ProviderType


class FrameworkMappingItem(BaseModel):
    reporting_framework: str
    framework_control_id: str
    framework_control_name: str


class IntegrationStatusItem(BaseModel):
    integration_id: UUID
    provider: ProviderType
    name: str
    status: IntegrationStatus
    connected: bool
    last_sync_at: datetime | None
    last_error: str | None
    failed_syncs: int = 0
    permission_issues: int = 0
    evidence_collected: int = 0


class ControlDashboardItem(BaseModel):
    control_id: str
    control_name: str
    framework: str
    domain: str | None = None
    cloud_fetchable: bool | None = None
    integration_source: str | None = None
    framework_mappings: list[FrameworkMappingItem] = Field(default_factory=list)
    status: AssessmentStatus
    evidence_count: int
    confidence: str | None = None
    confidence_reason: str | None = None
    coverage_percent: float | None = None
    last_assessed_at: datetime | None = None
    reason: str | None = None
    remediation_action: str | None = None


class ControlDashboardPage(BaseModel):
    items: list[ControlDashboardItem]
    total: int
    limit: int
    offset: int
    summary: dict[str, int] = Field(default_factory=dict)


class EvidenceExplorerItem(BaseModel):
    normalized_id: UUID
    evidence_id: UUID
    control_id: str | None = None
    control_name: str | None = None
    evidence_type: str
    provider: ProviderType
    resource_id: str
    result: NormalizedResult
    api_source: str
    collection_status: CollectionStatus
    raw_evidence_preview: dict | str | None = None
    collected_at: datetime


class FailedResourceItem(BaseModel):
    resource_id: str
    resource_type: str
    provider: ProviderType
    reason: str
    remediation: str
    evidence_type: str
    collected_at: datetime
    source: str


class ReviewQueueItem(BaseModel):
    control_id: str
    control_name: str
    framework: str
    status: AssessmentStatus
    reason: str | None = None
    suggested_result: str
    evidence_count: int
    evidence_summary: str
    confidence: str | None = None
    coverage_percent: float | None = None
    remediation_action: str | None = None
    reviewer_decision: str | None = None
    reviewer_notes: str | None = None
    reviewed_at: str | None = None
    last_assessed_at: datetime


class ReviewDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(pass|fail|partial|no_evidence|defer)$")
    notes: str | None = None
    reviewer: str = "reviewer"


class ReportExportResponse(BaseModel):
    report_type: str
    filename: str
    format: str
    generated_at: datetime
