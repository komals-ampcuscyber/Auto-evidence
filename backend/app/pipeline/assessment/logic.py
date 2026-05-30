"""Control assessment status determination logic."""

from dataclasses import dataclass, field

from app.db.models import (
    AssessmentConfidence,
    AssessmentStatus,
    CollectionStatus,
    ConfidenceLevel,
    NormalizedResult,
    ProviderType,
)
from app.pipeline.collection_errors import (
    build_disconnected_reason,
    build_permission_gap_reason,
    build_remediation_action,
)


@dataclass
class EvidenceEvaluation:
    normalized_id: str
    result: NormalizedResult
    passed: bool
    required: bool
    needs_manual_review: bool
    confidence: ConfidenceLevel
    provider: str
    collection_status: CollectionStatus | None = None
    permission_gap: bool = False
    collection_failed: bool = False
    evidence_type: str = ""
    error_message: str | None = None


@dataclass
class AssessmentOutcome:
    status: AssessmentStatus
    confidence: AssessmentConfidence
    coverage_percent: float | None
    evidence_count: int
    failed_count: int
    reason: str
    confidence_reason: str = ""
    remediation_action: str = ""
    findings: list[dict] = field(default_factory=list)
    coverage_summary: str = ""
    collection_errors: list[dict] = field(default_factory=list)


def evaluate_evidence_item(
    *,
    result: NormalizedResult,
    passed: bool,
    required: bool,
    collection_status: CollectionStatus | None,
    confidence: ConfidenceLevel,
    has_raw: bool,
    evidence_type: str = "",
    error_message: str | None = None,
    provider: str = "",
) -> EvidenceEvaluation:
    permission_gap = collection_status == CollectionStatus.PERMISSION_GAP
    collection_failed = collection_status == CollectionStatus.FAILED
    needs_manual_review = False

    # Only collection problems block automation; partial/low confidence → pass/fail/partial.
    if permission_gap or collection_failed:
        passed = False
        needs_manual_review = True

    return EvidenceEvaluation(
        normalized_id="",
        result=result,
        passed=passed,
        required=required,
        needs_manual_review=needs_manual_review,
        confidence=confidence,
        provider=provider,
        collection_status=collection_status,
        permission_gap=permission_gap,
        collection_failed=collection_failed,
        evidence_type=evidence_type,
        error_message=error_message,
    )


def determine_status(
    *,
    applicable: bool,
    evaluations: list[EvidenceEvaluation],
    required_rule_count: int,
    disconnected_providers: list[ProviderType] | None = None,
) -> AssessmentOutcome:
    """
    Simple agent-driven status from collected evidence:
    pass / fail / partial / no_evidence (manual-only controls handled in the engine).
    """
    if not applicable:
        return AssessmentOutcome(
            status=AssessmentStatus.NOT_APPLICABLE,
            confidence=AssessmentConfidence.HIGH,
            coverage_percent=None,
            evidence_count=0,
            failed_count=0,
            reason="Control does not apply to any integrated provider for this tenant.",
        )

    if disconnected_providers and not evaluations:
        provider = disconnected_providers[0]
        return AssessmentOutcome(
            status=AssessmentStatus.NO_EVIDENCE,
            confidence=AssessmentConfidence.LOW,
            coverage_percent=0.0,
            evidence_count=0,
            failed_count=0,
            reason=build_disconnected_reason(provider),
            remediation_action=build_remediation_action(provider=provider, disconnected=True),
        )

    if not evaluations:
        return AssessmentOutcome(
            status=AssessmentStatus.NO_EVIDENCE,
            confidence=AssessmentConfidence.LOW,
            coverage_percent=0.0,
            evidence_count=0,
            failed_count=0,
            reason="No mapped evidence collected for this control.",
        )

    # Use evidence the agent actually collected; ignore permission-gap rows when other data exists.
    usable = [ev for ev in evaluations if not ev.permission_gap and not ev.collection_failed]
    if not usable:
        if evaluations and all(ev.permission_gap for ev in evaluations):
            primary = evaluations[0]
            return _build_outcome(
                status=AssessmentStatus.NO_EVIDENCE,
                evaluations=evaluations,
                required_rule_count=required_rule_count,
                reason=build_permission_gap_reason(primary.evidence_type),
                remediation_action=build_remediation_action(
                    provider=primary.provider,
                    evidence_type=primary.evidence_type,
                    error_message=primary.error_message,
                ),
            )
        return _build_outcome(
            status=AssessmentStatus.NO_EVIDENCE,
            evaluations=evaluations,
            required_rule_count=required_rule_count,
            reason="No usable evidence collected for this control.",
        )

    required_evals = [ev for ev in usable if ev.required] or usable

    passed = [ev for ev in required_evals if ev.passed]
    failed = [ev for ev in required_evals if ev.result == NormalizedResult.FAIL]
    partial = [ev for ev in required_evals if ev.result == NormalizedResult.PARTIAL]

    if passed and not failed and not partial:
        return _build_outcome(
            status=AssessmentStatus.PASS,
            evaluations=evaluations,
            required_rule_count=required_rule_count,
            reason="Collected evidence passed evaluation.",
        )

    if passed and (failed or partial):
        return _build_outcome(
            status=AssessmentStatus.PARTIAL,
            evaluations=evaluations,
            required_rule_count=required_rule_count,
            reason="Some collected evidence passed; some did not.",
        )

    if failed or partial:
        return _build_outcome(
            status=AssessmentStatus.FAIL,
            evaluations=evaluations,
            required_rule_count=required_rule_count,
            reason="Collected evidence shows non-compliance.",
        )

    return _build_outcome(
        status=AssessmentStatus.NO_EVIDENCE,
        evaluations=evaluations,
        required_rule_count=required_rule_count,
        reason="Collected evidence could not be evaluated.",
    )


def _build_outcome(
    *,
    status: AssessmentStatus,
    evaluations: list[EvidenceEvaluation],
    required_rule_count: int,
    reason: str,
    remediation_action: str = "",
) -> AssessmentOutcome:
    total = len(evaluations)
    failed_count = sum(
        1 for ev in evaluations if ev.result in (NormalizedResult.FAIL, NormalizedResult.PARTIAL)
    )

    return AssessmentOutcome(
        status=status,
        confidence=AssessmentConfidence.HIGH,
        coverage_percent=None,
        evidence_count=total,
        failed_count=failed_count,
        reason=reason,
        confidence_reason="",
        remediation_action=remediation_action,
    )
