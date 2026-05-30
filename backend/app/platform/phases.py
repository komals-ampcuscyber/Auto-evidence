"""GRACE platform implementation phases — ordered delivery roadmap."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PhaseItem:
    id: int
    name: str
    phase: int
    components: tuple[str, ...]
    description: str = ""


PHASE_1 = (
    PhaseItem(1, "Integration table", 1, ("backend/app/db/models.py:Integration", "backend/app/api/integrations.py")),
    PhaseItem(2, "Secret Manager integration", 1, ("backend/app/services/secrets/", "backend/app/config.py:secret_manager_backend")),
    PhaseItem(3, "Connection test API", 1, ("POST /api/v1/integrations/{id}/test", "backend/app/services/integration_service.py")),
    PhaseItem(4, "Job scheduler", 1, ("backend/app/scheduler/", "backend/app/jobs/tasks.py:process_due_scheduled_jobs", "docker-compose:scheduler")),
    PhaseItem(5, "Job queue", 1, ("backend/app/queue/", "backend/app/jobs/tasks.py:run_evidence_job", "docker-compose:worker")),
    PhaseItem(6, "Raw evidence table", 1, ("backend/app/db/models.py:EvidenceRaw", "backend/app/storage/raw_evidence_store.py")),
)

PHASE_2 = (
    PhaseItem(7, "AWS connector", 2, ("backend/app/connectors/aws/",)),
    PhaseItem(8, "GitHub connector", 2, ("backend/app/connectors/github/",)),
    PhaseItem(9, "Jira connector", 2, ("backend/app/connectors/jira/",)),
)

PHASE_3 = (
    PhaseItem(
        10,
        "Evidence normalization engine",
        3,
        ("backend/app/pipeline/normalization/",),
        "Maps provider evidence to GRACE standard types with pass/fail/partial.",
    ),
    PhaseItem(
        11,
        "Control mapping table",
        3,
        ("backend/app/db/models.py:ControlEvidenceMapping", "backend/app/pipeline/control_mapping/"),
    ),
    PhaseItem(
        12,
        "Control assessment engine",
        3,
        ("backend/app/pipeline/assessment/engine.py", "backend/app/db/models.py:ControlAssessment"),
    ),
    PhaseItem(
        13,
        "Confidence and coverage scoring",
        3,
        ("backend/app/pipeline/assessment/scoring.py", "backend/app/pipeline/collection_errors.py"),
    ),
)

PHASE_4 = (
    PhaseItem(14, "Integration dashboard", 4, ("frontend/src/pages/IntegrationStatus.jsx", "GET .../integration-status")),
    PhaseItem(15, "Control dashboard", 4, ("frontend/src/pages/ControlDashboard.jsx", "GET .../controls")),
    PhaseItem(16, "Evidence explorer", 4, ("frontend/src/pages/EvidenceExplorer.jsx", "GET .../evidence")),
    PhaseItem(17, "Report export", 4, ("frontend/src/pages/Reports.jsx", "backend/app/reports/", "json|csv|excel|pdf")),
)

PHASE_5 = (
    PhaseItem(18, "Azure connector", 5, ("backend/app/connectors/azure/",)),
    PhaseItem(19, "GCP connector", 5, ("backend/app/connectors/gcp/",)),
    PhaseItem(
        20,
        "Google Workspace / Drive connector",
        5,
        ("backend/app/connectors/google_workspace/", "backend/app/connectors/google_drive/", "backend/app/connectors/google_common/"),
    ),
    PhaseItem(21, "Review queue", 5, ("frontend/src/pages/ReviewQueue.jsx", "GET/POST .../review-queue")),
    PhaseItem(
        22,
        "Advanced reporting",
        5,
        ("backend/app/reports/builder.py", "compliance_report|evidence_pack|gap_report|auditor_evidence"),
    ),
)

ALL_PHASES: tuple[tuple[PhaseItem, ...], ...] = (PHASE_1, PHASE_2, PHASE_3, PHASE_4, PHASE_5)

PHASE_NAMES = {
    1: "Foundation",
    2: "Core Connectors",
    3: "Evidence & Assessment Pipeline",
    4: "Dashboards & Export",
    5: "Extended Connectors & Advanced Features",
}


def get_implementation_status() -> dict:
    """Return the ordered phase roadmap with all 22 items marked complete."""
    phases = []
    for phase_num, items in enumerate(ALL_PHASES, start=1):
        phases.append(
            {
                "phase": phase_num,
                "name": PHASE_NAMES[phase_num],
                "items": [
                    {
                        "id": item.id,
                        "name": item.name,
                        "status": "complete",
                        "components": list(item.components),
                        "description": item.description,
                    }
                    for item in items
                ],
            }
        )
    return {
        "total_items": sum(len(p) for p in ALL_PHASES),
        "completed_items": sum(len(p) for p in ALL_PHASES),
        "phases": phases,
    }
