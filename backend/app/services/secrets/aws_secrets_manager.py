"""AWS Secrets Manager backend."""

import json

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings
from app.services.secrets.base import SecretManager


class AWSSecretsManagerBackend(SecretManager):
    def __init__(self) -> None:
        settings = get_settings()
        kwargs = {"region_name": settings.aws_secrets_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            kwargs["aws_access_key_id"] = settings.aws_access_key_id
            kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
        self._client = boto3.client("secretsmanager", **kwargs)
        self._prefix = settings.aws_secrets_prefix.rstrip("/")

    def _secret_name(self, key: str) -> str:
        return f"{self._prefix}/{key}"

    def store_secret(self, key: str, value: dict) -> str:
        name = self._secret_name(key)
        payload = json.dumps(value)
        try:
            self._client.create_secret(Name=name, SecretString=payload)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceExistsException":
                raise
            self._client.put_secret_value(SecretId=name, SecretString=payload)
        return f"aws-sm://{name}"

    def get_secret(self, secret_reference: str) -> dict:
        name = secret_reference.removeprefix("aws-sm://")
        response = self._client.get_secret_value(SecretId=name)
        return json.loads(response["SecretString"])

    def delete_secret(self, secret_reference: str) -> None:
        name = secret_reference.removeprefix("aws-sm://")
        try:
            self._client.delete_secret(SecretId=name, ForceDeleteWithoutRecovery=True)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceNotFoundException":
                raise
