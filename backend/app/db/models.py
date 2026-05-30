"""SQLAlchemy database models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class ProviderType(str, enum.Enum):
    AWS = "aws"
    AZURE = "azure"
    GCP = "gcp"
    GITHUB = "github"
    GOOGLE_WORKSPACE = "google_workspace"
    GOOGLE_DRIVE = "google_drive"
    JIRA = "jira"


class AuthType(str, enum.Enum):
    IAM_ACCESS_KEY = "iam_access_key"
    IAM_ROLE = "iam_role"
    SERVICE_PRINCIPAL = "service_principal"
    SERVICE_ACCOUNT = "service_account"
    OAUTH = "oauth"
    PERSONAL_ACCESS_TOKEN = "personal_access_token"
    GITHUB_APP = "github_app"
    API_TOKEN = "api_token"
    CERTIFICATE = "certificate"
    WORKLOAD_IDENTITY = "workload_identity"


class IntegrationStatus(str, enum.Enum):
    PENDING = "pending"
    ACTIVE = "active"
    ERROR = "error"
    DISABLED = "disabled"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ScheduleStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"


class JobFrequency(str, enum.Enum):
    DAILY = "daily"
    WEEKLY = "weekly"


class AssessmentStatus(str, enum.Enum):
    PASS = "pass"
    FAIL = "fail"
    PARTIAL = "partial"
    NO_EVIDENCE = "no_evidence"
    MANUAL_REVIEW_REQUIRED = "manual_review_required"
    NOT_APPLICABLE = "not_applicable"


class AssessmentConfidence(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CollectionStatus(str, enum.Enum):
    COLLECTED = "collected"
    STORED_EXTERNALLY = "stored_externally"
    FAILED = "failed"
    PERMISSION_GAP = "permission_gap"


class NormalizedResult(str, enum.Enum):
    PASS = "pass"
    FAIL = "fail"
    PARTIAL = "partial"
    NO_EVIDENCE = "no_evidence"


class ConfidenceLevel(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class SeverityLevel(str, enum.Enum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Integration(Base):
    __tablename__ = "integrations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    auth_type: Mapped[AuthType] = mapped_column(Enum(AuthType), nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[IntegrationStatus] = mapped_column(
        Enum(IntegrationStatus), default=IntegrationStatus.PENDING
    )
    secret_reference: Mapped[str] = mapped_column(String(512), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow
    )

    evidence_jobs: Mapped[list["EvidenceJob"]] = relationship(back_populates="integration")
    evidence_job_runs: Mapped[list["EvidenceJobRun"]] = relationship(back_populates="integration")
    raw_evidence: Mapped[list["RawEvidence"]] = relationship(back_populates="integration")
    evidence_raw: Mapped[list["EvidenceRaw"]] = relationship(back_populates="integration")


class EvidenceJob(Base):
    """Scheduled evidence collection job definition."""

    __tablename__ = "evidence_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id"), index=True)
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    job_type: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    frequency: Mapped[JobFrequency] = mapped_column(Enum(JobFrequency), nullable=False)
    status: Mapped[ScheduleStatus] = mapped_column(
        Enum(ScheduleStatus), default=ScheduleStatus.ACTIVE
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow
    )

    integration: Mapped["Integration"] = relationship(back_populates="evidence_jobs")
    runs: Mapped[list["EvidenceJobRun"]] = relationship(back_populates="scheduled_job")

    __table_args__ = (
        UniqueConstraint("integration_id", "job_type", name="uq_integration_job_type"),
    )


class EvidenceJobRun(Base):
    """Single execution of a scheduled or manual evidence fetch."""

    __tablename__ = "evidence_job_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheduled_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_jobs.id"), index=True, nullable=True
    )
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id"), index=True)
    job_type: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus), default=JobStatus.QUEUED)
    celery_task_id: Mapped[str | None] = mapped_column(String(256))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    integration: Mapped["Integration"] = relationship(back_populates="evidence_job_runs")
    scheduled_job: Mapped["EvidenceJob | None"] = relationship(back_populates="runs")


class RawEvidence(Base):
    """Legacy raw evidence table — superseded by evidence_raw."""

    __tablename__ = "raw_evidence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_job_runs.id"), index=True)
    job_type: Mapped[str | None] = mapped_column(String(128), index=True)
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(256), index=True)
    resource_id: Mapped[str] = mapped_column(String(512), index=True)
    api_source: Mapped[str | None] = mapped_column(String(512))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    integration: Mapped["Integration"] = relationship(back_populates="raw_evidence")
    normalized: Mapped["NormalizedEvidence | None"] = relationship(back_populates="raw_evidence")


class EvidenceRaw(Base):
    """Immutable raw API evidence stored before interpretation."""

    __tablename__ = "evidence_raw"

    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    integration_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrations.id"), index=True)
    job_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_job_runs.id"), index=True, nullable=True
    )
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    account_id: Mapped[str | None] = mapped_column(String(256), index=True)
    project_id: Mapped[str | None] = mapped_column(String(256), index=True)
    org_id: Mapped[str | None] = mapped_column(String(256), index=True)
    repository_id: Mapped[str | None] = mapped_column(String(512), index=True)
    api_source: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB)
    payload_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_path: Mapped[str | None] = mapped_column(String(1024))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    collection_status: Mapped[CollectionStatus] = mapped_column(
        Enum(CollectionStatus), default=CollectionStatus.COLLECTED, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)

    integration: Mapped["Integration"] = relationship(back_populates="evidence_raw")
    normalized: Mapped["NormalizedEvidence | None"] = relationship(back_populates="evidence_raw")
    normalized_records: Mapped[list["EvidenceNormalized"]] = relationship(
        back_populates="evidence_raw"
    )


class EvidenceNormalized(Base):
    """GRACE canonical evidence derived from immutable raw records."""

    __tablename__ = "evidence_normalized"

    normalized_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evidence_raw.evidence_id"), index=True, nullable=False
    )
    tenant_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    control_key: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    result: Mapped[NormalizedResult] = mapped_column(Enum(NormalizedResult), nullable=False)
    severity: Mapped[SeverityLevel] = mapped_column(
        Enum(SeverityLevel), default=SeverityLevel.INFO, nullable=False
    )
    confidence: Mapped[ConfidenceLevel] = mapped_column(Enum(ConfidenceLevel), nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    normalized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )

    evidence_raw: Mapped["EvidenceRaw"] = relationship(back_populates="normalized_records")
    control_mappings: Mapped[list["ControlMapping"]] = relationship(
        back_populates="evidence_normalized"
    )


class ControlEvidenceMapping(Base):
    """
    Rule catalog: maps canonical evidence types and providers to SCF controls.

    SCF is the source-of-truth control library. Other frameworks are reporting views.
    """

    __tablename__ = "control_evidence_mapping"

    mapping_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    control_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    framework: Mapped[str] = mapped_column(String(64), index=True, default="SCF", nullable=False)
    control_name: Mapped[str] = mapped_column(String(512), nullable=False)
    provider: Mapped[ProviderType | None] = mapped_column(Enum(ProviderType), index=True)
    evidence_type: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    evaluation_rule: Mapped[str] = mapped_column(String(512), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    weight: Mapped[float] = mapped_column(default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    instance_mappings: Mapped[list["ControlMapping"]] = relationship(
        back_populates="rule_mapping"
    )

    __table_args__ = (
        UniqueConstraint(
            "control_id",
            "framework",
            "provider",
            "evidence_type",
            name="uq_control_evidence_mapping_rule",
        ),
    )


class FrameworkControlView(Base):
    """Reporting view: maps SCF controls to ISO 27001, SOC 2, PCI DSS, HIPAA, NIST."""

    __tablename__ = "framework_control_views"

    view_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    scf_control_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    reporting_framework: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    framework_control_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    framework_control_name: Mapped[str] = mapped_column(String(512), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "scf_control_id",
            "reporting_framework",
            "framework_control_id",
            name="uq_framework_control_view",
        ),
    )


class NormalizedEvidence(Base):
    __tablename__ = "normalized_evidence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    raw_evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_evidence.id"), unique=True, index=True, nullable=True
    )
    evidence_raw_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_raw.evidence_id"), unique=True, index=True, nullable=True
    )
    provider: Mapped[ProviderType] = mapped_column(Enum(ProviderType), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(256), index=True)
    title: Mapped[str] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    normalized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    raw_evidence: Mapped["RawEvidence | None"] = relationship(back_populates="normalized")
    evidence_raw: Mapped["EvidenceRaw | None"] = relationship(back_populates="normalized")
    control_mappings: Mapped[list["ControlMapping"]] = relationship(back_populates="evidence")


class ComplianceControl(Base):
    __tablename__ = "compliance_controls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    framework: Mapped[str] = mapped_column(String(64), index=True)  # e.g. SOC2, ISO27001
    control_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(128))
    cloud_fetchable: Mapped[bool | None] = mapped_column(Boolean, index=True)
    integration_source: Mapped[str | None] = mapped_column(Text)
    cloud_evidence_type: Mapped[str | None] = mapped_column(Text)
    erl_references: Mapped[str | None] = mapped_column(Text)
    evidence_artifacts: Mapped[str | None] = mapped_column(Text)
    required_capabilities: Mapped[list] = mapped_column(JSON, default=list)

    __table_args__ = (UniqueConstraint("framework", "control_id", name="uq_framework_control"),)

    mappings: Mapped[list["ControlMapping"]] = relationship(back_populates="control")
    assessments: Mapped[list["ControlAssessment"]] = relationship(back_populates="control")


class ControlMapping(Base):
    __tablename__ = "control_mappings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("normalized_evidence.id"), index=True, nullable=True
    )
    evidence_normalized_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evidence_normalized.normalized_id"), index=True, nullable=True
    )
    control_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("compliance_controls.id"), index=True)
    rule_mapping_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("control_evidence_mapping.mapping_id"), index=True, nullable=True
    )
    mapping_rule: Mapped[str] = mapped_column(String(256))
    confidence: Mapped[float] = mapped_column(default=1.0)
    mapped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    evidence: Mapped["NormalizedEvidence | None"] = relationship(back_populates="control_mappings")
    evidence_normalized: Mapped["EvidenceNormalized | None"] = relationship(
        back_populates="control_mappings"
    )
    rule_mapping: Mapped["ControlEvidenceMapping | None"] = relationship(
        back_populates="instance_mappings"
    )
    control: Mapped["ComplianceControl"] = relationship(back_populates="mappings")


class ControlAssessment(Base):
    """Evaluated control status for a tenant based on mapped evidence."""

    __tablename__ = "control_assessment"

    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    control_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("compliance_controls.id"), index=True, nullable=False
    )
    status: Mapped[AssessmentStatus] = mapped_column(
        Enum(AssessmentStatus), default=AssessmentStatus.NO_EVIDENCE, nullable=False
    )
    confidence: Mapped[AssessmentConfidence | None] = mapped_column(Enum(AssessmentConfidence))
    coverage_percent: Mapped[float | None] = mapped_column()
    evidence_count: Mapped[int] = mapped_column(default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(default=0, nullable=False)
    last_assessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text)
    confidence_reason: Mapped[str | None] = mapped_column(Text)
    remediation_action: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[list] = mapped_column(JSON, default=list)

    # Legacy fields kept for backward compatibility
    score: Mapped[float | None] = mapped_column()
    assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    control: Mapped["ComplianceControl"] = relationship(back_populates="assessments")

    __table_args__ = (
        UniqueConstraint("tenant_id", "control_id", name="uq_tenant_control_assessment"),
    )

    @property
    def id(self) -> uuid.UUID:
        return self.assessment_id
