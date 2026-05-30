"""Evidence job context passed from orchestrator to provider connectors."""

from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import UUID


@dataclass
class EvidenceJobContext:
    """
    Structured job payload for connector evidence collection.

    Example:
        {
          "tenant_id": "client_001",
          "integration_id": "int_001",
          "provider": "aws",
          "job_type": "aws_iam_mfa",
          "secret_reference": "secret/path",
          "controls": ["IAC-15"]
        }
    """

    tenant_id: str
    integration_id: str
    provider: str
    job_type: str
    secret_reference: str
    controls: list[str] = field(default_factory=list)
    run_id: str | None = None
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvidenceJobContext":
        return cls(
            tenant_id=data["tenant_id"],
            integration_id=data["integration_id"],
            provider=data["provider"],
            job_type=data["job_type"],
            secret_reference=data["secret_reference"],
            controls=list(data.get("controls") or []),
            run_id=data.get("run_id"),
            config=dict(data.get("config") or {}),
        )

    @classmethod
    def from_integration(
        cls,
        *,
        tenant_id: str,
        integration_id: UUID,
        provider: str,
        job_type: str,
        secret_reference: str,
        controls: list[str],
        run_id: UUID | None = None,
        config: dict | None = None,
    ) -> "EvidenceJobContext":
        return cls(
            tenant_id=tenant_id,
            integration_id=str(integration_id),
            provider=provider,
            job_type=job_type,
            secret_reference=secret_reference,
            controls=controls,
            run_id=str(run_id) if run_id else None,
            config=config or {},
        )
