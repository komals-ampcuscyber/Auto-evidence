"""Matrix-driven control evidence collection agent."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.db.models import (
    ComplianceControl,
    Integration,
    IntegrationStatus,
)
from app.pipeline.assessment import ControlAssessmentEngine
from app.pipeline.control_mapping import ControlMappingEngine
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK
from app.pipeline.evidence_pipeline import NormalizationEngine
from app.scf.capabilities import job_type_for, provider_mentioned
from app.scf.fetch_dispatcher import fetch_capability
from app.storage import RawEvidenceStore

logger = logging.getLogger(__name__)


class ControlEvidenceAgent:
    """
    Drives the control catalog from live API evidence:
    1. Fetch from connected integrations (per matrix capability)
    2. Store → normalize → map to control IDs
    3. Assess tenant (pass / fail / partial / no_evidence / manual-only)
    """

    def __init__(self, db: Session):
        self.db = db
        self.raw_store = RawEvidenceStore(db)
        self.normalizer = NormalizationEngine(db)
        self.mapper = ControlMappingEngine(db)
        self.assessor = ControlAssessmentEngine(db)

    def run_tenant_pass(self, tenant_id: str) -> dict:
        integrations = (
            self.db.query(Integration)
            .filter(
                Integration.tenant_id == tenant_id,
                Integration.status == IntegrationStatus.ACTIVE,
            )
            .all()
        )
        controls = (
            self.db.query(ComplianceControl)
            .filter(ComplianceControl.framework == SCF_FRAMEWORK)
            .order_by(ComplianceControl.control_id)
            .all()
        )
        if not controls:
            return {"error": "No SCF controls loaded. Import the matrix first.", "fetches": 0}

        # Build deduplicated fetch plan: (integration_id, capability) -> control_ids
        fetch_plan: dict[tuple[UUID, str], set[str]] = defaultdict(set)
        manual_count = 0
        skipped_no_integration = 0

        for control in controls:
            if control.cloud_fetchable is False:
                manual_count += 1
                continue
            capabilities = control.required_capabilities or []
            if not capabilities:
                skipped_no_integration += 1
                continue

            matched = False
            for integration in integrations:
                source = control.integration_source or ""
                if not provider_mentioned(source, integration.provider):
                    continue
                for capability in capabilities:
                    if not job_type_for(capability, integration.provider):
                        continue
                    fetch_plan[(integration.id, capability)].add(control.control_id)
                    matched = True
            if not matched:
                skipped_no_integration += 1

        run_id = uuid4()
        fetch_runs = 0
        raw_items_stored = 0

        for (integration_id, capability), control_ids in fetch_plan.items():
            integration = next(i for i in integrations if i.id == integration_id)
            try:
                raw_items = fetch_capability(
                    integration,
                    capability,
                    run_id=str(run_id),
                    target_controls=sorted(control_ids),
                    db=self.db,
                )
            except Exception as exc:
                logger.exception(
                    "Fetch failed tenant=%s integration=%s capability=%s",
                    tenant_id,
                    integration_id,
                    capability,
                )
                continue

            if not raw_items:
                continue

            fetch_runs += 1
            stored = self.raw_store.store_batch(
                tenant_id=tenant_id,
                integration_id=integration.id,
                job_run_id=None,
                provider=integration.provider,
                items=raw_items,
                job_type=f"scf:{capability}",
                config=integration.config,
            )
            raw_items_stored += len(stored)
            normalized = self.normalizer.normalize_batch(stored)
            for record in normalized:
                self.mapper.map_normalized(record, target_controls=sorted(control_ids))

        assessments = self.assessor.assess_tenant(tenant_id)
        self.db.commit()

        return {
            "tenant_id": tenant_id,
            "controls_total": len(controls),
            "manual_controls": manual_count,
            "skipped_no_integration": skipped_no_integration,
            "fetch_batches": fetch_runs,
            "raw_items_stored": raw_items_stored,
            "assessments_updated": len(assessments),
            "completed_at": datetime.utcnow().isoformat(),
        }
