"""Pydantic schemas for API request/response."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.db.models import (
    AssessmentStatus,
    AuthType,
    IntegrationStatus,
    JobFrequency,
    JobStatus,
    ProviderType,
    ScheduleStatus,
)

DEFAULT_AUTH_TYPE: dict[ProviderType, AuthType] = {
    ProviderType.AWS: AuthType.IAM_ROLE,
    ProviderType.AZURE: AuthType.SERVICE_PRINCIPAL,
    ProviderType.GCP: AuthType.SERVICE_ACCOUNT,
    ProviderType.GITHUB: AuthType.GITHUB_APP,
    ProviderType.GOOGLE_WORKSPACE: AuthType.SERVICE_ACCOUNT,
    ProviderType.GOOGLE_DRIVE: AuthType.SERVICE_ACCOUNT,
    ProviderType.JIRA: AuthType.API_TOKEN,
}


# --- Integration ---


class IntegrationCreate(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=128)
    provider: ProviderType
    name: str = Field(..., min_length=1, max_length=256)
    auth_type: AuthType | None = None
    credentials: dict = Field(..., description="Provider-specific read-only credentials")
    config: dict = Field(default_factory=dict)


class IntegrationUpdate(BaseModel):
    name: str | None = None
    config: dict | None = None
    status: IntegrationStatus | None = None
    credentials: dict | None = Field(
        default=None, description="If provided, replaces credentials in Secret Manager"
    )


class IntegrationResponse(BaseModel):
    integration_id: UUID
    tenant_id: str
    provider: ProviderType
    auth_type: AuthType
    name: str
    status: IntegrationStatus
    credentials_configured: bool = True
    config: dict
    last_tested_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IntegrationSummary(IntegrationResponse):
    provider_display_name: str
    evidence_collected: int
    controls_covered: int


class IntegrationTestResult(BaseModel):
    provider: ProviderType
    status: str  # success | failed
    account_id: str | None = None
    tenant_id: str | None = None
    org_id: str | None = None
    error_message: str | None = None
    permission_hint: str | None = None
    tested_at: datetime
    # Convenience fields for clients
    success: bool = False
    message: str = ""


class IntegrationCreateResponse(BaseModel):
    integration: IntegrationResponse
    connection_test: IntegrationTestResult


class SyncIntegrationResponse(BaseModel):
    job_id: UUID
    message: str


class IntegrationLogEntry(BaseModel):
    job_id: UUID
    job_type: str | None = None
    status: JobStatus
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    created_at: datetime


# --- Evidence Jobs (scheduled definitions) ---


class ScheduledEvidenceJobResponse(BaseModel):
    job_id: UUID
    tenant_id: str
    integration_id: UUID
    provider: ProviderType
    job_type: str
    frequency: JobFrequency
    status: ScheduleStatus
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_model(cls, job) -> "ScheduledEvidenceJobResponse":
        return cls(
            job_id=job.id,
            tenant_id=job.tenant_id,
            integration_id=job.integration_id,
            provider=job.provider,
            job_type=job.job_type,
            frequency=job.frequency,
            status=job.status,
            last_run_at=job.last_run_at,
            next_run_at=job.next_run_at,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


# --- Evidence job runs (executions) ---


class EvidenceJobRunResponse(BaseModel):
    id: UUID
    scheduled_job_id: UUID | None
    integration_id: UUID
    job_type: str | None
    status: JobStatus
    started_at: datetime | None
    completed_at: datetime | None
    error_message: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# Backward-compatible alias
EvidenceJobResponse = EvidenceJobRunResponse


class TriggerFetchRequest(BaseModel):
    integration_id: UUID | None = None
    tenant_id: str | None = None


class TriggerFetchResponse(BaseModel):
    job_ids: list[UUID]
    message: str


# --- Dashboard ---


class CollectionErrorSummary(BaseModel):
    provider: str
    evidence_type: str
    collection_status: str
    error_message: str | None = None
    collected_at: datetime | None = None


class ControlAssessmentSummary(BaseModel):
    control_id: str
    framework: str
    title: str
    status: AssessmentStatus
    confidence: str | None = None
    confidence_reason: str | None = None
    coverage_percent: float | None = None
    score: float | None = None
    evidence_count: int
    failed_count: int = 0
    reason: str | None = None
    remediation_action: str | None = None
    collection_errors: list[CollectionErrorSummary] = Field(default_factory=list)
    last_assessed_at: datetime
    assessed_at: datetime | None = None

    model_config = {"from_attributes": True}


class DashboardResponse(BaseModel):
    tenant_id: str
    total_controls: int
    pass_count: int
    fail_count: int
    partial_count: int
    no_evidence_count: int
    manual_review_count: int
    not_applicable_count: int
    not_assessed_count: int = 0
    assessments: list[ControlAssessmentSummary]
    last_updated: datetime | None


# --- Provider metadata ---


class ProviderInfo(BaseModel):
    provider: ProviderType
    display_name: str
    description: str
    default_auth_type: AuthType
    required_credentials: list[str]
    optional_config: list[str]
    read_only_scopes: list[str]
