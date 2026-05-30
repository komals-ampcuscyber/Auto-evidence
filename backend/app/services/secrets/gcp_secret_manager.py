"""GCP Secret Manager backend."""

import json

from google.api_core.exceptions import NotFound
from google.cloud import secretmanager

from app.config import get_settings
from app.services.secrets.base import SecretManager


class GCPSecretManagerBackend(SecretManager):
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.gcp_project_id:
            raise ValueError("GCP_PROJECT_ID is required for GCP Secret Manager backend")
        self._client = secretmanager.SecretManagerServiceClient()
        self._project_id = settings.gcp_project_id
        self._prefix = settings.gcp_secrets_prefix.rstrip("/")

    def _secret_id(self, key: str) -> str:
        safe_key = key.replace("/", "-")
        return f"{self._prefix}-{safe_key}"

    def _parent(self) -> str:
        return f"projects/{self._project_id}"

    def store_secret(self, key: str, value: dict) -> str:
        secret_id = self._secret_id(key)
        parent = self._parent()
        try:
            self._client.create_secret(
                request={
                    "parent": parent,
                    "secret_id": secret_id,
                    "secret": {"replication": {"automatic": {}}},
                }
            )
        except Exception as exc:
            if "AlreadyExists" not in str(exc) and "409" not in str(exc):
                raise
        version = self._client.add_secret_version(
            request={
                "parent": f"{parent}/secrets/{secret_id}",
                "payload": {"data": json.dumps(value).encode("utf-8")},
            }
        )
        return version.name

    def get_secret(self, secret_reference: str) -> dict:
        response = self._client.access_secret_version(request={"name": secret_reference})
        return json.loads(response.payload.data.decode("utf-8"))

    def delete_secret(self, secret_reference: str) -> None:
        # secret_reference is full version resource name; derive secret id
        secret_name = "/".join(secret_reference.split("/")[:-2])
        try:
            self._client.delete_secret(request={"name": secret_name})
        except NotFound:
            pass
