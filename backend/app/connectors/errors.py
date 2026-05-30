"""Structured connector error types."""

from dataclasses import dataclass


@dataclass
class ConnectorError:
    code: str
    message: str
    permission_hint: str | None = None
    retryable: bool = False


class ConnectorFetchError(Exception):
    """Raised when a connector fails during evidence collection."""

    def __init__(self, error: ConnectorError):
        self.error = error
        super().__init__(error.message)
