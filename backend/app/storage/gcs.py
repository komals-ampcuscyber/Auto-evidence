"""GCP Cloud Storage evidence storage."""

from google.cloud import storage
from google.cloud.exceptions import NotFound

from app.config import get_settings
from app.storage.base import EvidenceStorageBackend


class GCSEvidenceStorage(EvidenceStorageBackend):
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.evidence_gcs_bucket:
            raise ValueError("EVIDENCE_GCS_BUCKET is required for GCS evidence storage")
        self.bucket_name = settings.evidence_gcs_bucket
        self.prefix = settings.evidence_gcs_prefix.strip("/")
        self.client = storage.Client(project=settings.gcp_project_id or None)
        self.bucket = self.client.bucket(self.bucket_name)

    def _object_name(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def store(self, key: str, data: bytes, *, content_type: str = "application/json") -> str:
        object_name = self._object_name(key)
        blob = self.bucket.blob(object_name)
        blob.upload_from_string(data, content_type=content_type)
        return f"gcs://{self.bucket_name}/{object_name}"

    def retrieve(self, storage_path: str) -> bytes:
        if not storage_path.startswith("gcs://"):
            raise ValueError(f"Invalid GCS storage path: {storage_path}")
        _, _, remainder = storage_path.partition("gcs://")
        bucket_name, _, object_name = remainder.partition("/")
        bucket = self.client.bucket(bucket_name)
        blob = bucket.blob(object_name)
        return blob.download_as_bytes()

    def delete(self, storage_path: str) -> None:
        if not storage_path.startswith("gcs://"):
            return
        _, _, remainder = storage_path.partition("gcs://")
        bucket_name, _, object_name = remainder.partition("/")
        blob = self.client.bucket(bucket_name).blob(object_name)
        try:
            blob.delete()
        except NotFound:
            pass
