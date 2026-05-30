"""Lightweight schema migrations for development."""

from sqlalchemy import inspect, text

from app.db.session import engine


def run_migrations() -> None:
    """Apply incremental schema changes without Alembic."""
    inspector = inspect(engine)
    if not inspector.has_table("integrations"):
        return

    columns = {c["name"] for c in inspector.get_columns("integrations")}

    with engine.begin() as conn:
        if "secret_ref" in columns and "secret_reference" not in columns:
            conn.execute(
                text("ALTER TABLE integrations RENAME COLUMN secret_ref TO secret_reference")
            )

        if "auth_type" not in columns:
            if not _type_exists(conn, "authtype"):
                conn.execute(
                    text(
                        "CREATE TYPE authtype AS ENUM ("
                        "'iam_access_key', 'iam_role', 'service_principal', "
                        "'service_account', 'oauth', 'personal_access_token', "
                        "'github_app', 'api_token', 'certificate', 'workload_identity'"
                        ")"
                    )
                )
            conn.execute(
                text(
                    "ALTER TABLE integrations ADD COLUMN auth_type authtype "
                    "NOT NULL DEFAULT 'service_account'"
                )
            )

        if "last_tested_at" not in columns:
            conn.execute(
                text(
                    "ALTER TABLE integrations ADD COLUMN last_tested_at "
                    "TIMESTAMP WITH TIME ZONE"
                )
            )

        _ensure_provider_enum_value(conn, "google_drive")
        for auth_value in ("github_app", "certificate", "workload_identity"):
            _ensure_auth_enum_value(conn, auth_value)

        _migrate_evidence_jobs_table(conn, inspector)


def _migrate_evidence_jobs_table(conn, inspector) -> None:
    """Rename legacy execution table and add scheduled job columns if needed."""
    has_jobs = inspector.has_table("evidence_jobs")
    has_runs = inspector.has_table("evidence_job_runs")

    if has_jobs:
        job_cols = {c["name"] for c in inspector.get_columns("evidence_jobs")}
        # Legacy execution table: integration_id + status, no scheduled-job fields
        if "frequency" not in job_cols and "integration_id" in job_cols:
            if not has_runs:
                conn.execute(text("ALTER TABLE evidence_jobs RENAME TO evidence_job_runs"))
            else:
                conn.execute(text("DROP TABLE evidence_jobs"))
            inspector = inspect(conn)

    if inspector.has_table("evidence_job_runs"):
        run_cols = {c["name"] for c in inspector.get_columns("evidence_job_runs")}
        if inspector.has_table("evidence_jobs") and "scheduled_job_id" not in run_cols:
            conn.execute(
                text(
                    "ALTER TABLE evidence_job_runs ADD COLUMN scheduled_job_id UUID "
                    "REFERENCES evidence_jobs(id)"
                )
            )
        elif "scheduled_job_id" not in run_cols:
            conn.execute(
                text("ALTER TABLE evidence_job_runs ADD COLUMN scheduled_job_id UUID")
            )
        if "job_type" not in run_cols:
            conn.execute(text("ALTER TABLE evidence_job_runs ADD COLUMN job_type VARCHAR(128)"))

    if inspector.has_table("raw_evidence"):
        raw_cols = {c["name"] for c in inspector.get_columns("raw_evidence")}
        if "job_type" not in raw_cols:
            conn.execute(text("ALTER TABLE raw_evidence ADD COLUMN job_type VARCHAR(128)"))
        if "api_source" not in raw_cols:
            conn.execute(text("ALTER TABLE raw_evidence ADD COLUMN api_source VARCHAR(512)"))
        if "metadata" not in raw_cols:
            conn.execute(text("ALTER TABLE raw_evidence ADD COLUMN metadata JSONB DEFAULT '{}'::jsonb"))

    _migrate_evidence_raw_table(conn, inspector)
    _migrate_normalized_evidence_table(conn, inspector)
    _migrate_evidence_normalized_table(conn, inspector)
    _migrate_compliance_controls_table(conn, inspector)
    _migrate_control_evidence_mapping_table(conn, inspector)
    _migrate_framework_control_views_table(conn, inspector)
    _migrate_control_mappings_table(conn, inspector)
    _migrate_control_assessment_table(conn, inspector)


def _migrate_compliance_controls_table(conn, inspector) -> None:
    if not inspector.has_table("compliance_controls"):
        return
    cols = {c["name"] for c in inspector.get_columns("compliance_controls")}
    if "cloud_fetchable" not in cols:
        conn.execute(text("ALTER TABLE compliance_controls ADD COLUMN cloud_fetchable BOOLEAN"))
    if "integration_source" not in cols:
        conn.execute(text("ALTER TABLE compliance_controls ADD COLUMN integration_source TEXT"))
    if "cloud_evidence_type" not in cols:
        conn.execute(text("ALTER TABLE compliance_controls ADD COLUMN cloud_evidence_type TEXT"))
    if "erl_references" not in cols:
        conn.execute(text("ALTER TABLE compliance_controls ADD COLUMN erl_references TEXT"))
    if "evidence_artifacts" not in cols:
        conn.execute(text("ALTER TABLE compliance_controls ADD COLUMN evidence_artifacts TEXT"))
    if "required_capabilities" not in cols:
        conn.execute(
            text(
                "ALTER TABLE compliance_controls ADD COLUMN required_capabilities "
                "JSONB DEFAULT '[]'::jsonb"
            )
        )


def _ensure_collection_status_enum(conn) -> None:
    if not _type_exists(conn, "collectionstatus"):
        conn.execute(
            text(
                "CREATE TYPE collectionstatus AS ENUM ("
                "'collected', 'stored_externally', 'failed', 'permission_gap'"
                ")"
            )
        )
        return
    result = conn.execute(
        text(
            "SELECT 1 FROM pg_enum e "
            "JOIN pg_type t ON e.enumtypid = t.oid "
            "WHERE t.typname = 'collectionstatus' AND e.enumlabel = 'permission_gap'"
        )
    )
    if not result.fetchone():
        conn.execute(text("ALTER TYPE collectionstatus ADD VALUE 'permission_gap'"))


def _migrate_evidence_raw_table(conn, inspector) -> None:
    _ensure_collection_status_enum(conn)
    if inspector.has_table("evidence_raw"):
        return
    conn.execute(
        text(
            """
            CREATE TABLE evidence_raw (
                evidence_id UUID PRIMARY KEY,
                tenant_id VARCHAR(128) NOT NULL,
                integration_id UUID NOT NULL REFERENCES integrations(id),
                job_run_id UUID REFERENCES evidence_job_runs(id),
                provider providertype NOT NULL,
                evidence_type VARCHAR(256) NOT NULL,
                resource_id VARCHAR(512) NOT NULL,
                account_id VARCHAR(256),
                project_id VARCHAR(256),
                org_id VARCHAR(256),
                repository_id VARCHAR(512),
                api_source VARCHAR(512) NOT NULL,
                raw_payload JSONB,
                payload_hash VARCHAR(64) NOT NULL,
                storage_path VARCHAR(1024),
                collected_at TIMESTAMP WITH TIME ZONE NOT NULL,
                collection_status collectionstatus NOT NULL DEFAULT 'collected',
                error_message TEXT,
                metadata JSONB DEFAULT '{}'::jsonb
            )
            """
        )
    )
    conn.execute(text("CREATE INDEX ix_evidence_raw_tenant_id ON evidence_raw (tenant_id)"))
    conn.execute(
        text("CREATE INDEX ix_evidence_raw_integration_id ON evidence_raw (integration_id)")
    )
    conn.execute(text("CREATE INDEX ix_evidence_raw_payload_hash ON evidence_raw (payload_hash)"))


def _migrate_normalized_evidence_table(conn, inspector) -> None:
    if not inspector.has_table("normalized_evidence"):
        return
    norm_cols = {c["name"] for c in inspector.get_columns("normalized_evidence")}
    if "evidence_raw_id" not in norm_cols:
        conn.execute(
            text(
                "ALTER TABLE normalized_evidence ADD COLUMN evidence_raw_id UUID "
                "REFERENCES evidence_raw(evidence_id)"
            )
        )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_normalized_evidence_raw_id "
                "ON normalized_evidence (evidence_raw_id)"
            )
        )
    if "raw_evidence_id" in norm_cols:
        conn.execute(text("ALTER TABLE normalized_evidence ALTER COLUMN raw_evidence_id DROP NOT NULL"))


def _ensure_normalized_result_enum(conn) -> None:
    if not _type_exists(conn, "normalizedresult"):
        conn.execute(
            text(
                "CREATE TYPE normalizedresult AS ENUM ("
                "'pass', 'fail', 'partial', 'no_evidence'"
                ")"
            )
        )


def _ensure_confidence_level_enum(conn) -> None:
    if not _type_exists(conn, "confidencelevel"):
        conn.execute(
            text(
                "CREATE TYPE confidencelevel AS ENUM ('high', 'medium', 'low')"
            )
        )


def _ensure_severity_level_enum(conn) -> None:
    if not _type_exists(conn, "severitylevel"):
        conn.execute(
            text(
                "CREATE TYPE severitylevel AS ENUM ("
                "'info', 'low', 'medium', 'high', 'critical'"
                ")"
            )
        )


def _migrate_evidence_normalized_table(conn, inspector) -> None:
    if inspector.has_table("evidence_normalized"):
        return
    _ensure_normalized_result_enum(conn)
    _ensure_confidence_level_enum(conn)
    _ensure_severity_level_enum(conn)
    conn.execute(
        text(
            """
            CREATE TABLE evidence_normalized (
                normalized_id UUID PRIMARY KEY,
                evidence_id UUID NOT NULL REFERENCES evidence_raw(evidence_id),
                tenant_id VARCHAR(128) NOT NULL,
                provider providertype NOT NULL,
                control_key VARCHAR(128) NOT NULL,
                evidence_type VARCHAR(256) NOT NULL,
                resource_type VARCHAR(256) NOT NULL,
                resource_id VARCHAR(512) NOT NULL,
                result normalizedresult NOT NULL,
                severity severitylevel NOT NULL DEFAULT 'info',
                confidence confidencelevel NOT NULL,
                collected_at TIMESTAMP WITH TIME ZONE NOT NULL,
                normalized_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
            )
            """
        )
    )
    conn.execute(
        text("CREATE INDEX ix_evidence_normalized_tenant_id ON evidence_normalized (tenant_id)")
    )
    conn.execute(
        text("CREATE INDEX ix_evidence_normalized_evidence_id ON evidence_normalized (evidence_id)")
    )
    conn.execute(
        text("CREATE INDEX ix_evidence_normalized_control_key ON evidence_normalized (control_key)")
    )


def _migrate_control_mappings_table(conn, inspector) -> None:
    if not inspector.has_table("control_mappings"):
        return
    cols = {c["name"] for c in inspector.get_columns("control_mappings")}
    if "evidence_normalized_id" not in cols:
        conn.execute(
            text(
                "ALTER TABLE control_mappings ADD COLUMN evidence_normalized_id UUID "
                "REFERENCES evidence_normalized(normalized_id)"
            )
        )
    if "evidence_id" in cols:
        conn.execute(text("ALTER TABLE control_mappings ALTER COLUMN evidence_id DROP NOT NULL"))
    if "rule_mapping_id" not in cols:
        conn.execute(
            text(
                "ALTER TABLE control_mappings ADD COLUMN rule_mapping_id UUID "
                "REFERENCES control_evidence_mapping(mapping_id)"
            )
        )


def _migrate_control_evidence_mapping_table(conn, inspector) -> None:
    if inspector.has_table("control_evidence_mapping"):
        return
    conn.execute(
        text(
            """
            CREATE TABLE control_evidence_mapping (
                mapping_id UUID PRIMARY KEY,
                control_id VARCHAR(64) NOT NULL,
                framework VARCHAR(64) NOT NULL DEFAULT 'SCF',
                control_name VARCHAR(512) NOT NULL,
                provider providertype,
                evidence_type VARCHAR(128) NOT NULL,
                evaluation_rule VARCHAR(512) NOT NULL,
                required BOOLEAN NOT NULL DEFAULT TRUE,
                weight DOUBLE PRECISION NOT NULL DEFAULT 1.0,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_control_evidence_mapping_rule
                    UNIQUE (control_id, framework, provider, evidence_type)
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX ix_control_evidence_mapping_evidence_type "
            "ON control_evidence_mapping (evidence_type)"
        )
    )


def _migrate_framework_control_views_table(conn, inspector) -> None:
    if inspector.has_table("framework_control_views"):
        return
    conn.execute(
        text(
            """
            CREATE TABLE framework_control_views (
                view_id UUID PRIMARY KEY,
                scf_control_id VARCHAR(64) NOT NULL,
                reporting_framework VARCHAR(64) NOT NULL,
                framework_control_id VARCHAR(128) NOT NULL,
                framework_control_name VARCHAR(512) NOT NULL,
                CONSTRAINT uq_framework_control_view
                    UNIQUE (scf_control_id, reporting_framework, framework_control_id)
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX ix_framework_control_views_scf "
            "ON framework_control_views (scf_control_id)"
        )
    )
    conn.execute(
        text(
            "CREATE INDEX ix_framework_control_views_framework "
            "ON framework_control_views (reporting_framework)"
        )
    )


def _ensure_assessment_status_enum(conn) -> None:
    if not _type_exists(conn, "assessmentstatus"):
        conn.execute(
            text(
                "CREATE TYPE assessmentstatus AS ENUM ("
                "'pass', 'fail', 'partial', 'no_evidence', "
                "'manual_review_required', 'not_applicable'"
                ")"
            )
        )
        return
    for value in ("no_evidence", "manual_review_required"):
        _ensure_assessment_enum_value(conn, value)


def _ensure_assessment_enum_value(conn, value: str) -> None:
    if not _type_exists(conn, "assessmentstatus"):
        return
    result = conn.execute(
        text(
            "SELECT 1 FROM pg_enum e "
            "JOIN pg_type t ON e.enumtypid = t.oid "
            "WHERE t.typname = 'assessmentstatus' AND e.enumlabel = :value"
        ),
        {"value": value},
    )
    if result.first() is None:
        conn.execute(text(f"ALTER TYPE assessmentstatus ADD VALUE '{value}'"))


def _ensure_assessment_confidence_enum(conn) -> None:
    if not _type_exists(conn, "assessmentconfidence"):
        conn.execute(
            text("CREATE TYPE assessmentconfidence AS ENUM ('high', 'medium', 'low')")
        )


def _migrate_control_assessment_table(conn, inspector) -> None:
    has_legacy = inspector.has_table("control_assessments")
    has_new = inspector.has_table("control_assessment")

    if has_legacy and not has_new:
        conn.execute(text("ALTER TABLE control_assessments RENAME TO control_assessment"))
        inspector = inspect(conn)
        cols = {c["name"] for c in inspector.get_columns("control_assessment")}
        if "id" in cols:
            conn.execute(text("ALTER TABLE control_assessment RENAME COLUMN id TO assessment_id"))

    if not inspector.has_table("control_assessment"):
        _ensure_assessment_status_enum(conn)
        _ensure_assessment_confidence_enum(conn)
        conn.execute(
            text(
                """
                CREATE TABLE control_assessment (
                    assessment_id UUID PRIMARY KEY,
                    tenant_id VARCHAR(128) NOT NULL,
                    control_id UUID NOT NULL REFERENCES compliance_controls(id),
                    status assessmentstatus NOT NULL DEFAULT 'no_evidence',
                    confidence assessmentconfidence,
                    coverage_percent DOUBLE PRECISION,
                    evidence_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    last_assessed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
                    reason TEXT,
                    confidence_reason TEXT,
                    remediation_action TEXT,
                    findings JSONB DEFAULT '[]'::jsonb,
                    score DOUBLE PRECISION,
                    assessed_at TIMESTAMP WITH TIME ZONE,
                    CONSTRAINT uq_tenant_control_assessment UNIQUE (tenant_id, control_id)
                )
                """
            )
        )
        conn.execute(
            text("CREATE INDEX ix_control_assessment_tenant_id ON control_assessment (tenant_id)")
        )
        return

    _ensure_assessment_status_enum(conn)
    _ensure_assessment_confidence_enum(conn)
    cols = {c["name"] for c in inspector.get_columns("control_assessment")}
    if "assessment_id" not in cols and "id" in cols:
        conn.execute(text("ALTER TABLE control_assessment RENAME COLUMN id TO assessment_id"))
    if "confidence" not in cols:
        conn.execute(
            text("ALTER TABLE control_assessment ADD COLUMN confidence assessmentconfidence")
        )
    if "coverage_percent" not in cols:
        conn.execute(text("ALTER TABLE control_assessment ADD COLUMN coverage_percent DOUBLE PRECISION"))
    if "failed_count" not in cols:
        conn.execute(
            text("ALTER TABLE control_assessment ADD COLUMN failed_count INTEGER NOT NULL DEFAULT 0")
        )
    if "last_assessed_at" not in cols:
        conn.execute(
            text(
                "ALTER TABLE control_assessment ADD COLUMN last_assessed_at "
                "TIMESTAMP WITH TIME ZONE"
            )
        )
        conn.execute(
            text(
                "UPDATE control_assessment SET last_assessed_at = assessed_at "
                "WHERE last_assessed_at IS NULL AND assessed_at IS NOT NULL"
            )
        )
    if "reason" not in cols:
        conn.execute(text("ALTER TABLE control_assessment ADD COLUMN reason TEXT"))
    if "confidence_reason" not in cols:
        conn.execute(text("ALTER TABLE control_assessment ADD COLUMN confidence_reason TEXT"))
    if "remediation_action" not in cols:
        conn.execute(text("ALTER TABLE control_assessment ADD COLUMN remediation_action TEXT"))


def _ensure_auth_enum_value(conn, value: str) -> None:
    if not _type_exists(conn, "authtype"):
        return
    result = conn.execute(
        text(
            "SELECT 1 FROM pg_enum e "
            "JOIN pg_type t ON e.enumtypid = t.oid "
            "WHERE t.typname = 'authtype' AND e.enumlabel = :value"
        ),
        {"value": value},
    )
    if result.first() is None:
        conn.execute(text(f"ALTER TYPE authtype ADD VALUE '{value}'"))


def _type_exists(conn, type_name: str) -> bool:
    result = conn.execute(
        text("SELECT 1 FROM pg_type WHERE typname = :name"),
        {"name": type_name},
    )
    return result.first() is not None


def _ensure_provider_enum_value(conn, value: str) -> None:
    if not _type_exists(conn, "providertype"):
        return
    result = conn.execute(
        text(
            "SELECT 1 FROM pg_enum e "
            "JOIN pg_type t ON e.enumtypid = t.oid "
            "WHERE t.typname = 'providertype' AND e.enumlabel = :value"
        ),
        {"value": value},
    )
    if result.first() is None:
        conn.execute(text(f"ALTER TYPE providertype ADD VALUE '{value}'"))
