"""Hashing and envelope helpers for immutable raw evidence."""

import hashlib
import json
from typing import Any
from uuid import UUID

from app.connectors.base import RawEvidenceItem
from app.db.models import ProviderType


def json_safe(value: Any) -> Any:
    """Recursively convert values to JSON-serializable types (e.g. datetime → str)."""
    return json.loads(json.dumps(value, default=str))


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def compute_payload_hash(envelope: dict[str, Any]) -> str:
    """SHA-256 hash of the envelope excluding payload_hash for tamper detection."""
    body = {k: v for k, v in envelope.items() if k != "payload_hash"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def extract_scope_ids(
    metadata: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, str | None]:
    """Resolve account/project/org/repository identifiers from metadata and config."""
    account_id = (
        metadata.get("account_id")
        or metadata.get("aws_account_id")
        or config.get("account_id")
        or config.get("subscription_id")
    )
    project_id = metadata.get("project_id") or config.get("project_id")
    org_id = (
        metadata.get("org_id")
        or metadata.get("organization")
        or metadata.get("organization_id")
        or config.get("organization")
        or config.get("organization_id")
    )
    repository_id = (
        metadata.get("repository_id")
        or metadata.get("repository")
        or config.get("repository")
    )
    return {
        "account_id": str(account_id) if account_id else None,
        "project_id": str(project_id) if project_id else None,
        "org_id": str(org_id) if org_id else None,
        "repository_id": str(repository_id) if repository_id else None,
    }


def build_evidence_envelope(
    *,
    tenant_id: str,
    integration_id: UUID,
    provider: ProviderType,
    item: RawEvidenceItem,
    scope_ids: dict[str, str | None],
    job_type: str | None = None,
) -> tuple[dict[str, Any], str]:
    """
    Build the immutable evidence envelope and its SHA-256 hash.

    Every stored record includes the original API payload plus provenance fields
    required for audit and tamper detection.
    """
    envelope: dict[str, Any] = {
        "tenant_id": tenant_id,
        "integration_id": str(integration_id),
        "provider": provider.value,
        "evidence_type": item.resource_type,
        "resource_id": item.resource_id,
        "account_id": scope_ids.get("account_id"),
        "project_id": scope_ids.get("project_id"),
        "org_id": scope_ids.get("org_id"),
        "repository_id": scope_ids.get("repository_id"),
        "api_source": item.api_source,
        "collected_at": item.fetched_at.isoformat(),
        "job_type": job_type,
        "metadata": json_safe(item.metadata),
        "payload": json_safe(item.payload),
    }
    payload_hash = compute_payload_hash(envelope)
    envelope["payload_hash"] = payload_hash
    return envelope, payload_hash


def envelope_size_bytes(envelope: dict[str, Any]) -> int:
    return len(canonical_json(envelope).encode("utf-8"))


def storage_object_key(
    *,
    tenant_id: str,
    integration_id: UUID,
    job_run_id: UUID | None,
    evidence_id: UUID,
) -> str:
    job_segment = str(job_run_id) if job_run_id else "manual"
    return f"{tenant_id}/{integration_id}/{job_segment}/{evidence_id}.json"


def is_failed_payload(payload: dict[str, Any]) -> bool:
    return bool(payload.get("error") or payload.get("error_type"))
