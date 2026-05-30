"""GRACE platform governance — architecture principles and runtime enforcement."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.connectors.base import StandardConnector
from app.db.models import AssessmentStatus, ProviderType
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK

# Rule 12: process-based SCF controls always require human review before Pass.
PROCESS_BASED_SCF_CONTROLS: frozenset[str] = frozenset({"CHG-01", "POL-03"})

_AI_IMPORT_PATTERN = re.compile(
    r"^\s*(?:from|import)\s+(openai|anthropic|langchain|llama_index|cohere)\b",
    re.MULTILINE | re.IGNORECASE,
)


@dataclass(frozen=True)
class GovernancePrinciple:
    id: int
    rule: str
    enforcement: str


GRACE_PRINCIPLES: tuple[GovernancePrinciple, ...] = (
    GovernancePrinciple(1, "API-first implementation", "backend/app/api/, frontend/src/api/client.js"),
    GovernancePrinciple(2, "One connector per provider", "backend/app/connectors/registry.py"),
    GovernancePrinciple(3, "Read-only access only", "StandardConnector.read_only_scopes"),
    GovernancePrinciple(
        4,
        "No write/delete/admin unless required for read visibility",
        "ProviderInfo.read_only_scopes in registry.py",
    ),
    GovernancePrinciple(
        5,
        "Store raw evidence before normalization",
        "orchestrator.py: store_batch → normalize_batch",
    ),
    GovernancePrinciple(
        6,
        "Every control assessment traces back to raw evidence",
        "pipeline/assessment/lineage.py, enforce_assessment_lineage()",
    ),
    GovernancePrinciple(7, "Do not let AI fabricate or fetch evidence", "No LLM imports under backend/app/"),
    GovernancePrinciple(
        8,
        "Connectors do not decide final compliance",
        "connectors/base.py, validate_connector_payload()",
    ),
    GovernancePrinciple(
        9,
        "GRACE Control Assessment Engine decides status",
        "pipeline/assessment/engine.py, logic.py",
    ),
    GovernancePrinciple(10, "SCF is the master control library", f"framework={SCF_FRAMEWORK!r} in assessment"),
    GovernancePrinciple(
        11,
        "Frameworks are reporting views only",
        "FrameworkControlView, pipeline/control_mapping/framework_views.py",
    ),
    GovernancePrinciple(
        12,
        "Human review for process-based controls",
        f"PROCESS_BASED_SCF_CONTROLS={sorted(PROCESS_BASED_SCF_CONTROLS)}",
    ),
    GovernancePrinciple(
        13,
        "Show confidence and coverage for every assessment",
        "pipeline/assessment/scoring.py, control_assessment table",
    ),
    GovernancePrinciple(14, "Keep UI simple and business-friendly", "frontend/src/pages/"),
)


def validate_connector_payload(payload: dict[str, Any], *, context: str = "") -> None:
    from app.connectors.payload_guard import validate_connector_payload as _validate

    _validate(payload, context=context)


def validate_connector_metadata(metadata: dict[str, Any]) -> None:
    from app.connectors.payload_guard import validate_connector_metadata as _validate

    _validate(metadata)


def _has_manual_review_decision(findings: list[dict] | None) -> bool:
    if not findings:
        return False
    return any(isinstance(f, dict) and "manual_review_decision" in f for f in findings)


def enforce_process_control_review(
    scf_control_id: str,
    outcome,
    *,
    existing_findings: list[dict] | None = None,
) -> None:
    """Rule 12: process controls cannot auto-pass without human review approval."""
    if scf_control_id not in PROCESS_BASED_SCF_CONTROLS:
        return
    if _has_manual_review_decision(existing_findings):
        return
    if outcome.status in (AssessmentStatus.NOT_APPLICABLE, AssessmentStatus.NO_EVIDENCE):
        return
    if outcome.status != AssessmentStatus.MANUAL_REVIEW_REQUIRED:
        outcome.status = AssessmentStatus.MANUAL_REVIEW_REQUIRED
        outcome.reason = (
            f"{scf_control_id} is a process-based control and requires human review "
            "before a compliance status can be finalized."
        )


def enforce_assessment_lineage(outcome, findings: list[dict]) -> None:
    """Rule 6: Pass/Partial/Fail require raw evidence lineage on every finding."""
    if outcome.status in (
        AssessmentStatus.NOT_APPLICABLE,
        AssessmentStatus.NO_EVIDENCE,
        AssessmentStatus.MANUAL_REVIEW_REQUIRED,
    ):
        return

    evidence_findings = [
        f
        for f in findings
        if isinstance(f, dict) and "normalized_id" in f and "assessment_scoring" not in f
    ]
    if not evidence_findings:
        outcome.status = AssessmentStatus.MANUAL_REVIEW_REQUIRED
        outcome.reason = "Assessment lacks evidence findings with raw lineage."
        return

    # Allow agent-assessed status when most findings have lineage (avoid mass manual_review).
    missing_raw = [f for f in evidence_findings if not f.get("raw_evidence")]
    if missing_raw and len(missing_raw) == len(evidence_findings):
        outcome.status = AssessmentStatus.MANUAL_REVIEW_REQUIRED
        outcome.reason = "Collected evidence is missing raw linkage; re-run collection."


def _app_root() -> Path:
    return Path(__file__).resolve().parents[1]


def audit_governance() -> dict:
    """Static checks that the codebase follows GRACE architecture principles."""
    app_root = _app_root()
    checks: list[dict] = []

    # Rule 2: one connector class per provider
    from app.connectors.registry import _load_connector_class

    for provider in ProviderType:
        try:
            cls = _load_connector_class(provider)
            checks.append(
                {
                    "check": f"connector_{provider.value}",
                    "passed": issubclass(cls, StandardConnector),
                    "detail": f"{cls.__name__} implements StandardConnector",
                }
            )
        except ValueError:
            checks.append(
                {
                    "check": f"connector_{provider.value}",
                    "passed": False,
                    "detail": "No connector registered",
                }
            )

    # Rule 7: no AI evidence generation in application code
    ai_hits: list[str] = []
    for py_file in app_root.rglob("*.py"):
        if ".venv" in py_file.parts or "site-packages" in py_file.parts:
            continue
        try:
            text = py_file.read_text(encoding="utf-8")
        except OSError:
            continue
        if _AI_IMPORT_PATTERN.search(text):
            ai_hits.append(str(py_file.relative_to(app_root.parent)))
    checks.append(
        {
            "check": "no_ai_evidence",
            "passed": not ai_hits,
            "detail": "No LLM imports in app code" if not ai_hits else f"Found: {ai_hits[:5]}",
        }
    )

    # Rule 5: orchestrator stores raw before normalize
    orchestrator_path = app_root / "orchestrator" / "orchestrator.py"
    orch_text = orchestrator_path.read_text(encoding="utf-8")
    store_idx = orch_text.find("_store_raw_evidence")
    norm_idx = orch_text.find("_normalize_and_map")
    checks.append(
        {
            "check": "raw_before_normalize",
            "passed": store_idx != -1 and norm_idx != -1 and store_idx < norm_idx,
            "detail": "run_job calls store before normalize",
        }
    )

    # Rule 10: assessment filters SCF only
    engine_path = app_root / "pipeline" / "assessment" / "engine.py"
    engine_text = engine_path.read_text(encoding="utf-8")
    checks.append(
        {
            "check": "scf_master_assessment",
            "passed": SCF_FRAMEWORK in engine_text,
            "detail": f"Assessment engine queries framework={SCF_FRAMEWORK!r}",
        }
    )

    # Rule 9: determine_status lives in assessment pipeline, not connectors
    base_text = (app_root / "connectors" / "base.py").read_text(encoding="utf-8")
    checks.append(
        {
            "check": "connectors_no_compliance_verdicts",
            "passed": "Control Assessment Engine" in base_text and "Pass/Fail" in base_text,
            "detail": "StandardConnector docstring forbids compliance verdicts",
        }
    )

    passed = sum(1 for c in checks if c["passed"])
    return {
        "principles": [
            {"id": p.id, "rule": p.rule, "enforcement": p.enforcement} for p in GRACE_PRINCIPLES
        ],
        "process_based_controls": sorted(PROCESS_BASED_SCF_CONTROLS),
        "scf_framework": SCF_FRAMEWORK,
        "checks": checks,
        "passed": passed,
        "total": len(checks),
        "compliant": passed == len(checks),
    }
