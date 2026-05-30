"""Local filesystem evidence storage for development."""

from pathlib import Path

from app.config import get_settings
from app.storage.base import EvidenceStorageBackend


class LocalEvidenceStorage(EvidenceStorageBackend):
    def __init__(self) -> None:
        settings = get_settings()
        self.base_path = Path(settings.local_evidence_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def store(self, key: str, data: bytes, *, content_type: str = "application/json") -> str:
        path = self.base_path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"local://{key}"

    def retrieve(self, storage_path: str) -> bytes:
        key = storage_path.removeprefix("local://")
        return (self.base_path / key).read_bytes()

    def delete(self, storage_path: str) -> None:
        key = storage_path.removeprefix("local://")
        path = self.base_path / key
        if path.exists():
            path.unlink()
