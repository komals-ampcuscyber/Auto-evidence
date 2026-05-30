"""Build evidence lineage chains for assessments."""

from app.db.models import CollectionStatus, EvidenceNormalized, EvidenceRaw


def build_evidence_chain(
    normalized: EvidenceNormalized,
    raw: EvidenceRaw | None,
    *,
    mapping_rule: str,
    passed: bool,
    required: bool,
) -> dict:
    """
    Link assessment finding back through:
    Control → Normalized Evidence → Raw Evidence → Original API Response
    """
    chain: dict = {
        "normalized_id": str(normalized.normalized_id),
        "evidence_type": normalized.evidence_type,
        "resource_type": normalized.resource_type,
        "resource_id": normalized.resource_id,
        "provider": normalized.provider.value,
        "result": normalized.result.value,
        "confidence": normalized.confidence.value,
        "control_key": normalized.control_key,
        "evaluation_rule": mapping_rule,
        "passed": passed,
        "required": required,
        "collected_at": normalized.collected_at.isoformat(),
    }
    if raw:
        chain["raw_evidence"] = {
            "evidence_id": str(raw.evidence_id),
            "api_source": raw.api_source,
            "payload_hash": raw.payload_hash,
            "storage_path": raw.storage_path,
            "collection_status": raw.collection_status.value,
            "collected_at": raw.collected_at.isoformat(),
            "account_id": raw.account_id,
            "project_id": raw.project_id,
            "org_id": raw.org_id,
            "repository_id": raw.repository_id,
            "has_inline_payload": raw.raw_payload is not None,
            "error_message": raw.error_message,
        }
    return chain
