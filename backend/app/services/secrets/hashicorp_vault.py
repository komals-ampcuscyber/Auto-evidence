"""HashiCorp Vault backend."""

import hvac

from app.config import get_settings
from app.services.secrets.base import SecretManager


class HashiCorpVaultBackend(SecretManager):
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.vault_addr or not settings.vault_token:
            raise ValueError("VAULT_ADDR and VAULT_TOKEN are required for HashiCorp Vault backend")
        self._client = hvac.Client(url=settings.vault_addr, token=settings.vault_token)
        if not self._client.is_authenticated():
            raise ValueError("HashiCorp Vault authentication failed")
        self._mount = settings.vault_secrets_mount.strip("/")

    def _secret_path(self, key: str) -> str:
        return f"grace/{key}"

    def store_secret(self, key: str, value: dict) -> str:
        path = self._secret_path(key)
        self._client.secrets.kv.v2.create_or_update_secret(
            path=path,
            secret=value,
            mount_point=self._mount,
        )
        return f"vault://{self._mount}/{path}"

    def get_secret(self, secret_reference: str) -> dict:
        ref = secret_reference.removeprefix("vault://")
        mount, path = ref.split("/", 1)
        response = self._client.secrets.kv.v2.read_secret_version(
            path=path,
            mount_point=mount,
        )
        return response["data"]["data"]

    def delete_secret(self, secret_reference: str) -> None:
        ref = secret_reference.removeprefix("vault://")
        mount, path = ref.split("/", 1)
        try:
            self._client.secrets.kv.v2.delete_metadata_and_all_versions(
                path=path,
                mount_point=mount,
            )
        except Exception:
            pass
