"""Build unified compliance and evidence reports with raw evidence lineage."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import (
    AssessmentStatus,
    ComplianceControl,
    ControlAssessment,
    ControlMapping,
    EvidenceNormalized,
    EvidenceRaw,
)
from app.pipeline.control_mapping.framework_views import get_framework_views
from app.services.dashboard_service import DashboardService


GAP_STATUSES = {
    AssessmentStatus.FAIL,
    AssessmentStatus.PARTIAL,
    AssessmentStatus.NO_EVIDENCE,
    AssessmentStatus.MANUAL_REVIEW_REQUIRED,
}


class ComplianceReportBuilder:
    """Assemble tenant compliance reports with traceable evidence lineage."""

    def __init__(self, db: Session):
        self.db = db
        self.dashboard = DashboardService(db)

    def build(self, tenant_id: str, report_type: str = "compliance_report") -> dict:
        generated_at = datetime.utcnow()
        integrations = self.dashboard.integration_status(tenant_id)
        controls_page = self.dashboard.control_dashboard(tenant_id, limit=10000, offset=0)
        controls = controls_page.items
        failed_resources = self.dashboard.failed_resources(tenant_id, limit=500)
        manual_review = self.dashboard.review_queue(tenant_id)

        assessments = (
            self.db.query(ControlAssessment, ComplianceControl)
            .join(ComplianceControl, ControlAssessment.control_id == ComplianceControl.id)
            .filter(ControlAssessment.tenant_id == tenant_id)
            .order_by(ComplianceControl.control_id)
            .all()
        )

        control_packages = []
        lineage_rows = []
        for assessment, compliance in assessments:
            findings = _extract_evidence_findings(assessment.findings)
            package = {
                "control_id": compliance.control_id,
                "control_name": compliance.title,
                "framework": compliance.framework,
                "framework_mappings": [
                    {
                        "reporting_framework": v.reporting_framework,
                        "framework_control_id": v.framework_control_id,
                        "framework_control_name": v.framework_control_name,
                    }
                    for v in get_framework_views(self.db, compliance.control_id)
                ],
                "status": assessment.status.value,
                "confidence": assessment.confidence.value if assessment.confidence else None,
                "confidence_reason": assessment.confidence_reason,
                "coverage_percent": assessment.coverage_percent,
                "evidence_count": assessment.evidence_count,
                "failed_count": assessment.failed_count,
                "reason": assessment.reason,
                "remediation_action": assessment.remediation_action,
                "last_assessed_at": assessment.last_assessed_at.isoformat(),
                "evidence_findings": findings,
            }
            control_packages.append(package)
            for finding in findings:
                lineage_rows.append(_flatten_lineage(compliance.control_id, compliance.title, finding))

        if not lineage_rows:
            lineage_rows.extend(_lineage_from_database(self.db, tenant_id))

        failed_controls = [c for c in control_packages if c["status"] in {s.value for s in GAP_STATUSES}]
        recommendations = _build_recommendations(control_packages, failed_resources, manual_review)

        assessment_date = _latest_assessment_date(controls)

        report = {
            "report_metadata": {
                "report_type": report_type,
                "tenant_id": tenant_id,
                "tenant_name": _format_tenant_name(tenant_id),
                "assessment_date": assessment_date,
                "generated_at": generated_at.isoformat(),
                "generator": "GRACE Compliance Platform",
            },
            "provider_integrations": [i.model_dump(mode="json") for i in integrations],
            "summary": {
                "total_controls": len(controls),
                "pass_count": sum(1 for c in controls if c.status == AssessmentStatus.PASS),
                "fail_count": sum(1 for c in controls if c.status == AssessmentStatus.FAIL),
                "partial_count": sum(1 for c in controls if c.status == AssessmentStatus.PARTIAL),
                "no_evidence_count": sum(1 for c in controls if c.status == AssessmentStatus.NO_EVIDENCE),
                "manual_review_count": sum(1 for c in controls if c.status == AssessmentStatus.MANUAL_REVIEW_REQUIRED),
                "not_applicable_count": sum(1 for c in controls if c.status == AssessmentStatus.NOT_APPLICABLE),
                "total_evidence_items": sum(c.evidence_count for c in controls),
                "connected_providers": sum(1 for i in integrations if i.connected),
            },
            "control_status": [c.model_dump(mode="json") for c in controls],
            "controls": control_packages,
            "evidence_summary": {
                "total_lineage_items": len(lineage_rows),
                "lineage": lineage_rows,
            },
            "failed_controls": failed_controls,
            "manual_review_items": [m.model_dump(mode="json") for m in manual_review],
            "failed_resources": [f.model_dump(mode="json") for f in failed_resources],
            "recommendations": recommendations,
        }

        return _filter_report(report, report_type)

    def build_evidence_package(self, tenant_id: str) -> dict:
        """JSON evidence package with full raw evidence references."""
        base = self.build(tenant_id, report_type="evidence_pack")
        evidence = self.dashboard.evidence_explorer(tenant_id, limit=5000)
        base["evidence_items"] = [e.model_dump(mode="json") for e in evidence]
        base["report_metadata"]["item_count"] = len(evidence)
        return base


def _extract_evidence_findings(findings: list | None) -> list[dict]:
    if not findings:
        return []
    result = []
    for entry in findings:
        if not isinstance(entry, dict):
            continue
        if "evidence_type" not in entry:
            continue
        raw = entry.get("raw_evidence") or {}
        result.append(
            {
                "normalized_id": entry.get("normalized_id"),
                "evidence_type": entry.get("evidence_type"),
                "resource_type": entry.get("resource_type"),
                "resource_id": entry.get("resource_id"),
                "provider": entry.get("provider"),
                "result": entry.get("result"),
                "confidence": entry.get("confidence"),
                "passed": entry.get("passed"),
                "required": entry.get("required"),
                "evaluation_rule": entry.get("evaluation_rule"),
                "collected_at": entry.get("collected_at"),
                "raw_evidence_reference": {
                    "evidence_id": raw.get("evidence_id"),
                    "api_source": raw.get("api_source"),
                    "payload_hash": raw.get("payload_hash"),
                    "storage_path": raw.get("storage_path"),
                    "collection_status": raw.get("collection_status"),
                    "collected_at": raw.get("collected_at"),
                    "has_inline_payload": raw.get("has_inline_payload"),
                    "error_message": raw.get("error_message"),
                }
                if raw
                else None,
            }
        )
    return result


def _flatten_lineage(control_id: str, control_name: str, finding: dict) -> dict:
    raw_ref = finding.get("raw_evidence_reference") or {}
    return {
        "control_id": control_id,
        "control_name": control_name,
        "normalized_id": finding.get("normalized_id"),
        "evidence_type": finding.get("evidence_type"),
        "resource_id": finding.get("resource_id"),
        "provider": finding.get("provider"),
        "result": finding.get("result"),
        "passed": finding.get("passed"),
        "raw_evidence_id": raw_ref.get("evidence_id"),
        "api_source": raw_ref.get("api_source"),
        "payload_hash": raw_ref.get("payload_hash"),
        "storage_path": raw_ref.get("storage_path"),
        "collection_status": raw_ref.get("collection_status"),
    }


def _build_recommendations(control_packages, failed_resources, manual_review) -> list[dict]:
    recs: list[dict] = []
    seen: set[str] = set()

    for control in control_packages:
        action = control.get("remediation_action")
        if action and action not in seen:
            seen.add(action)
            recs.append(
                {
                    "priority": "high" if control["status"] in ("fail", "manual_review_required") else "medium",
                    "control_id": control["control_id"],
                    "control_name": control["control_name"],
                    "recommendation": action,
                    "reason": control.get("reason"),
                }
            )

    for item in manual_review:
        if item.remediation_action and item.remediation_action not in seen:
            seen.add(item.remediation_action)
            recs.append(
                {
                    "priority": "high",
                    "control_id": item.control_id,
                    "control_name": item.control_name,
                    "recommendation": item.remediation_action,
                    "reason": item.reason,
                }
            )

    for resource in failed_resources[:20]:
        if resource.remediation not in seen:
            seen.add(resource.remediation)
            recs.append(
                {
                    "priority": "medium",
                    "control_id": None,
                    "control_name": None,
                    "recommendation": resource.remediation,
                    "reason": resource.reason,
                    "provider": resource.provider.value,
                    "resource_id": resource.resource_id,
                }
            )

    return recs


def _latest_assessment_date(controls) -> str | None:
    dates = [c.last_assessed_at for c in controls if c.last_assessed_at]
    if not dates:
        return None
    return max(dates).isoformat()


def _format_tenant_name(tenant_id: str) -> str:
    return tenant_id.replace("-", " ").replace("_", " ").title()


def _lineage_from_database(db: Session, tenant_id: str) -> list[dict]:
    rows = (
        db.query(EvidenceNormalized, EvidenceRaw, ComplianceControl)
        .join(EvidenceRaw, EvidenceNormalized.evidence_id == EvidenceRaw.evidence_id)
        .outerjoin(
            ControlMapping,
            ControlMapping.evidence_normalized_id == EvidenceNormalized.normalized_id,
        )
        .outerjoin(ComplianceControl, ControlMapping.control_id == ComplianceControl.id)
        .filter(EvidenceNormalized.tenant_id == tenant_id)
        .limit(5000)
        .all()
    )
    lineage = []
    for normalized, raw, control in rows:
        finding = {
            "normalized_id": str(normalized.normalized_id),
            "evidence_type": normalized.evidence_type,
            "resource_id": normalized.resource_id,
            "provider": normalized.provider.value,
            "result": normalized.result.value,
            "passed": normalized.result.value == "pass",
            "raw_evidence_reference": {
                "evidence_id": str(raw.evidence_id),
                "api_source": raw.api_source,
                "payload_hash": raw.payload_hash,
                "storage_path": raw.storage_path,
                "collection_status": raw.collection_status.value,
                "collected_at": raw.collected_at.isoformat(),
            },
        }
        lineage.append(
            _flatten_lineage(
                control.control_id if control else "unmapped",
                control.title if control else "Unmapped",
                finding,
            )
        )
    return lineage


def _filter_report(report: dict, report_type: str) -> dict:
    if report_type == "evidence_pack":
        return {
            "report_metadata": report["report_metadata"],
            "provider_integrations": report["provider_integrations"],
            "evidence_summary": report["evidence_summary"],
            "controls": report["controls"],
            "recommendations": report["recommendations"],
        }
    if report_type == "control_assessment":
        return {
            "report_metadata": report["report_metadata"],
            "summary": report["summary"],
            "control_status": report["control_status"],
            "controls": report["controls"],
        }
    if report_type == "gap_report":
        return {
            "report_metadata": report["report_metadata"],
            "summary": report["summary"],
            "failed_controls": report["failed_controls"],
            "failed_resources": report["failed_resources"],
            "manual_review_items": report["manual_review_items"],
            "recommendations": report["recommendations"],
        }
    if report_type == "auditor_evidence":
        return {
            "report_metadata": report["report_metadata"],
            "provider_integrations": report["provider_integrations"],
            "summary": report["summary"],
            "controls": report["controls"],
            "evidence_summary": report["evidence_summary"],
            "recommendations": report["recommendations"],
        }
    return report
