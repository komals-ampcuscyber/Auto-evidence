"""GRACE normalization types."""

from dataclasses import dataclass

from app.db.models import ConfidenceLevel, NormalizedResult, SeverityLevel


@dataclass(frozen=True)
class GraceNormalizedItem:
    """Intermediate normalized evidence before persistence."""

    control_key: str
    evidence_type: str
    resource_type: str
    resource_id: str
    result: NormalizedResult
    confidence: ConfidenceLevel
    severity: SeverityLevel = SeverityLevel.INFO
