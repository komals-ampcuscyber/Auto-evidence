"""Platform metadata — implementation phases and architecture governance."""

from fastapi import APIRouter

from app.platform.governance import GRACE_PRINCIPLES, PROCESS_BASED_SCF_CONTROLS, audit_governance
from app.platform.phases import get_implementation_status

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/phases")
def list_implementation_phases():
    return get_implementation_status()


@router.get("/governance")
def list_governance_principles():
    return {
        "principles": [
            {"id": p.id, "rule": p.rule, "enforcement": p.enforcement} for p in GRACE_PRINCIPLES
        ],
        "process_based_controls": sorted(PROCESS_BASED_SCF_CONTROLS),
        "rules": [
            "API-first implementation",
            "One connector per provider",
            "Read-only access only",
            "Never request write/delete/admin permissions unless absolutely required for read visibility",
            "Store raw evidence before normalization",
            "Every control assessment must trace back to raw evidence",
            "Do not let AI fabricate or fetch evidence",
            "Do not let connectors decide final compliance",
            "GRACE Control Assessment Engine decides Pass, Fail, Partial, or Manual Review",
            "Use SCF as the master control library",
            "Use frameworks like ISO 27001, SOC 2, PCI DSS, HIPAA, and NIST only as reporting views",
            "Use human review for process-based controls",
            "Show confidence and coverage for every assessment",
            "Keep the UI simple and business-friendly",
        ],
    }


@router.get("/governance/audit")
def audit_architecture_compliance():
    return audit_governance()
