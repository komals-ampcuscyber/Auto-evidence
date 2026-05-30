"""Azure Key Vault backend."""

import json

from azure.core.exceptions import ResourceNotFoundError
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from app.config import get_settings
from app.services.secrets.base import SecretManager


class AzureKeyVaultBackend(SecretManager):
    def __init__(self) -> None:
        settings = get_settings()
        vault_url = settings.azure_key_vault_url
        if not vault_url:
            raise ValueError("AZURE_KEY_VAULT_URL is required for Azure Key Vault backend")
        self._client = SecretClient(vault_url=vault_url, credential=DefaultAzureCredential())
        self._prefix = settings.azure_secrets_prefix.rstrip("/")

    def _secret_name(self, key: str) -> str:
        return f"{self._prefix}-{key.replace('/', '-')}"

    def store_secret(self, key: str, value: dict) -> str:
        name = self._secret_name(key)
        secret = self._client.set_secret(name, json.dumps(value))
        version = secret.properties.version
        return f"azure-kv://{name}/{version}"

    def get_secret(self, secret_reference: str) -> dict:
        ref = secret_reference.removeprefix("azure-kv://")
        name, _, version = ref.partition("/")
        if version:
            bundle = self._client.get_secret(name, version=version)
        else:
            bundle = self._client.get_secret(name)
        return json.loads(bundle.value)

    def delete_secret(self, secret_reference: str) -> None:
        name = secret_reference.removeprefix("azure-kv://").split("/")[0]
        try:
            self._client.begin_delete_secret(name).wait()
        except ResourceNotFoundError:
            pass
