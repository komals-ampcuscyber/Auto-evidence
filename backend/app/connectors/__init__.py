"""Provider connectors for GRACE evidence collection."""

from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    ProviderConnector,
    RawEvidenceItem,
    RawFetchResult,
    StandardConnector,
    make_raw_result,
)
from app.connectors.errors import ConnectorError, ConnectorFetchError

__all__ = [
    "StandardConnector",
    "ProviderConnector",
    "ConnectorAuthContext",
    "ConnectorTestResult",
    "ConnectorError",
    "ConnectorFetchError",
    "RawEvidenceItem",
    "RawFetchResult",
    "make_raw_result",
]
