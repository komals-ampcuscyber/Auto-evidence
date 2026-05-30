"""Persist raw API evidence to PostgreSQL and object storage."""

import json
import logging
import uuid
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.connectors.base import RawEvidenceItem
from app.db.models import CollectionStatus, EvidenceRaw, ProviderType
from app.pipeline.collection_errors import classify_collection, extract_error_message
from app.storage.envelope import (
    build_evidence_envelope,
    envelope_size_bytes,
    extract_scope_ids,
    is_failed_payload,
    json_safe,
    storage_object_key,
)
from app.storage.factory import get_evidence_storage

logger = logging.getLogger(__name__)


class RawEvidenceStore:
    """
    Store every API response before interpretation.

    Small payloads are stored inline as JSONB. Large payloads are written to
    object storage (S3, Azure Blob, GCS, or local filesystem) with only the
    storage_path and payload_hash retained in PostgreSQL.
    """

    def __init__(self, db: Session):
        self.db = db
        self.storage = get_evidence_storage()
        self.inline_max_bytes = get_settings().evidence_inline_max_bytes

    def store_batch(
        self,
        *,
        tenant_id: str,
        integration_id: UUID,
        job_run_id: UUID | None,
        provider: ProviderType,
        items: list[RawEvidenceItem],
        job_type: str | None = None,
        config: dict | None = None,
    ) -> list[EvidenceRaw]:
        records: list[EvidenceRaw] = []
        for item in items:
            record = self.store_item(
                tenant_id=tenant_id,
                integration_id=integration_id,
                job_run_id=job_run_id,
                provider=provider,
                item=item,
                job_type=job_type,
                config=config or {},
            )
            records.append(record)
        self.db.flush()
        return records

    def store_item(
        self,
        *,
        tenant_id: str,
        integration_id: UUID,
        job_run_id: UUID | None,
        provider: ProviderType,
        item: RawEvidenceItem,
        job_type: str | None = None,
        config: dict | None = None,
    ) -> EvidenceRaw:
        evidence_id = uuid.uuid4()
        scope_ids = extract_scope_ids(item.metadata, config or {})
        envelope, payload_hash = build_evidence_envelope(
            tenant_id=tenant_id,
            integration_id=integration_id,
            provider=provider,
            item=item,
            scope_ids=scope_ids,
            job_type=job_type,
        )

        failed = is_failed_payload(item.payload)
        status = CollectionStatus.COLLECTED
        error_message = None
        if failed:
            error_message = extract_error_message(item.payload)
            status = classify_collection(item.payload, error_message)

        size = envelope_size_bytes(envelope)
        raw_payload: dict | None = envelope
        storage_path: str | None = None

        if size > self.inline_max_bytes:
            key = storage_object_key(
                tenant_id=tenant_id,
                integration_id=integration_id,
                job_run_id=job_run_id,
                evidence_id=evidence_id,
            )
            try:
                storage_path = self.storage.store(
                    key,
                    canonical_bytes(envelope),
                    content_type="application/json",
                )
                raw_payload = None
                status = CollectionStatus.STORED_EXTERNALLY if not failed else status
            except Exception as exc:
                logger.exception("Failed to store large evidence payload externally")
                status = CollectionStatus.FAILED
                error_message = f"Object storage write failed: {exc}"
                raw_payload = envelope

        record = EvidenceRaw(
            evidence_id=evidence_id,
            tenant_id=tenant_id,
            integration_id=integration_id,
            job_run_id=job_run_id,
            provider=provider,
            evidence_type=item.resource_type,
            resource_id=item.resource_id,
            account_id=scope_ids.get("account_id"),
            project_id=scope_ids.get("project_id"),
            org_id=scope_ids.get("org_id"),
            repository_id=scope_ids.get("repository_id"),
            api_source=item.api_source,
            raw_payload=raw_payload,
            payload_hash=payload_hash,
            storage_path=storage_path,
            collected_at=item.fetched_at,
            collection_status=status,
            error_message=error_message,
            metadata_=json_safe(item.metadata),
        )
        self.db.add(record)
        return record


def canonical_bytes(envelope: dict) -> bytes:
    from app.storage.envelope import canonical_json

    return canonical_json(envelope).encode("utf-8")


def load_envelope(record: EvidenceRaw) -> dict:
    """Load the full evidence envelope from inline JSONB or object storage."""
    if record.raw_payload:
        return dict(record.raw_payload)
    if record.storage_path:
        storage = get_evidence_storage()
        data = storage.retrieve(record.storage_path)
        return json.loads(data)
    return {}


def load_payload(record: EvidenceRaw) -> dict:
    """Return the original API response payload from a stored evidence record."""
    envelope = load_envelope(record)
    if "payload" in envelope:
        return envelope["payload"]
    return envelope


def verify_payload_hash(record: EvidenceRaw) -> bool:
    """Verify stored hash matches envelope content for tamper detection."""
    from app.storage.envelope import compute_payload_hash

    envelope = load_envelope(record)
    if not envelope:
        return False
    expected = envelope.get("payload_hash") or record.payload_hash
    computed = compute_payload_hash({k: v for k, v in envelope.items() if k != "payload_hash"})
    return computed == expected or computed == record.payload_hash
