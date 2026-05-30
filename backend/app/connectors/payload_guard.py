"""Runtime guards for connector payloads — no compliance verdicts in raw evidence."""

from typing import Any

FORBIDDEN_CONNECTOR_VERDICT_KEYS: frozenset[str] = frozenset(
    {
        "compliance_status",
        "assessment_status",
        "control_status",
        "grace_verdict",
        "is_compliant",
        "passed",
        "failed",
        "pass",
        "fail",
    }
)


def validate_connector_payload(payload: dict[str, Any], *, context: str = "") -> None:
    """Reject connector payloads that embed compliance verdicts (GRACE Rule 8)."""
    if not isinstance(payload, dict):
        return
    for key in payload:
        normalized = key.lower().replace("-", "_")
        if normalized in FORBIDDEN_CONNECTOR_VERDICT_KEYS:
            raise ValueError(
                f"Connector payload must not include compliance verdict '{key}'"
                + (f" ({context})" if context else "")
            )


def validate_connector_metadata(metadata: dict[str, Any]) -> None:
    validate_connector_payload(metadata, context="metadata")
