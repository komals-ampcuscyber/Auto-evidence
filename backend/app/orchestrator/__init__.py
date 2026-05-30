"""Evidence collection orchestrator."""

from app.orchestrator.context import EvidenceJobContext

__all__ = ["EvidenceJobContext", "EvidenceOrchestrator"]


def __getattr__(name: str):
    if name == "EvidenceOrchestrator":
        from app.orchestrator.orchestrator import EvidenceOrchestrator

        return EvidenceOrchestrator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
