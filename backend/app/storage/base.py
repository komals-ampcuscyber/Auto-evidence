"""Evidence object storage interface."""

from abc import ABC, abstractmethod


class EvidenceStorageBackend(ABC):
    """Store and retrieve large raw evidence payloads."""

    @abstractmethod
    def store(self, key: str, data: bytes, *, content_type: str = "application/json") -> str:
        """Persist bytes and return an opaque storage path."""

    @abstractmethod
    def retrieve(self, storage_path: str) -> bytes:
        """Load bytes by storage path."""

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        """Remove stored object."""
