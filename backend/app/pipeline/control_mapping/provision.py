"""Provision SCF control library from matrix or legacy seed."""

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.scf.import_matrix import import_scf_matrix, resolve_matrix_path

logger = logging.getLogger(__name__)


def provision_control_library(db: Session) -> None:
    """Load SCF controls from Excel matrix when available; otherwise legacy seed."""
    from app.db.models import ComplianceControl
    from app.scf.capabilities import SCF_FRAMEWORK

    matrix_path = resolve_matrix_path(get_settings().scf_matrix_path)
    existing = (
        db.query(ComplianceControl)
        .filter(ComplianceControl.framework == SCF_FRAMEWORK)
        .count()
    )
    if matrix_path.exists():
        if existing >= 1400:
            logger.info("SCF catalog already loaded (%d controls), skipping re-import", existing)
            return
        summary = import_scf_matrix(db, matrix_path)
        logger.info("SCF control library loaded from matrix: %s", summary)
        return

    if existing > 0:
        logger.info("SCF catalog has %d controls; matrix file missing at %s", existing, matrix_path)
        return

    logger.warning("SCF matrix not found at %s — using legacy seed", matrix_path)
    from app.pipeline.control_mapping.provision_legacy import provision_legacy_seed

    provision_legacy_seed(db)
