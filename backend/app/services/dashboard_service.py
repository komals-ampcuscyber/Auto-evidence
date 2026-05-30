"""Dashboard view data aggregation for GRACE UI."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import (
    AssessmentStatus,
    CollectionStatus,
    ComplianceControl,
    ControlAssessment,
    ControlMapping,
    EvidenceJobRun,
    EvidenceNormalized,
    EvidenceRaw,
    Integration,
    JobStatus,
    NormalizedResult,
    ProviderType,
)
from sqlalchemy import or_

from app.pipeline.control_mapping.framework_views import get_framework_views
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK
from app.schemas.dashboard_views import (
    ControlDashboardItem,
    ControlDashboardPage,
    EvidenceExplorerItem,
    FailedResourceItem,
    FrameworkMappingItem,
    IntegrationStatusItem,
    ReviewQueueItem,
    ReviewDecisionRequest,
)


class DashboardService:
    def __init__(self, db: Session):
        self.db = db

    def integration_status(self, tenant_id: str) -> list[IntegrationStatusItem]:
        integrations = (
            self.db.query(Integration)
            .filter(Integration.tenant_id == tenant_id)
            .order_by(Integration.provider)
            .all()
        )
        items: list[IntegrationStatusItem] = []
        for integration in integrations:
            failed_syncs = (
                self.db.query(EvidenceJobRun)
                .filter(
                    EvidenceJobRun.integration_id == integration.id,
                    EvidenceJobRun.status == JobStatus.FAILED,
                )
                .count()
            )
            permission_issues = (
                self.db.query(EvidenceRaw)
                .filter(
                    EvidenceRaw.tenant_id == tenant_id,
                    EvidenceRaw.integration_id == integration.id,
                    EvidenceRaw.collection_status == CollectionStatus.PERMISSION_GAP,
                )
                .count()
            )
            items.append(
                IntegrationStatusItem(
                    integration_id=integration.id,
                    provider=integration.provider,
                    name=integration.name,
                    status=integration.status,
                    connected=integration.status.value == "active",
                    last_sync_at=integration.last_sync_at,
                    last_error=integration.last_error,
                    failed_syncs=failed_syncs,
                    permission_issues=permission_issues,
                    evidence_collected=self._evidence_count(integration.id),
                )
            )
        return items

    def control_dashboard(
        self,
        tenant_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        search: str | None = None,
        cloud_fetchable: bool | None = None,
        status: str | None = None,
    ) -> ControlDashboardPage:
        query = (
            self.db.query(ComplianceControl, ControlAssessment)
            .outerjoin(
                ControlAssessment,
                (ControlAssessment.control_id == ComplianceControl.id)
                & (ControlAssessment.tenant_id == tenant_id),
            )
            .filter(ComplianceControl.framework == SCF_FRAMEWORK)
        )
        if search:
            pattern = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    ComplianceControl.control_id.ilike(pattern),
                    ComplianceControl.title.ilike(pattern),
                    ComplianceControl.category.ilike(pattern),
                )
            )
        if cloud_fetchable is not None:
            query = query.filter(ComplianceControl.cloud_fetchable.is_(cloud_fetchable))
        if status:
            if status == "no_evidence":
                query = query.filter(
                    or_(
                        ControlAssessment.status.is_(None),
                        ControlAssessment.status == AssessmentStatus.NO_EVIDENCE,
                    )
                )
            else:
                try:
                    status_enum = AssessmentStatus(status)
                except ValueError:
                    status_enum = None
                if status_enum:
                    query = query.filter(ControlAssessment.status == status_enum)

        total = query.count()
        rows = (
            query.order_by(ComplianceControl.control_id)
            .offset(offset)
            .limit(limit)
            .all()
        )

        items: list[ControlDashboardItem] = []
        for control, assessment in rows:
            framework_mappings = self._framework_mappings(control.control_id)
            if assessment:
                items.append(
                    ControlDashboardItem(
                        control_id=control.control_id,
                        control_name=control.title,
                        framework=control.framework,
                        domain=control.category,
                        cloud_fetchable=control.cloud_fetchable,
                        integration_source=control.integration_source,
                        framework_mappings=framework_mappings,
                        status=assessment.status,
                        evidence_count=assessment.evidence_count,
                        confidence=assessment.confidence.value if assessment.confidence else None,
                        confidence_reason=assessment.confidence_reason,
                        coverage_percent=assessment.coverage_percent,
                        last_assessed_at=assessment.last_assessed_at,
                        reason=assessment.reason,
                        remediation_action=assessment.remediation_action,
                    )
                )
            else:
                default_status = (
                    AssessmentStatus.MANUAL_REVIEW_REQUIRED
                    if control.cloud_fetchable is False
                    else AssessmentStatus.NO_EVIDENCE
                )
                items.append(
                    ControlDashboardItem(
                        control_id=control.control_id,
                        control_name=control.title,
                        framework=control.framework,
                        domain=control.category,
                        cloud_fetchable=control.cloud_fetchable,
                        integration_source=control.integration_source,
                        framework_mappings=framework_mappings,
                        status=default_status,
                        evidence_count=0,
                        confidence=None,
                        confidence_reason=None,
                        coverage_percent=None,
                        last_assessed_at=None,
                        reason=(
                            "Manual evidence required per SCF matrix"
                            if control.cloud_fetchable is False
                            else "Not yet assessed"
                        ),
                        remediation_action=None,
                    )
                )

        summary = self._control_summary(tenant_id)
        return ControlDashboardPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            summary=summary,
        )

    def _control_summary(self, tenant_id: str) -> dict[str, int]:
        controls_total = (
            self.db.query(ComplianceControl)
            .filter(ComplianceControl.framework == SCF_FRAMEWORK)
            .count()
        )
        fetchable_total = (
            self.db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == SCF_FRAMEWORK,
                ComplianceControl.cloud_fetchable.is_(True),
            )
            .count()
        )
        manual_total = (
            self.db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == SCF_FRAMEWORK,
                ComplianceControl.cloud_fetchable.is_(False),
            )
            .count()
        )
        assessed = (
            self.db.query(ControlAssessment)
            .join(ComplianceControl, ControlAssessment.control_id == ComplianceControl.id)
            .filter(
                ControlAssessment.tenant_id == tenant_id,
                ComplianceControl.framework == SCF_FRAMEWORK,
            )
            .count()
        )
        return {
            "controls_total": controls_total,
            "cloud_fetchable": fetchable_total,
            "manual_only": manual_total,
            "assessed": assessed,
        }

    def evidence_explorer(
        self,
        tenant_id: str,
        *,
        control_id: str | None = None,
        provider: str | None = None,
        limit: int = 100,
    ) -> list[EvidenceExplorerItem]:
        id_query = (
            self.db.query(EvidenceNormalized.normalized_id)
            .filter(EvidenceNormalized.tenant_id == tenant_id)
            .order_by(EvidenceNormalized.collected_at.desc())
        )
        if provider:
            try:
                id_query = id_query.filter(
                    EvidenceNormalized.provider == ProviderType(provider)
                )
            except ValueError:
                return []

        normalized_ids = [
            row[0]
            for row in id_query.limit(limit).all()
        ]
        if not normalized_ids:
            return []

        query = (
            self.db.query(EvidenceNormalized, EvidenceRaw, ComplianceControl)
            .join(EvidenceRaw, EvidenceNormalized.evidence_id == EvidenceRaw.evidence_id)
            .outerjoin(
                ControlMapping,
                ControlMapping.evidence_normalized_id == EvidenceNormalized.normalized_id,
            )
            .outerjoin(ComplianceControl, ControlMapping.control_id == ComplianceControl.id)
            .filter(EvidenceNormalized.normalized_id.in_(normalized_ids))
            .order_by(EvidenceNormalized.collected_at.desc())
        )
        if control_id:
            query = query.filter(ComplianceControl.control_id == control_id)

        rows = query.all()
        seen: set[str] = set()
        items: list[EvidenceExplorerItem] = []
        for normalized, raw, control in rows:
            key = str(normalized.normalized_id)
            if key in seen:
                continue
            seen.add(key)
            payload = self._raw_payload_preview(raw)
            items.append(
                EvidenceExplorerItem(
                    normalized_id=normalized.normalized_id,
                    evidence_id=raw.evidence_id,
                    control_id=control.control_id if control else None,
                    control_name=control.title if control else None,
                    evidence_type=normalized.evidence_type,
                    provider=normalized.provider,
                    resource_id=normalized.resource_id or raw.resource_id or "unknown",
                    result=normalized.result,
                    api_source=raw.api_source or "unknown",
                    collection_status=raw.collection_status,
                    raw_evidence_preview=payload,
                    collected_at=normalized.collected_at,
                )
            )
        return items

    def failed_resources(self, tenant_id: str, limit: int = 200) -> list[FailedResourceItem]:
        items: list[FailedResourceItem] = []

        raw_errors = (
            self.db.query(EvidenceRaw)
            .filter(
                EvidenceRaw.tenant_id == tenant_id,
                EvidenceRaw.collection_status.in_(
                    (CollectionStatus.FAILED, CollectionStatus.PERMISSION_GAP)
                ),
            )
            .order_by(EvidenceRaw.collected_at.desc())
            .limit(limit)
            .all()
        )
        for raw in raw_errors:
            items.append(
                FailedResourceItem(
                    resource_id=raw.resource_id,
                    resource_type=raw.evidence_type,
                    provider=raw.provider,
                    reason=raw.error_message or raw.collection_status.value,
                    remediation=self._remediation_for_raw(raw),
                    evidence_type=raw.evidence_type,
                    collected_at=raw.collected_at,
                    source="collection_error",
                )
            )

        failed_norm = (
            self.db.query(EvidenceNormalized, EvidenceRaw)
            .join(EvidenceRaw, EvidenceNormalized.evidence_id == EvidenceRaw.evidence_id)
            .filter(
                EvidenceNormalized.tenant_id == tenant_id,
                EvidenceNormalized.result.in_((NormalizedResult.FAIL, NormalizedResult.PARTIAL)),
            )
            .order_by(EvidenceNormalized.collected_at.desc())
            .limit(limit)
            .all()
        )
        for normalized, raw in failed_norm:
            items.append(
                FailedResourceItem(
                    resource_id=normalized.resource_id,
                    resource_type=normalized.resource_type,
                    provider=normalized.provider,
                    reason=f"Evaluation result: {normalized.result.value}",
                    remediation="Review resource configuration and re-run evidence collection.",
                    evidence_type=normalized.evidence_type,
                    collected_at=normalized.collected_at,
                    source="evaluation",
                )
            )
        return items[:limit]

    def review_queue(self, tenant_id: str) -> list[ReviewQueueItem]:
        assessments = (
            self.db.query(ControlAssessment, ComplianceControl)
            .join(ComplianceControl, ControlAssessment.control_id == ComplianceControl.id)
            .filter(
                ControlAssessment.tenant_id == tenant_id,
                ControlAssessment.status == AssessmentStatus.MANUAL_REVIEW_REQUIRED,
            )
            .order_by(ControlAssessment.last_assessed_at.desc())
            .all()
        )
        items: list[ReviewQueueItem] = []
        for assessment, control in assessments:
            decision = _extract_review_decision(assessment.findings)
            items.append(
                ReviewQueueItem(
                    control_id=control.control_id,
                    control_name=control.title,
                    framework=control.framework,
                    status=assessment.status,
                    reason=assessment.reason,
                    suggested_result=_suggest_review_result(assessment),
                    evidence_count=assessment.evidence_count,
                    evidence_summary=_evidence_summary(assessment.findings),
                    confidence=assessment.confidence.value if assessment.confidence else None,
                    coverage_percent=assessment.coverage_percent,
                    remediation_action=assessment.remediation_action,
                    reviewer_decision=decision.get("decision") if decision else None,
                    reviewer_notes=decision.get("notes") if decision else None,
                    reviewed_at=decision.get("decided_at") if decision else None,
                    last_assessed_at=assessment.last_assessed_at,
                )
            )
        return items

    def submit_review(
        self,
        tenant_id: str,
        scf_control_id: str,
        body: ReviewDecisionRequest,
    ) -> ReviewQueueItem | None:
        control = (
            self.db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == "SCF",
                ComplianceControl.control_id == scf_control_id,
            )
            .first()
        )
        if not control:
            return None

        assessment = (
            self.db.query(ControlAssessment)
            .filter(
                ControlAssessment.tenant_id == tenant_id,
                ControlAssessment.control_id == control.id,
            )
            .first()
        )
        if not assessment:
            return None

        findings = list(assessment.findings or [])
        decision_entry = {
            "decision": body.decision,
            "notes": body.notes,
            "reviewer": body.reviewer,
            "decided_at": datetime.utcnow().isoformat(),
        }
        findings = [f for f in findings if not (isinstance(f, dict) and "manual_review_decision" in f)]
        findings.append({"manual_review_decision": decision_entry})
        assessment.findings = findings

        if body.decision in ("pass", "fail", "partial", "no_evidence"):
            assessment.status = AssessmentStatus(body.decision)
            assessment.reason = f"Manual review decision: {body.decision.replace('_', ' ')}"
            if body.notes:
                assessment.reason += f" — {body.notes}"

        self.db.commit()
        self.db.refresh(assessment)
        queue = self.review_queue(tenant_id)
        return next((q for q in queue if q.control_id == scf_control_id), None)

    def generate_report(self, tenant_id: str, report_type: str) -> tuple[str, str, str]:
        """Return (filename, content_type, content)."""
        if report_type == "evidence_pack":
            data = self._report_evidence_pack(tenant_id)
            filename = f"grace-evidence-pack-{tenant_id}.json"
        elif report_type == "control_assessment":
            data = self._report_control_assessments(tenant_id)
            filename = f"grace-control-assessment-{tenant_id}.json"
        elif report_type == "gap_report":
            data = self._report_gaps(tenant_id)
            filename = f"grace-gap-report-{tenant_id}.json"
        elif report_type == "auditor_evidence":
            data = self._report_auditor_evidence(tenant_id)
            filename = f"grace-auditor-evidence-{tenant_id}.json"
        else:
            raise ValueError(f"Unknown report type: {report_type}")

        content = json.dumps(data, indent=2, default=str)
        return filename, "application/json", content

    def generate_report_csv(self, tenant_id: str, report_type: str) -> tuple[str, str, str]:
        if report_type == "gap_report":
            data = self._report_gaps(tenant_id)
            output = io.StringIO()
            writer = csv.DictWriter(
                output,
                fieldnames=["control_id", "control_name", "status", "reason", "remediation_action"],
            )
            writer.writeheader()
            for row in data.get("gaps", []):
                writer.writerow(row)
            filename = f"grace-gap-report-{tenant_id}.csv"
            return filename, "text/csv", output.getvalue()

        filename, _, content = self.generate_report(tenant_id, report_type)
        return filename.replace(".json", ".csv"), "text/csv", content

    def _evidence_count(self, integration_id: UUID) -> int:
        return (
            self.db.query(EvidenceRaw)
            .filter(EvidenceRaw.integration_id == integration_id)
            .count()
        )

    def _framework_mappings(self, scf_control_id: str) -> list[FrameworkMappingItem]:
        views = get_framework_views(self.db, scf_control_id)
        return [
            FrameworkMappingItem(
                reporting_framework=v.reporting_framework,
                framework_control_id=v.framework_control_id,
                framework_control_name=v.framework_control_name,
            )
            for v in views
        ]

    def _safe_json_preview(self, value, max_len: int = 2000) -> str:
        import math

        def sanitize(obj):
            if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
                return str(obj)
            if isinstance(obj, dict):
                return {str(k): sanitize(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [sanitize(v) for v in obj]
            if isinstance(obj, (datetime, UUID)):
                return obj.isoformat()
            return obj

        try:
            text = json.dumps(sanitize(value), ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(value)
        return text[:max_len] + ("…" if len(text) > max_len else "")

    def _raw_payload_preview(self, raw: EvidenceRaw) -> dict | str | None:
        try:
            if raw.raw_payload:
                payload = (
                    raw.raw_payload.get("payload")
                    if isinstance(raw.raw_payload, dict)
                    else raw.raw_payload
                )
                if isinstance(payload, dict):
                    return self._safe_json_preview(payload)
                if payload is not None:
                    return self._safe_json_preview(payload)
                return None
            if raw.storage_path:
                try:
                    from app.storage.raw_evidence_store import load_envelope

                    envelope = load_envelope(raw)
                    payload = (
                        envelope.get("payload")
                        if isinstance(envelope, dict)
                        else envelope
                    )
                    if isinstance(payload, dict):
                        return self._safe_json_preview(payload)
                except Exception:
                    pass
                return {
                    "storage_path": raw.storage_path,
                    "payload_hash": raw.payload_hash,
                }
            return None
        except Exception:
            return {"error": "Unable to load evidence preview"}

    def _remediation_for_raw(self, raw: EvidenceRaw) -> str:
        from app.pipeline.collection_errors import build_remediation_action

        return build_remediation_action(
            provider=raw.provider,
            evidence_type=raw.evidence_type,
            error_message=raw.error_message,
        )

    def _report_evidence_pack(self, tenant_id: str) -> dict:
        evidence = self.evidence_explorer(tenant_id, limit=5000)
        return {
            "report_type": "evidence_pack",
            "tenant_id": tenant_id,
            "generated_at": datetime.utcnow().isoformat(),
            "evidence_count": len(evidence),
            "evidence": [e.model_dump(mode="json") for e in evidence],
        }

    def _report_control_assessments(self, tenant_id: str) -> dict:
        page = self.control_dashboard(tenant_id, limit=10000, offset=0)
        return {
            "report_type": "control_assessment",
            "tenant_id": tenant_id,
            "generated_at": datetime.utcnow().isoformat(),
            "total_controls": page.total,
            "assessments": [c.model_dump(mode="json") for c in page.items],
        }

    def _report_gaps(self, tenant_id: str) -> dict:
        page = self.control_dashboard(tenant_id, limit=10000, offset=0)
        controls = page.items
        gap_statuses = {
            AssessmentStatus.FAIL,
            AssessmentStatus.PARTIAL,
            AssessmentStatus.NO_EVIDENCE,
            AssessmentStatus.MANUAL_REVIEW_REQUIRED,
        }
        gaps = [
            {
                "control_id": c.control_id,
                "control_name": c.control_name,
                "status": c.status.value,
                "reason": c.reason,
                "remediation_action": c.remediation_action,
                "coverage_percent": c.coverage_percent,
                "confidence": c.confidence,
            }
            for c in controls
            if c.status in gap_statuses
        ]
        failed = self.failed_resources(tenant_id, limit=500)
        return {
            "report_type": "gap_report",
            "tenant_id": tenant_id,
            "generated_at": datetime.utcnow().isoformat(),
            "gap_count": len(gaps),
            "gaps": gaps,
            "failed_resources": [f.model_dump(mode="json") for f in failed],
        }

    def _report_auditor_evidence(self, tenant_id: str) -> dict:
        assessments = (
            self.db.query(ControlAssessment, ComplianceControl)
            .join(ComplianceControl, ControlAssessment.control_id == ComplianceControl.id)
            .filter(ControlAssessment.tenant_id == tenant_id)
            .all()
        )
        packages = []
        for assessment, control in assessments:
            packages.append(
                {
                    "control_id": control.control_id,
                    "control_name": control.title,
                    "framework": control.framework,
                    "framework_mappings": [m.model_dump() for m in self._framework_mappings(control.control_id)],
                    "status": assessment.status.value,
                    "confidence": assessment.confidence.value if assessment.confidence else None,
                    "coverage_percent": assessment.coverage_percent,
                    "evidence_count": assessment.evidence_count,
                    "last_assessed_at": assessment.last_assessed_at.isoformat(),
                    "findings": assessment.findings,
                }
            )
        return {
            "report_type": "auditor_evidence",
            "tenant_id": tenant_id,
            "generated_at": datetime.utcnow().isoformat(),
            "controls": packages,
        }


def _extract_review_decision(findings: list | None) -> dict | None:
    if not findings:
        return None
    for entry in findings:
        if isinstance(entry, dict) and "manual_review_decision" in entry:
            return entry["manual_review_decision"]
    return None


def _suggest_review_result(assessment: ControlAssessment) -> str:
    if assessment.failed_count == 0 and assessment.evidence_count > 0:
        return "pass"
    if assessment.failed_count > 0:
        return "fail"
    return "no_evidence"


def _evidence_summary(findings: list | None) -> str:
    if not findings:
        return "No evidence lineage available."
    chains = [f for f in findings if isinstance(f, dict) and "evidence_type" in f]
    if not chains:
        return "Assessment metadata only — re-run collection for full lineage."
    types = sorted({c.get("evidence_type", "unknown") for c in chains})
    return f"{len(chains)} evidence item(s): {', '.join(types[:5])}" + (
        f" (+{len(types) - 5} more)" if len(types) > 5 else ""
    )
