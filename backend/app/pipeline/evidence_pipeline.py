"""Evidence pipeline - normalization entry point."""

from app.pipeline.normalization.engine import GraceNormalizationEngine


class NormalizationEngine(GraceNormalizationEngine):
    """Backward-compatible alias for the GRACE normalization engine."""
