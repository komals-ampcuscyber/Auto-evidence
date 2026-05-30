"""Dispatch capability-based evidence fetches to provider connectors."""

from __future__ import annotations

import logging

from app.connectors.registry import get_connector
from app.connectors.google_common.oauth_refresh import ensure_fresh_google_credentials
from app.db.models import Integration, ProviderType
from app.orchestrator.context import EvidenceJobContext
from app.scf.capabilities import job_type_for
from app.services.secrets import get_secret_manager

logger = logging.getLogger(__name__)


def fetch_capability(
    integration: Integration,
    capability: str,
    *,
    run_id: str | None = None,
    target_controls: list[str] | None = None,
    db=None,
) -> list:
    """Fetch raw evidence for a matrix capability using an existing connector job type."""
    job_type = job_type_for(capability, integration.provider)
    if not job_type:
        logger.debug(
            "No job type for capability=%s provider=%s",
            capability,
            integration.provider.value,
        )
        return []

    credentials = get_secret_manager().get_secret(integration.secret_reference)
    config = dict(integration.config or {})
    if db is not None:
        credentials = ensure_fresh_google_credentials(db, integration, credentials, config)
    if capability == "iam_identity_posture" and integration.provider == ProviderType.AZURE:
        config["fetch_tenant_identity"] = True

    job = EvidenceJobContext.from_integration(
        tenant_id=integration.tenant_id,
        integration_id=integration.id,
        provider=integration.provider.value,
        job_type=job_type,
        secret_reference=integration.secret_reference,
        controls=target_controls or [],
        run_id=run_id,
        config=config,
    )
    connector = get_connector(integration.provider)
    return connector.collect_evidence(job, credentials, config)
