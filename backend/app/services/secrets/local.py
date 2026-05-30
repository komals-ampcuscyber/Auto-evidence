"""Encrypted local Secret Manager for development."""

import base64
import hashlib
import json
from pathlib import Path

from cryptography.fernet import Fernet

from app.config import get_settings
from app.services.secrets.base import SecretManager


class LocalSecretManager(SecretManager):
    """Fernet-encrypted file-backed store for local/dev environments."""

    def __init__(self) -> None:
        settings = get_settings()
        key = base64.urlsafe_b64encode(
            hashlib.sha256(settings.secret_encryption_key.encode()).digest()
        )
        self._fernet = Fernet(key)
        self._store_path = Path(settings.local_secrets_path)
        self._store_path.mkdir(parents=True, exist_ok=True)

    def store_secret(self, key: str, value: dict) -> str:
        ref = f"local://grace/{key}"
        path = self._path_for_ref(ref)
        path.write_bytes(self._fernet.encrypt(json.dumps(value).encode()))
        return ref

    def get_secret(self, secret_reference: str) -> dict:
        path = self._path_for_ref(secret_reference)
        if not path.exists():
            raise KeyError(f"Secret not found: {secret_reference}")
        return json.loads(self._fernet.decrypt(path.read_bytes()).decode())

    def delete_secret(self, secret_reference: str) -> None:
        path = self._path_for_ref(secret_reference)
        if path.exists():
            path.unlink()

    def _path_for_ref(self, secret_reference: str) -> Path:
        safe_name = secret_reference.replace("://", "_").replace("/", "_")
        return self._store_path / f"{safe_name}.enc"
