"""Evidence object storage factory."""

from functools import lru_cache

from app.config import get_settings
from app.storage.base import EvidenceStorageBackend


@lru_cache
def get_evidence_storage() -> EvidenceStorageBackend:
    backend = get_settings().evidence_storage_backend.lower()
    if backend == "local":
        from app.storage.local import LocalEvidenceStorage

        return LocalEvidenceStorage()
    if backend == "s3":
        from app.storage.s3 import S3EvidenceStorage

        return S3EvidenceStorage()
    if backend == "azure":
        from app.storage.azure_blob import AzureBlobEvidenceStorage

        return AzureBlobEvidenceStorage()
    if backend == "gcs":
        from app.storage.gcs import GCSEvidenceStorage

        return GCSEvidenceStorage()
    raise ValueError(
        f"Unknown evidence storage backend '{backend}'. Supported: local, s3, azure, gcs"
    )
