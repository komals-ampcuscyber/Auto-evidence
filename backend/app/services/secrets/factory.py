"""Secret Manager factory."""

from functools import lru_cache
from uuid import UUID

from app.config import get_settings
from app.services.secrets.aws_secrets_manager import AWSSecretsManagerBackend
from app.services.secrets.azure_key_vault import AzureKeyVaultBackend
from app.services.secrets.base import SecretManager
from app.services.secrets.gcp_secret_manager import GCPSecretManagerBackend
from app.services.secrets.hashicorp_vault import HashiCorpVaultBackend
from app.services.secrets.local import LocalSecretManager


def integration_secret_key(tenant_id: str, integration_id: UUID) -> str:
    return f"{tenant_id}/{integration_id}"


@lru_cache
def get_secret_manager() -> SecretManager:
    backend = get_settings().secret_manager_backend.lower()
    backends: dict[str, type[SecretManager]] = {
        "local": LocalSecretManager,
        "aws": AWSSecretsManagerBackend,
        "azure": AzureKeyVaultBackend,
        "gcp": GCPSecretManagerBackend,
        "vault": HashiCorpVaultBackend,
    }
    impl = backends.get(backend)
    if impl is None:
        raise ValueError(
            f"Unknown secret manager backend '{backend}'. "
            f"Supported: {', '.join(backends)}"
        )
    return impl()
