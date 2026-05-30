"""Queue message payloads for evidence job orchestration."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceJobMessage:
    """Message pushed to the evidence job queue."""

    run_id: str

    def to_payload(self) -> dict:
        return {"run_id": self.run_id}

    @classmethod
    def from_payload(cls, payload: dict) -> "EvidenceJobMessage":
        return cls(run_id=payload["run_id"])
