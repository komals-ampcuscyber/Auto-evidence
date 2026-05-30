"""GRACE evidence normalization engine."""

from sqlalchemy.orm import Session

from app.db.models import EvidenceNormalized, EvidenceRaw, RawEvidence
from app.pipeline.normalization.evaluators import evaluate_raw
from app.storage.raw_evidence_store import load_payload


class GraceNormalizationEngine:
    """
    Convert provider-specific raw API responses into the common GRACE evidence format.

    Rules:
    - Map provider resource types to GRACE standard names
    - Derive pass / fail / partial / no_evidence from payload content
    - Always link to immutable evidence_raw via evidence_id
    - Never modify raw evidence
    """

    def __init__(self, db: Session):
        self.db = db

    def normalize(self, raw: EvidenceRaw | RawEvidence) -> list[EvidenceNormalized]:
        if isinstance(raw, EvidenceRaw):
            return self.normalize_evidence_raw(raw)
        return self._normalize_legacy(raw)

    def normalize_batch(self, records: list[EvidenceRaw]) -> list[EvidenceNormalized]:
        normalized: list[EvidenceNormalized] = []
        for raw in records:
            normalized.extend(self.normalize_evidence_raw(raw))
        return normalized

    def normalize_evidence_raw(self, raw: EvidenceRaw) -> list[EvidenceNormalized]:
        payload = load_payload(raw)
        items = evaluate_raw(raw, payload)
        records: list[EvidenceNormalized] = []
        for item in items:
            record = EvidenceNormalized(
                evidence_id=raw.evidence_id,
                tenant_id=raw.tenant_id,
                provider=raw.provider,
                control_key=item.control_key,
                evidence_type=item.evidence_type,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                result=item.result,
                severity=item.severity,
                confidence=item.confidence,
                collected_at=raw.collected_at,
            )
            self.db.add(record)
            records.append(record)
        if records:
            self.db.flush()
        return records

    def _normalize_legacy(self, raw: RawEvidence) -> list[EvidenceNormalized]:
        """Best-effort normalization for legacy raw_evidence rows."""
        pseudo = EvidenceRaw(
            evidence_id=raw.id,
            tenant_id="legacy",
            integration_id=raw.integration_id,
            provider=raw.provider,
            evidence_type=raw.resource_type,
            resource_id=raw.resource_id,
            api_source=raw.api_source or "",
            payload_hash="legacy",
            collected_at=raw.fetched_at,
        )
        return self.normalize_evidence_raw(pseudo)
