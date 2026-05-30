"""AWS S3 evidence storage."""

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings
from app.storage.base import EvidenceStorageBackend


class S3EvidenceStorage(EvidenceStorageBackend):
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.evidence_s3_bucket:
            raise ValueError("EVIDENCE_S3_BUCKET is required for S3 evidence storage")
        self.bucket = settings.evidence_s3_bucket
        self.prefix = settings.evidence_s3_prefix.strip("/")
        session_kwargs: dict = {"region_name": settings.evidence_s3_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
        self.client = boto3.client("s3", **session_kwargs)

    def _object_key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def store(self, key: str, data: bytes, *, content_type: str = "application/json") -> str:
        object_key = self._object_key(key)
        self.client.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return f"s3://{self.bucket}/{object_key}"

    def retrieve(self, storage_path: str) -> bytes:
        if not storage_path.startswith("s3://"):
            raise ValueError(f"Invalid S3 storage path: {storage_path}")
        _, _, remainder = storage_path.partition("s3://")
        bucket, _, key = remainder.partition("/")
        response = self.client.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()

    def delete(self, storage_path: str) -> None:
        if not storage_path.startswith("s3://"):
            return
        _, _, remainder = storage_path.partition("s3://")
        bucket, _, key = remainder.partition("/")
        try:
            self.client.delete_object(Bucket=bucket, Key=key)
        except ClientError:
            pass
