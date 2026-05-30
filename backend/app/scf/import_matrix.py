"""Import SCF 2026 Evidence Cloud Matrix from Excel into the database."""

from __future__ import annotations

import logging
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import ComplianceControl, ControlEvidenceMapping, FrameworkControlView
from app.scf.capabilities import (
    CAPABILITY_JOBS,
    SCF_FRAMEWORK,
    evidence_type_for,
    providers_for_control,
    resolve_capabilities,
)

logger = logging.getLogger(__name__)

MATRIX_SHEET = "SCF Controls - Evidence Matrix"
HEADER_ROW = 2
DATA_START_ROW = 3


def resolve_matrix_path(path: str | Path | None = None) -> Path:
    if path:
        candidate = Path(path)
    else:
        settings = get_settings()
        candidate = Path(settings.scf_matrix_path)
    if not candidate.is_absolute():
        backend_root = Path(__file__).resolve().parents[2]
        candidate = backend_root / candidate
    return candidate


def import_scf_matrix(db: Session, path: str | Path | None = None) -> dict:
    """
    Load all SCF controls from the Excel matrix.

    Returns summary counts: controls, fetchable, mappings, framework_views.
    """
    matrix_path = resolve_matrix_path(path)
    if not matrix_path.exists():
        raise FileNotFoundError(f"SCF matrix not found: {matrix_path}")

    wb = load_workbook(matrix_path, read_only=True, data_only=True)
    ws = wb[MATRIX_SHEET]

    controls_upserted = 0
    mappings_upserted = 0
    views_upserted = 0
    fetchable_count = 0

    for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
        if not row or not row[0]:
            continue
        control_id = str(row[0]).strip()
        if not control_id or control_id.lower().startswith("scf"):
            continue

        domain = _cell(row, 1)
        title = _cell(row, 2)
        description = _cell(row, 3)
        erl_refs = _cell(row, 4)
        artifacts = _cell(row, 5)
        fetchable_raw = _cell(row, 6)
        integration_source = _cell(row, 7)
        cloud_evidence_type = _cell(row, 8)

        cloud_fetchable = str(fetchable_raw or "").strip().lower() in ("yes", "true", "1")
        if cloud_fetchable:
            fetchable_count += 1
        capabilities = resolve_capabilities(integration_source) if cloud_fetchable else []

        control = (
            db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == SCF_FRAMEWORK,
                ComplianceControl.control_id == control_id,
            )
            .first()
        )
        if control:
            control.title = title or control.title
            control.description = description
            control.category = domain
            control.cloud_fetchable = cloud_fetchable
            control.integration_source = integration_source
            control.cloud_evidence_type = cloud_evidence_type
            control.erl_references = erl_refs
            control.evidence_artifacts = artifacts
            control.required_capabilities = capabilities
        else:
            control = ComplianceControl(
                framework=SCF_FRAMEWORK,
                control_id=control_id,
                title=title or control_id,
                description=description,
                category=domain,
                cloud_fetchable=cloud_fetchable,
                integration_source=integration_source,
                cloud_evidence_type=cloud_evidence_type,
                erl_references=erl_refs,
                evidence_artifacts=artifacts,
                required_capabilities=capabilities,
            )
            db.add(control)
        controls_upserted += 1

        if cloud_fetchable and capabilities:
            mappings_upserted += _upsert_evidence_mappings(
                db,
                control_id=control_id,
                control_name=title or control_id,
                integration_source=integration_source,
                cloud_evidence_type=cloud_evidence_type or "",
                capabilities=capabilities,
            )

        views_upserted += _upsert_framework_views(db, control_id, title or control_id, row)

    db.flush()
    wb.close()
    db.commit()

    summary = {
        "matrix_path": str(matrix_path),
        "controls_upserted": controls_upserted,
        "cloud_fetchable": fetchable_count,
        "evidence_mappings_upserted": mappings_upserted,
        "framework_views_upserted": views_upserted,
    }
    logger.info("SCF matrix imported: %s", summary)
    return summary


def _cell(row: tuple, index: int) -> str | None:
    if index >= len(row):
        return None
    value = row[index]
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _upsert_evidence_mappings(
    db: Session,
    *,
    control_id: str,
    control_name: str,
    integration_source: str | None,
    cloud_evidence_type: str,
    capabilities: list[str],
) -> int:
    count = 0
    providers = providers_for_control(integration_source, capabilities)
    for provider in providers:
        for capability in capabilities:
            if (capability, provider) not in CAPABILITY_JOBS:
                continue
            evidence_type = evidence_type_for(capability)
            exists = (
                db.query(ControlEvidenceMapping)
                .filter(
                    ControlEvidenceMapping.framework == SCF_FRAMEWORK,
                    ControlEvidenceMapping.control_id == control_id,
                    ControlEvidenceMapping.provider == provider,
                    ControlEvidenceMapping.evidence_type == evidence_type,
                )
                .first()
            )
            rule = cloud_evidence_type or f"Collect {capability} evidence from {provider.value}"
            if exists:
                exists.evaluation_rule = rule
                exists.control_name = control_name
                continue
            db.add(
                ControlEvidenceMapping(
                    control_id=control_id,
                    framework=SCF_FRAMEWORK,
                    control_name=control_name,
                    provider=provider,
                    evidence_type=evidence_type,
                    evaluation_rule=rule,
                    required=True,
                    weight=1.0,
                )
            )
            count += 1
    return count


def _upsert_framework_views(
    db: Session,
    control_id: str,
    control_name: str,
    row: tuple,
) -> int:
    from app.scf.capabilities import FRAMEWORK_COLUMNS

    count = 0
    for col_index, framework in FRAMEWORK_COLUMNS.items():
        raw = _cell(row, col_index)
        if not raw:
            continue
        for part in raw.replace("\n", ",").split(","):
            fw_id = part.strip()
            if not fw_id or fw_id.lower() == "none":
                continue
            exists = (
                db.query(FrameworkControlView)
                .filter(
                    FrameworkControlView.scf_control_id == control_id,
                    FrameworkControlView.reporting_framework == framework,
                    FrameworkControlView.framework_control_id == fw_id,
                )
                .first()
            )
            if exists:
                continue
            db.add(
                FrameworkControlView(
                    scf_control_id=control_id,
                    reporting_framework=framework,
                    framework_control_id=fw_id,
                    framework_control_name=control_name,
                )
            )
            count += 1
    return count
