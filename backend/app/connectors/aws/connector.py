"""AWS connector - cross-account read-only evidence via STS AssumeRole."""

from datetime import datetime

from botocore.exceptions import ClientError

from app.connectors.aws.auth import AWSAuthSession, authenticate_aws
from app.connectors.aws import evidence as aws_evidence
from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

# Ordered evidence collection flow for full sync jobs
FULL_SYNC_STEPS: list[tuple[str, str]] = [
    ("iam", aws_evidence.fetch_iam),
    ("s3", aws_evidence.fetch_s3),
    ("cloudtrail", aws_evidence.fetch_cloudtrail),
    ("config", aws_evidence.fetch_config),
    ("kms", aws_evidence.fetch_kms),
    ("backup", aws_evidence.fetch_backup),
    ("guardduty", aws_evidence.fetch_guardduty),
    ("securityhub", aws_evidence.fetch_security_hub),
    ("ec2_security_groups", aws_evidence.fetch_ec2_security_groups),
    ("macie", aws_evidence.fetch_macie),
]

JOB_FETCHERS = {
    "aws_iam_mfa": aws_evidence.fetch_iam,
    "aws_s3_encryption": aws_evidence.fetch_s3,
    "aws_cloudtrail_logging": aws_evidence.fetch_cloudtrail,
    "aws_config_status": aws_evidence.fetch_config,
    "aws_backup_status": aws_evidence.fetch_backup,
    "aws_kms_keys": aws_evidence.fetch_kms,
    "aws_guardduty_findings": aws_evidence.fetch_guardduty,
    "aws_security_hub_findings": aws_evidence.fetch_security_hub,
    "aws_ec2_security_groups": aws_evidence.fetch_ec2_security_groups,
    "aws_macie_classification": aws_evidence.fetch_macie,
}


class AWSConnector(StandardConnector):
    """
    AWS evidence connector using cross-account IAM role assumption.

    Authentication: STS AssumeRole with External ID (no write permissions required).
    Minimum recommended policies on the customer role: SecurityAudit, ReadOnlyAccess,
    or a custom least-privilege read-only policy for production.
    """

    provider = ProviderType.AWS

    @property
    def required_credentials(self) -> list[str]:
        return ["role_arn", "external_id"]

    @property
    def read_only_scopes(self) -> list[str]:
        return [
            "SecurityAudit",
            "ReadOnlyAccess",
            "Custom least-privilege read-only policy (production recommended)",
        ]

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        aws_auth = authenticate_aws(credentials, config)
        return ConnectorAuthContext(
            provider=self.provider,
            config=config,
            client=aws_auth,
        )

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            aws_auth = authenticate_aws(credentials, config)
            identity = aws_auth.caller_identity
            return ConnectorTestResult(
                success=True,
                message=(
                    "AWS cross-account role assumption successful"
                    if aws_auth.auth_method == "sts_assume_role"
                    else "AWS IAM access key connection successful"
                ),
                account_id=identity.get("Account"),
                details={
                    "arn": identity.get("Arn"),
                    "user_id": identity.get("UserId"),
                    "role_arn": aws_auth.role_arn,
                    "region": aws_auth.region,
                    "auth_method": aws_auth.auth_method,
                    "read_only_policies": self.read_only_scopes,
                },
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                permission_hint=exc.error.permission_hint,
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            msg = exc.response.get("Error", {}).get("Message", str(exc))
            return ConnectorTestResult(
                success=False,
                message=msg,
                permission_hint=suggest_permission_hint(ProviderType.AWS, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        aws_auth: AWSAuthSession = auth.client
        session = aws_auth.session
        now = datetime.utcnow()

        fetcher = JOB_FETCHERS.get(job_type)
        if fetcher:
            return aws_evidence._safe_fetch(job_type, lambda: fetcher(session, now))

        records: list[RawFetchResult] = []
        for step_name, step_fn in FULL_SYNC_STEPS:
            records.extend(aws_evidence._safe_fetch(step_name, lambda fn=step_fn: fn(session, now)))
        return records

    def return_raw_evidence(
        self,
        raw_records: list[RawFetchResult],
        job_type: str,
        auth: ConnectorAuthContext,
    ):
        aws_auth: AWSAuthSession = auth.client
        items = super().return_raw_evidence(raw_records, job_type, auth)
        for item in items:
            item.metadata["auth_method"] = aws_auth.auth_method
        return items

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict:
        metadata = super().normalize_basic_metadata(record, job_type)
        metadata["collection_scope"] = "read_only"
        return metadata

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        if isinstance(error, ConnectorFetchError):
            return error.error
        if isinstance(error, ClientError):
            code = error.response.get("Error", {}).get("Code", error.__class__.__name__)
            msg = error.response.get("Error", {}).get("Message", str(error))
            return ConnectorError(
                code=code,
                message=msg,
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.AWS, msg)} "
                    "Use SecurityAudit or ReadOnlyAccess — never AdministratorAccess or PowerUserAccess."
                ),
            )
        return super().handle_errors(error)
