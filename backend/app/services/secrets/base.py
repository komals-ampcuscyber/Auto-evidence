"""Secret Manager interface."""

from abc import ABC, abstractmethod


class SecretManager(ABC):
    @abstractmethod
    def store_secret(self, key: str, value: dict) -> str:
        """Store credentials and return an opaque reference (never the secret itself)."""

    @abstractmethod
    def get_secret(self, secret_reference: str) -> dict:
        """Retrieve credentials by reference. Backend use only — never expose to clients."""

    @abstractmethod
    def delete_secret(self, secret_reference: str) -> None:
        """Remove stored credentials."""

    def update_secret(self, secret_reference: str, value: dict) -> str:
        """Replace credentials at an existing reference."""
        self.delete_secret(secret_reference)
        key = secret_reference.rsplit("/", 1)[-1]
        return self.store_secret(key, value)
