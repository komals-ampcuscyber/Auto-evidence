"""Azure Blob Storage evidence storage."""

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContentSettings

from app.config import get_settings
from app.storage.base import EvidenceStorageBackend


class AzureBlobEvidenceStorage(EvidenceStorageBackend):
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.evidence_azure_connection_string:
            raise ValueError(
                "EVIDENCE_AZURE_CONNECTION_STRING is required for Azure evidence storage"
            )
        if not settings.evidence_azure_container:
            raise ValueError("EVIDENCE_AZURE_CONTAINER is required for Azure evidence storage")
        self.container = settings.evidence_azure_container
        self.client = BlobServiceClient.from_connection_string(
            settings.evidence_azure_connection_string
        )
        self.container_client = self.client.get_container_client(self.container)
        if not self.container_client.exists():
            self.container_client.create_container()

    def store(self, key: str, data: bytes, *, content_type: str = "application/json") -> str:
        blob = self.container_client.get_blob_client(key)
        blob.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        return f"azure://{self.container}/{key}"

    def retrieve(self, storage_path: str) -> bytes:
        if not storage_path.startswith("azure://"):
            raise ValueError(f"Invalid Azure storage path: {storage_path}")
        _, _, remainder = storage_path.partition("azure://")
        container, _, key = remainder.partition("/")
        blob = self.client.get_blob_client(container=container, blob=key)
        return blob.download_blob().readall()

    def delete(self, storage_path: str) -> None:
        if not storage_path.startswith("azure://"):
            return
        _, _, remainder = storage_path.partition("azure://")
        container, _, key = remainder.partition("/")
        blob = self.client.get_blob_client(container=container, blob=key)
        try:
            blob.delete_blob()
        except ResourceNotFoundError:
            pass
