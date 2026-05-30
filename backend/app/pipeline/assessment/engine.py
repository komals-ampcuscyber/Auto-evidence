"""Control assessment engine — evaluate mapped evidence and calculate control status."""

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    AssessmentConfidence,
    AssessmentStatus,
    ComplianceControl,
    ControlAssessment,
    ControlEvidenceMapping,
    ControlMapping,
    CollectionStatus,
    EvidenceNormalized,
    EvidenceRaw,
    Integration,
    IntegrationStatus,
    NormalizedResult,
    ProviderType,
)
from app.pipeline.assessment.lineage import build_evidence_chain
from app.pipeline.assessment.logic import AssessmentOutcome, determine_status, evaluate_evidence_item
from app.pipeline.assessment.scoring import (
    ScoredEvidenceItem,
    compute_confidence_score,
    compute_coverage_score,
)
from app.pipeline.collection_errors import collection_error_record
from app.pipeline.control_mapping.engine import evaluate_against_rule
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK
from app.platform.governance import enforce_assessment_lineage, enforce_process_control_review


class ControlAssessmentEngine:
    """
    Evaluate mapped evidence per SCF control and persist control_assessment records.

    Computes environment coverage (% of resources evaluated) and assessment confidence
    (reliability based on API success, freshness, coverage, and result quality).
    """

    def __init__(self, db: Session):
        self.db = db

    def assess_tenant(self, tenant_id: str) -> list[ControlAssessment]:
        # Serialize tenant-wide assessment updates to avoid deadlocks when multiple
        # Celery workers fetch evidence and assess concurrently.
        lock_key = abs(hash(f"grace-assess:{tenant_id}")) % (2**31)
        self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})

        controls = (
            self.db.query(ComplianceControl)
            .filter(ComplianceControl.framework == SCF_FRAMEWORK)
            .all()
        )
        integration_status = self._integration_status_by_provider(tenant_id)
        tenant_providers = self._active_providers(integration_status)
        assessments = []
        for control in controls:
            assessment = self.assess_control(
                tenant_id,
                control,
                tenant_providers,
                integration_status,
            )
            assessments.append(assessment)
        self.db.commit()
        return assessments

    def assess_control(
        self,
        tenant_id: str,
        control: ComplianceControl,
        tenant_providers: set | None = None,
        integration_status: dict[ProviderType, IntegrationStatus] | None = None,
    ) -> ControlAssessment:
        if integration_status is None:
            integration_status = self._integration_status_by_provider(tenant_id)
        if tenant_providers is None:
            tenant_providers = self._active_providers(integration_status)

        if control.cloud_fetchable is False:
            now = datetime.utcnow()
            artifacts = control.evidence_artifacts or "See SCF matrix evidence artifacts"
            outcome = AssessmentOutcome(
                status=AssessmentStatus.MANUAL_REVIEW_REQUIRED,
                confidence=AssessmentConfidence.HIGH,
                coverage_percent=None,
                evidence_count=0,
                failed_count=0,
                reason=f"Manual evidence required (not cloud-fetchable). Artifacts: {artifacts}",
                confidence_reason="SCF matrix marks this control as manual-only",
                remediation_action="Upload or link manual evidence artifacts per SCF ERL references",
            )
            return self._persist_assessment(
                tenant_id=tenant_id,
                control=control,
                outcome=outcome,
                findings=[{"manual_control": True, "erl": control.erl_references}],
                now=now,
            )

        applicable = self._control_applies(control.control_id, tenant_providers, integration_status)
        required_rules = self._required_rules_for_control(control.control_id, tenant_providers)
        disconnected = self._all_configured_disconnected(control.control_id, integration_status)

        if disconnected:
            now = datetime.utcnow()
            outcome = determine_status(
                applicable=applicable,
                evaluations=[],
                required_rule_count=len(required_rules),
                disconnected_providers=disconnected,
            )
            outcome.coverage_percent = 0.0
            return self._persist_assessment(
                tenant_id=tenant_id,
                control=control,
                outcome=outcome,
                findings=[
                    {
                        "provider_disconnected": [p.value for p in disconnected],
                        "collection_errors": [],
                    }
                ],
                now=now,
            )

        mappings = (
            self.db.query(ControlMapping)
            .options(
                joinedload(ControlMapping.rule_mapping),
                joinedload(ControlMapping.evidence_normalized),
            )
            .filter(ControlMapping.control_id == control.id)
            .all()
        )

        normalized_ids = [m.evidence_normalized_id for m in mappings if m.evidence_normalized_id]
        evidence_rows = (
            self.db.query(EvidenceNormalized, EvidenceRaw)
            .outerjoin(EvidenceRaw, EvidenceNormalized.evidence_id == EvidenceRaw.evidence_id)
            .filter(
                EvidenceNormalized.normalized_id.in_(normalized_ids),
                EvidenceNormalized.tenant_id == tenant_id,
            )
            .all()
            if normalized_ids
            else []
        )
        evidence_map = {norm.normalized_id: (norm, raw) for norm, raw in evidence_rows}

        evaluations = []
        scored_items: list[ScoredEvidenceItem] = []
        findings = []
        collection_errors: list[dict] = []

        for mapping in mappings:
            if not mapping.evidence_normalized_id:
                continue
            row = evidence_map.get(mapping.evidence_normalized_id)
            if not row:
                continue
            normalized, raw = row
            rule = mapping.rule_mapping
            required = rule.required if rule else True

            if raw and raw.collection_status in (
                CollectionStatus.FAILED,
                CollectionStatus.PERMISSION_GAP,
            ):
                collection_errors.append(
                    collection_error_record(
                        provider=raw.provider,
                        evidence_type=raw.evidence_type,
                        collection_status=raw.collection_status,
                        error_message=raw.error_message,
                        collected_at=raw.collected_at,
                    )
                )

            if rule:
                passed = evaluate_against_rule(normalized, rule)
            else:
                passed = normalized.result == NormalizedResult.PASS

            ev_item = evaluate_evidence_item(
                result=normalized.result,
                passed=passed,
                required=required,
                collection_status=raw.collection_status if raw else None,
                confidence=normalized.confidence,
                has_raw=raw is not None,
                evidence_type=normalized.evidence_type,
                error_message=raw.error_message if raw else None,
                provider=normalized.provider.value,
            )
            ev_item.normalized_id = str(normalized.normalized_id)
            evaluations.append(ev_item)

            scored_items.append(
                ScoredEvidenceItem(
                    normalized=normalized,
                    raw=raw,
                    passed=passed,
                    required=required,
                    needs_manual_review=ev_item.needs_manual_review,
                )
            )

            chain = build_evidence_chain(
                normalized,
                raw,
                mapping_rule=mapping.mapping_rule,
                passed=passed,
                required=required,
            )
            findings.append(chain)

        now = datetime.utcnow()
        coverage = compute_coverage_score(
            self.db,
            tenant_id=tenant_id,
            control_id=control.control_id,
            scored_items=scored_items,
        )
        confidence = compute_confidence_score(scored_items, coverage, assessed_at=now)

        outcome = determine_status(
            applicable=applicable,
            evaluations=evaluations,
            required_rule_count=len(required_rules),
        )
        outcome.coverage_percent = coverage.coverage_percent
        outcome.confidence = confidence.confidence
        outcome.confidence_reason = confidence.confidence_reason
        outcome.coverage_summary = coverage.summary
        outcome.collection_errors = collection_errors
        outcome.findings = _enrich_findings(findings, coverage, confidence, collection_errors)

        existing = (
            self.db.query(ControlAssessment)
            .filter(
                ControlAssessment.tenant_id == tenant_id,
                ControlAssessment.control_id == control.id,
            )
            .first()
        )
        enforce_process_control_review(
            control.control_id,
            outcome,
            existing_findings=existing.findings if existing else None,
        )
        enforce_assessment_lineage(outcome, outcome.findings)

        return self._persist_assessment(
            tenant_id=tenant_id,
            control=control,
            outcome=outcome,
            findings=outcome.findings,
            now=now,
        )

    def _persist_assessment(
        self,
        *,
        tenant_id: str,
        control: ComplianceControl,
        outcome,
        findings: list[dict],
        now: datetime,
    ) -> ControlAssessment:
        existing = (
            self.db.query(ControlAssessment)
            .filter(
                ControlAssessment.tenant_id == tenant_id,
                ControlAssessment.control_id == control.id,
            )
            .first()
        )
        fields = {
            "status": outcome.status,
            "confidence": outcome.confidence,
            "confidence_reason": outcome.confidence_reason,
            "coverage_percent": outcome.coverage_percent,
            "evidence_count": outcome.evidence_count,
            "failed_count": outcome.failed_count,
            "last_assessed_at": now,
            "reason": outcome.reason,
            "remediation_action": outcome.remediation_action or None,
            "findings": findings,
            "score": outcome.coverage_percent,
            "assessed_at": now,
        }
        if existing:
            for key, value in fields.items():
                setattr(existing, key, value)
            return existing

        assessment = ControlAssessment(
            tenant_id=tenant_id,
            control_id=control.id,
            **fields,
        )
        self.db.add(assessment)
        self.db.flush()
        return assessment

    def _integration_status_by_provider(self, tenant_id: str) -> dict[ProviderType, IntegrationStatus]:
        rows = (
            self.db.query(Integration.provider, Integration.status)
            .filter(Integration.tenant_id == tenant_id)
            .all()
        )
        return {provider: status for provider, status in rows}

    def _active_providers(self, integration_status: dict[ProviderType, IntegrationStatus]) -> set:
        return {p for p, s in integration_status.items() if s == IntegrationStatus.ACTIVE}

    def _control_applies(
        self,
        scf_control_id: str,
        tenant_providers: set,
        integration_status: dict[ProviderType, IntegrationStatus],
    ) -> bool:
        if not integration_status:
            return True
        rule_providers = self._rule_providers(scf_control_id)
        if not rule_providers:
            return True
        configured = rule_providers & set(integration_status.keys())
        if not configured:
            return True
        if tenant_providers:
            return bool(rule_providers & tenant_providers)
        return not self._all_configured_disconnected(scf_control_id, integration_status)

    def _all_configured_disconnected(
        self,
        scf_control_id: str,
        integration_status: dict[ProviderType, IntegrationStatus],
    ) -> list[ProviderType]:
        rule_providers = self._rule_providers(scf_control_id)
        configured = rule_providers & set(integration_status.keys())
        if not configured:
            return []
        active = {p for p, s in integration_status.items() if s == IntegrationStatus.ACTIVE}
        if configured & active:
            return []
        return sorted(configured, key=lambda p: p.value)

    def _rule_providers(self, scf_control_id: str) -> set[ProviderType]:
        rows = (
            self.db.query(ControlEvidenceMapping.provider)
            .filter(
                ControlEvidenceMapping.framework == SCF_FRAMEWORK,
                ControlEvidenceMapping.control_id == scf_control_id,
            )
            .distinct()
            .all()
        )
        return {r[0] for r in rows if r[0] is not None}

    def _required_rules_for_control(self, scf_control_id: str, tenant_providers: set) -> list:
        query = self.db.query(ControlEvidenceMapping).filter(
            ControlEvidenceMapping.framework == SCF_FRAMEWORK,
            ControlEvidenceMapping.control_id == scf_control_id,
            ControlEvidenceMapping.required.is_(True),
        )
        rules = query.all()
        if not tenant_providers:
            return rules
        return [r for r in rules if r.provider is None or r.provider in tenant_providers]


def _enrich_findings(findings: list[dict], coverage, confidence, collection_errors: list[dict]) -> list[dict]:
    enriched = list(findings)
    meta = {
        "coverage_percent": coverage.coverage_percent,
        "coverage_summary": coverage.summary,
        "coverage_breakdown": [
            {
                "scope": b.scope,
                "total_resources": b.total_resources,
                "evaluated_resources": b.evaluated_resources,
                "coverage_percent": b.coverage_percent,
            }
            for b in coverage.breakdown
        ],
        "confidence": confidence.confidence.value,
        "confidence_reason": confidence.confidence_reason,
    }
    enriched.append({"assessment_scoring": meta})
    if collection_errors:
        enriched.append({"collection_errors": collection_errors})
    return enriched
