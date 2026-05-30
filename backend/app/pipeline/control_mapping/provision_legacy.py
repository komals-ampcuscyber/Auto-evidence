"""Legacy hardcoded SCF seed — used only when Excel matrix is unavailable."""

import logging

from sqlalchemy.orm import Session

from app.db.models import ComplianceControl, ControlEvidenceMapping, FrameworkControlView
from app.pipeline.control_mapping.seed import (
    DEFAULT_CONTROL_EVIDENCE_MAPPINGS,
    DEFAULT_FRAMEWORK_VIEWS,
    SCF_CONTROL_DESCRIPTIONS,
    SCF_FRAMEWORK,
)

logger = logging.getLogger(__name__)


def provision_legacy_seed(db: Session) -> None:
    _seed_scf_controls(db)
    _seed_control_evidence_mappings(db)
    _seed_framework_views(db)
    db.commit()
    logger.info("Legacy SCF control library provisioned")


def _seed_scf_controls(db: Session) -> None:
    control_ids = {row[0] for row in DEFAULT_CONTROL_EVIDENCE_MAPPINGS}
    for control_id in control_ids:
        existing = (
            db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == SCF_FRAMEWORK,
                ComplianceControl.control_id == control_id,
            )
            .first()
        )
        if existing:
            continue
        name = next(r[1] for r in DEFAULT_CONTROL_EVIDENCE_MAPPINGS if r[0] == control_id)
        db.add(
            ComplianceControl(
                framework=SCF_FRAMEWORK,
                control_id=control_id,
                title=name,
                description=SCF_CONTROL_DESCRIPTIONS.get(control_id),
                category=_category_for_control(control_id),
                cloud_fetchable=True,
            )
        )
    db.flush()


def _category_for_control(control_id: str) -> str:
    prefix = control_id.split("-")[0] if "-" in control_id else control_id
    return {
        "IAC": "Identification & Authentication",
        "CRY": "Cryptography",
        "MON": "Monitoring",
        "CHG": "Change Management",
        "DAC": "Data Access",
        "POL": "Policy Management",
    }.get(prefix, "General")


def _seed_control_evidence_mappings(db: Session) -> None:
    for row in DEFAULT_CONTROL_EVIDENCE_MAPPINGS:
        control_id, control_name, evidence_type, provider, rule, required, weight = row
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
        if exists:
            continue
        db.add(
            ControlEvidenceMapping(
                control_id=control_id,
                framework=SCF_FRAMEWORK,
                control_name=control_name,
                provider=provider,
                evidence_type=evidence_type,
                evaluation_rule=rule,
                required=required,
                weight=weight,
            )
        )
    db.flush()


def _seed_framework_views(db: Session) -> None:
    for row in DEFAULT_FRAMEWORK_VIEWS:
        scf_id, framework, fw_control_id, fw_name = row
        exists = (
            db.query(FrameworkControlView)
            .filter(
                FrameworkControlView.scf_control_id == scf_id,
                FrameworkControlView.reporting_framework == framework,
                FrameworkControlView.framework_control_id == fw_control_id,
            )
            .first()
        )
        if exists:
            continue
        db.add(
            FrameworkControlView(
                scf_control_id=scf_id,
                reporting_framework=framework,
                framework_control_id=fw_control_id,
                framework_control_name=fw_name,
            )
        )
    db.flush()
