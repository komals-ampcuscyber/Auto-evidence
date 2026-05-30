"""Application configuration."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    app_name: str = "GRACE"
    app_version: str = "0.1.0"
    debug: bool = False

    database_url: str = "postgresql://grace:grace@localhost:5432/grace"
    redis_url: str = "redis://localhost:6379/0"

    # Secret Manager: local | aws | azure | gcp | vault
    secret_manager_backend: str = "local"
    secret_encryption_key: str = "change-me-in-production-32chars!!"
    local_secrets_path: str = "/tmp/grace-secrets"

    # AWS Secrets Manager
    aws_secrets_region: str = "us-east-1"
    aws_secrets_prefix: str = "grace/integrations"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    # Azure Key Vault
    azure_key_vault_url: str = ""
    azure_secrets_prefix: str = "grace"

    # GCP Secret Manager
    gcp_project_id: str = ""
    gcp_secrets_prefix: str = "grace"

    # HashiCorp Vault
    vault_addr: str = ""
    vault_token: str = ""
    vault_secrets_mount: str = "secret"

    evidence_fetch_interval_hours: int = 24
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Raw evidence storage: local | s3 | azure | gcs
    evidence_storage_backend: str = "local"
    evidence_inline_max_bytes: int = 262144
    local_evidence_path: str = "/tmp/grace-evidence"

    # AWS S3 evidence storage
    evidence_s3_bucket: str = ""
    evidence_s3_prefix: str = "grace/evidence"
    evidence_s3_region: str = "us-east-1"

    # Azure Blob evidence storage
    evidence_azure_connection_string: str = ""
    evidence_azure_container: str = "grace-evidence"

    # GCP Cloud Storage evidence storage
    evidence_gcs_bucket: str = ""
    evidence_gcs_prefix: str = "grace/evidence"

    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]

    # SCF 2026 Evidence Cloud Matrix (Excel) — master control catalog
    scf_matrix_path: str = "data/SCF_2026_Evidence_Cloud_Matrix.xlsx"


@lru_cache
def get_settings() -> Settings:
    return Settings()
