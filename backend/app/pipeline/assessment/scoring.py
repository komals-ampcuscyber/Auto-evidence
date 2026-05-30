"""Environment coverage and assessment confidence scoring."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy.orm import Session

from app.db.models import (
    AssessmentConfidence,
    CollectionStatus,
    ConfidenceLevel,
    EvidenceNormalized,
    EvidenceRaw,
    NormalizedResult,
)
from app.storage.raw_evidence_store import load_payload

FRESH_EVIDENCE_HOURS = 24
STALE_EVIDENCE_HOURS = 72
HIGH_COVERAGE_THRESHOLD = 95.0
MEDIUM_COVERAGE_THRESHOLD = 70.0

PayloadExtractor = Callable[[dict], int | None]


@dataclass
class ScoredEvidenceItem:
    """Normalized + raw evidence with evaluation context for scoring."""

    normalized: EvidenceNormalized
    raw: EvidenceRaw | None
    passed: bool
    required: bool
    needs_manual_review: bool


@dataclass
class CoverageBreakdown:
    scope: str
    total_resources: int
    evaluated_resources: int
    coverage_percent: float


@dataclass
class CoverageScore:
    coverage_percent: float
    total_resources: int
    evaluated_resources: int
    breakdown: list[CoverageBreakdown] = field(default_factory=list)
    summary: str = ""


@dataclass
class ConfidenceScore:
    confidence: AssessmentConfidence
    confidence_reason: str
    signals: list[str] = field(default_factory=list)


# Raw evidence_type -> extract total resource count from payload
INVENTORY_EXTRACTORS: dict[str, PayloadExtractor] = {
    "aws.s3.bucket_list": lambda p: p.get("count") or len(p.get("buckets", [])),
    "google_workspace.user": lambda p: p.get("count") or len(p.get("users", [])),
    "google_workspace.two_step_verification": lambda p: p.get("count") or len(p.get("users", [])),
    "google_workspace.groups": lambda p: p.get("count") or len(p.get("groups", [])),
    "gcp.project": lambda p: p.get("count") or len(p.get("projects", [])),
}

# SCF control_id -> scopes to measure
CONTROL_COVERAGE_SCOPES: dict[str, list[str]] = {
    "CRY-01": ["s3_buckets", "gcs_buckets", "storage_accounts"],
    "IAC-15": ["workspace_users", "iam_mfa"],
    "MON-01": ["cloudtrail_trails", "logging_configs"],
    "CHG-02": ["github_repos"],
    "CHG-01": ["jira_changes"],
}

# Scope definition: inventory raw types + evaluated normalized types
COVERAGE_SCOPE_SPECS: dict[str, dict] = {
    "s3_buckets": {
        "label": "S3 buckets",
        "inventory_raw_types": ["aws.s3.bucket_list"],
        "evaluated_types": {"s3_bucket_encryption", "s3_public_access_block"},
    },
    "gcs_buckets": {
        "label": "GCS buckets",
        "inventory_raw_types": ["gcp.storage.bucket"],
        "evaluated_types": {"gcs_bucket_encryption"},
        "inventory_from_evaluated": True,
    },
    "storage_accounts": {
        "label": "Azure storage accounts",
        "inventory_raw_types": ["azure.storage.account"],
        "evaluated_types": {"storage_account_encryption"},
        "inventory_from_evaluated": True,
    },
    "workspace_users": {
        "label": "Workspace users",
        "inventory_raw_types": ["google_workspace.user", "google_workspace.two_step_verification"],
        "evaluated_types": {"two_step_verification", "workspace_user"},
    },
    "iam_mfa": {
        "label": "IAM MFA devices",
        "inventory_raw_types": ["aws.iam.mfa_devices"],
        "evaluated_types": {"iam_mfa_device"},
        "inventory_from_evaluated": True,
    },
    "cloudtrail_trails": {
        "label": "CloudTrail trails",
        "inventory_raw_types": ["aws.cloudtrail.trail"],
        "evaluated_types": {"cloudtrail_trail"},
        "inventory_from_evaluated": True,
    },
    "logging_configs": {
        "label": "Logging configurations",
        "inventory_raw_types": ["gcp.logging.status", "azure.monitor.workspace"],
        "evaluated_types": {"logging_status", "log_analytics_workspace", "logging_sink"},
        "inventory_from_evaluated": True,
    },
    "github_repos": {
        "label": "Repository branches",
        "inventory_raw_types": ["github.branch_protection", "github.repository"],
        "evaluated_types": {"branch_protection"},
        "inventory_from_evaluated": True,
    },
    "jira_changes": {
        "label": "Jira change tickets",
        "inventory_raw_types": ["jira.change_issue", "jira.issue_search"],
        "evaluated_types": {"change_request"},
        "inventory_from_evaluated": True,
    },
}


def compute_coverage_score(
    db: Session,
    *,
    tenant_id: str,
    control_id: str,
    scored_items: list[ScoredEvidenceItem],
) -> CoverageScore:
    """
    Calculate how much of the environment was evaluated.

    Example: 96 of 100 S3 buckets evaluated → 96% coverage.
    """
    scopes = CONTROL_COVERAGE_SCOPES.get(control_id, [])
    if not scopes:
        return _fallback_coverage(scored_items)

    inventory_totals = _latest_inventory_totals(db, tenant_id)
    breakdown: list[CoverageBreakdown] = []
    total_all = 0
    evaluated_all = 0

    for scope in scopes:
        spec = COVERAGE_SCOPE_SPECS.get(scope)
        if not spec:
            continue

        evaluated = _count_evaluated(scored_items, spec["evaluated_types"])
        total = _resolve_total(
            spec,
            inventory_totals,
            evaluated,
            scored_items,
        )
        if total <= 0:
            continue

        evaluated_capped = min(evaluated, total)
        pct = round((evaluated_capped / total) * 100, 1)
        breakdown.append(
            CoverageBreakdown(
                scope=spec["label"],
                total_resources=total,
                evaluated_resources=evaluated_capped,
                coverage_percent=pct,
            )
        )
        total_all += total
        evaluated_all += evaluated_capped

    if total_all == 0:
        return _fallback_coverage(scored_items)

    overall = round((evaluated_all / total_all) * 100, 1)
    parts = [f"{b.evaluated_resources}/{b.total_resources} {b.scope}" for b in breakdown]
    summary = f"Evaluated {evaluated_all} of {total_all} resources ({overall}%): " + "; ".join(parts)

    return CoverageScore(
        coverage_percent=overall,
        total_resources=total_all,
        evaluated_resources=evaluated_all,
        breakdown=breakdown,
        summary=summary,
    )


def compute_confidence_score(
    scored_items: list[ScoredEvidenceItem],
    coverage: CoverageScore,
    *,
    assessed_at: datetime | None = None,
) -> ConfidenceScore:
    """
    Calculate how reliable the assessment is.

    High: successful API, fresh evidence, high coverage, deterministic results.
    Medium: partial success, missing resources, slightly stale evidence.
    Low: failed APIs, low coverage, stale evidence, permission errors.
    """
    now = assessed_at or datetime.utcnow()
    signals: list[str] = []
    level = AssessmentConfidence.HIGH

    if not scored_items:
        return ConfidenceScore(
            confidence=AssessmentConfidence.LOW,
            confidence_reason="No evidence available to assess confidence.",
            signals=["No evidence collected"],
        )

    failed_apis = [
        s
        for s in scored_items
        if s.raw
        and s.raw.collection_status in (CollectionStatus.FAILED, CollectionStatus.PERMISSION_GAP)
    ]
    if failed_apis:
        permission = [
            s for s in failed_apis if s.raw.collection_status == CollectionStatus.PERMISSION_GAP
        ]
        if permission:
            signals.append(f"{len(permission)} permission gap(s) during collection")
        else:
            signals.append(f"{len(failed_apis)} failed API call(s)")
        return ConfidenceScore(
            confidence=AssessmentConfidence.LOW,
            confidence_reason=_join_signals(signals + ["Failed API calls reduce reliability"]),
            signals=signals,
        )

    permission_errors = [
        s
        for s in scored_items
        if s.raw
        and s.raw.collection_status == CollectionStatus.PERMISSION_GAP
    ]
    if permission_errors:
        signals.append("Missing permissions or access denied during collection")
        level = AssessmentConfidence.LOW

    other_permission_errors = [
        s
        for s in scored_items
        if s.raw and s.raw.error_message and _looks_like_permission_error(s.raw.error_message)
    ]
    if other_permission_errors and not permission_errors:
        signals.append("Missing permissions or access denied during collection")
        level = AssessmentConfidence.LOW

    missing_raw = [s for s in scored_items if s.raw is None]
    if missing_raw:
        signals.append(f"{len(missing_raw)} item(s) missing raw evidence linkage")
        level = _lower(level, AssessmentConfidence.LOW)

    stale_items = []
    fresh_items = []
    for s in scored_items:
        age_hours = (now - s.normalized.collected_at.replace(tzinfo=None)).total_seconds() / 3600
        if age_hours > STALE_EVIDENCE_HOURS:
            stale_items.append(s)
        elif age_hours > FRESH_EVIDENCE_HOURS:
            stale_items.append(s)
        else:
            fresh_items.append(s)

    if stale_items and not fresh_items:
        signals.append(f"All evidence is stale (>{STALE_EVIDENCE_HOURS}h old)")
        level = _lower(level, AssessmentConfidence.LOW)
    elif stale_items:
        signals.append(f"{len(stale_items)} item(s) slightly stale (>{FRESH_EVIDENCE_HOURS}h old)")
        level = _lower(level, AssessmentConfidence.MEDIUM)
    else:
        signals.append("Evidence is fresh (<24h)")

    if coverage.coverage_percent < MEDIUM_COVERAGE_THRESHOLD:
        signals.append(f"Low environment coverage ({coverage.coverage_percent}%)")
        level = _lower(level, AssessmentConfidence.LOW)
    elif coverage.coverage_percent < HIGH_COVERAGE_THRESHOLD:
        signals.append(f"Partial environment coverage ({coverage.coverage_percent}%)")
        level = _lower(level, AssessmentConfidence.MEDIUM)
    else:
        signals.append(f"High environment coverage ({coverage.coverage_percent}%)")

    non_deterministic = [
        s
        for s in scored_items
        if s.normalized.result in (NormalizedResult.PARTIAL, NormalizedResult.NO_EVIDENCE)
    ]
    if non_deterministic:
        signals.append(f"{len(non_deterministic)} non-deterministic or incomplete result(s)")
        level = _lower(level, AssessmentConfidence.MEDIUM)

    low_norm_confidence = [
        s for s in scored_items if s.normalized.confidence == ConfidenceLevel.LOW
    ]
    if low_norm_confidence:
        signals.append(f"{len(low_norm_confidence)} item(s) with low normalized confidence")
        level = _lower(level, AssessmentConfidence.LOW)

    manual = [s for s in scored_items if s.needs_manual_review]
    if manual:
        signals.append(f"{len(manual)} item(s) flagged for manual review")
        level = _lower(level, AssessmentConfidence.MEDIUM)

    if level == AssessmentConfidence.HIGH:
        signals.append("API calls successful with deterministic results")

    return ConfidenceScore(
        confidence=level,
        confidence_reason=_join_signals(signals),
        signals=signals,
    )


def _fallback_coverage(scored_items: list[ScoredEvidenceItem]) -> CoverageScore:
    evaluated = len({s.normalized.resource_id for s in scored_items})
    total = evaluated or 1
    pct = 100.0 if evaluated else 0.0
    return CoverageScore(
        coverage_percent=pct,
        total_resources=total,
        evaluated_resources=evaluated,
        summary=f"Evaluated {evaluated} resource(s); no inventory baseline available.",
    )


def _latest_inventory_totals(db: Session, tenant_id: str) -> dict[str, int]:
    rows = (
        db.query(EvidenceRaw)
        .filter(
            EvidenceRaw.tenant_id == tenant_id,
            EvidenceRaw.evidence_type.in_(list(INVENTORY_EXTRACTORS.keys())),
        )
        .order_by(EvidenceRaw.collected_at.desc())
        .all()
    )
    totals: dict[str, int] = {}
    for row in rows:
        if row.evidence_type in totals:
            continue
        extractor = INVENTORY_EXTRACTORS.get(row.evidence_type)
        if not extractor:
            continue
        try:
            payload = load_payload(row)
            count = extractor(payload)
            if count is not None and count >= 0:
                totals[row.evidence_type] = int(count)
        except Exception:
            continue
    return totals


def _count_evaluated(scored_items: list[ScoredEvidenceItem], evaluated_types: set[str]) -> int:
    ids = {
        s.normalized.resource_id
        for s in scored_items
        if s.normalized.evidence_type in evaluated_types
    }
    return len(ids)


def _resolve_total(
    spec: dict,
    inventory_totals: dict[str, int],
    evaluated: int,
    scored_items: list[ScoredEvidenceItem],
) -> int:
    for raw_type in spec.get("inventory_raw_types", []):
        if raw_type in inventory_totals:
            return inventory_totals[raw_type]
        if raw_type in INVENTORY_EXTRACTORS:
            for s in scored_items:
                if s.raw and s.raw.evidence_type == raw_type:
                    try:
                        count = INVENTORY_EXTRACTORS[raw_type](load_payload(s.raw))
                        if count is not None:
                            return int(count)
                    except Exception:
                        pass
    if spec.get("inventory_from_evaluated"):
        return max(evaluated, 1) if evaluated else 0
    return 0


def _looks_like_permission_error(message: str) -> bool:
    msg = message.lower()
    return any(
        k in msg
        for k in (
            "accessdenied",
            "access denied",
            "403",
            "forbidden",
            "permission",
            "unauthorized",
            "not authorized",
            "insufficient",
        )
    )


def _lower(current: AssessmentConfidence, candidate: AssessmentConfidence) -> AssessmentConfidence:
    order = {
        AssessmentConfidence.HIGH: 3,
        AssessmentConfidence.MEDIUM: 2,
        AssessmentConfidence.LOW: 1,
    }
    return candidate if order[candidate] < order[current] else current


def _join_signals(signals: list[str]) -> str:
    return "; ".join(dict.fromkeys(signals))
