"""
Standard connector interface for GRACE provider evidence agents.

Every connector must implement the six lifecycle methods. Connectors are
responsible only for authentication, read-only API calls, and returning raw
API responses with resource identifiers. They must NOT evaluate compliance
or mark controls as Pass/Fail — that is handled by the Control Assessment Engine.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType
from app.orchestrator.context import EvidenceJobContext
from app.connectors.payload_guard import validate_connector_metadata, validate_connector_payload


@dataclass
class RawEvidenceItem:
    """Normalized raw evidence returned by a connector to the orchestrator."""

    resource_type: str
    resource_id: str
    api_source: str
    payload: dict[str, Any]
    fetched_at: datetime
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RawFetchResult:
    """Intermediate raw API result before metadata normalization."""

    api_source: str
    raw_response: dict[str, Any]
    resource_id: str
    resource_type: str
    fetched_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class ConnectorAuthContext:
    """Authenticated read-only client context produced by authenticate()."""

    provider: ProviderType
    config: dict[str, Any]
    client: Any
    authenticated_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class ConnectorTestResult:
    success: bool
    message: str
    account_id: str | None = None
    tenant_id: str | None = None
    org_id: str | None = None
    permission_hint: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def make_raw_result(
    *,
    api_source: str,
    raw_response: dict[str, Any],
    resource_id: str,
    resource_type: str,
    fetched_at: datetime | None = None,
) -> RawFetchResult:
    return RawFetchResult(
        api_source=api_source,
        raw_response=raw_response,
        resource_id=resource_id,
        resource_type=resource_type,
        fetched_at=fetched_at or datetime.utcnow(),
    )


class StandardConnector(ABC):
    """
    Standard connector contract. Subclasses implement provider-specific logic
    for each lifecycle step while the base class orchestrates the flow.
    """

    provider: ProviderType

    @property
    @abstractmethod
    def required_credentials(self) -> list[str]:
        ...

    @property
    @abstractmethod
    def read_only_scopes(self) -> list[str]:
        ...

    # ------------------------------------------------------------------
    # Public entry point (orchestrator calls this)
    # ------------------------------------------------------------------

    def collect_evidence(
        self,
        job: EvidenceJobContext,
        credentials: dict,
        config: dict,
    ) -> list[RawEvidenceItem]:
        """
        Execute the full connector lifecycle:
        authenticate → fetch_evidence → normalize_basic_metadata → return_raw_evidence
        """
        try:
            auth = self.authenticate(credentials, config)
            raw_records = self.fetch_evidence(job.job_type, auth)
            return self.return_raw_evidence(raw_records, job.job_type, auth)
        except ConnectorFetchError:
            raise
        except Exception as exc:
            handled = self.handle_errors(exc)
            if isinstance(handled, ConnectorError):
                raise ConnectorFetchError(handled) from exc
            raise handled from exc

    # ------------------------------------------------------------------
    # Required lifecycle methods (each connector implements these)
    # ------------------------------------------------------------------

    @abstractmethod
    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        """Securely authenticate and return a read-only client context."""

    @abstractmethod
    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        """Validate credentials using authenticate() and a lightweight read-only API call."""

    @abstractmethod
    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        """
        Fetch raw API responses for the given job type.

        Must use read-only APIs only. Return unmodified API responses.
        Do NOT evaluate compliance or assign Pass/Fail status.
        """

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict[str, Any]:
        """
        Extract descriptive metadata from a raw fetch result.

        Must not include compliance verdicts (pass/fail/compliant/non-compliant).
        """
        return {
            "resource_type": record.resource_type,
            "resource_id": record.resource_id,
            "api_source": record.api_source,
            "job_type": job_type,
            "provider": self.provider.value,
            "collected_at": record.fetched_at.isoformat(),
        }

    def return_raw_evidence(
        self,
        raw_records: list[RawFetchResult],
        job_type: str,
        auth: ConnectorAuthContext,
    ) -> list[RawEvidenceItem]:
        """Wrap raw API responses into standard RawEvidenceItem objects."""
        items: list[RawEvidenceItem] = []
        for record in raw_records:
            metadata = self.normalize_basic_metadata(record, job_type)
            validate_connector_metadata(metadata)
            validate_connector_payload(record.raw_response, context=record.api_source)
            items.append(
                RawEvidenceItem(
                    resource_type=metadata["resource_type"],
                    resource_id=metadata["resource_id"],
                    api_source=record.api_source,
                    payload=record.raw_response,
                    fetched_at=record.fetched_at,
                    metadata=metadata,
                )
            )
        return items

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        """Map provider-specific exceptions to structured connector errors."""
        from app.connectors.connection_errors import suggest_permission_hint

        msg = str(error)
        return ConnectorError(
            code=error.__class__.__name__,
            message=msg,
            permission_hint=suggest_permission_hint(self.provider, msg),
        )


# Backward-compatible alias used by the connector registry
ProviderConnector = StandardConnector
