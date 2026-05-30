"""Cross-account AWS authentication via STS AssumeRole."""

from dataclasses import dataclass
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType
from app.connectors.connection_errors import suggest_permission_hint

SESSION_NAME = "grace-evidence-readonly"
FORBIDDEN_POLICY_HINTS = (
    "AdministratorAccess",
    "PowerUserAccess",
    "Do not attach write permissions (Create*, Update*, Delete*, Put*, Attach*, Detach*). "
    "Use SecurityAudit, ReadOnlyAccess, or a custom least-privilege read-only policy."
)


@dataclass
class AWSAuthSession:
    """Authenticated boto3 session for read-only AWS API calls."""

    session: Any
    caller_identity: dict[str, Any]
    role_arn: str
    external_id: str
    region: str
    assumed_at: str
    auth_method: str = "sts_assume_role"


def authenticate_aws(credentials: dict, config: dict) -> AWSAuthSession:
    """Use IAM access keys (testing) or cross-account AssumeRole (production)."""
    if _non_empty(credentials.get("role_arn")):
        return assume_customer_role(credentials, config)
    return session_from_access_key(credentials, config)


def _non_empty(value: Any) -> bool:
    return bool(value and str(value).strip())


def session_from_access_key(credentials: dict, config: dict) -> AWSAuthSession:
    """Direct read-only access via IAM user access keys (dev/testing only)."""
    access_key = (credentials.get("access_key_id") or "").strip()
    secret = (credentials.get("secret_access_key") or "").strip()
    region = config.get("region", "us-east-1")

    if not access_key or not secret:
        raise ConnectorFetchError(
            ConnectorError(
                code="MissingAccessKeys",
                message="Provide role_arn + external_id, or access_key_id + secret_access_key",
                permission_hint=(
                    "Production: use cross-account IAM role with SecurityAudit or ReadOnlyAccess. "
                    "Testing: IAM user keys with read-only policies only."
                ),
            )
        )

    session = boto3.Session(
        aws_access_key_id=access_key,
        aws_secret_access_key=secret,
        region_name=region,
    )
    try:
        identity = session.client("sts").get_caller_identity()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "AuthFailed")
        msg = exc.response.get("Error", {}).get("Message", str(exc))
        raise ConnectorFetchError(
            ConnectorError(
                code=code,
                message=msg,
                permission_hint=suggest_permission_hint(ProviderType.AWS, msg),
            )
        ) from exc

    return AWSAuthSession(
        session=session,
        caller_identity=identity,
        role_arn=identity.get("Arn", ""),
        external_id="",
        region=region,
        assumed_at="",
        auth_method="iam_access_key",
    )


def assume_customer_role(credentials: dict, config: dict) -> AWSAuthSession:
    """
    Assume the customer IAM role using STS AssumeRole with External ID.

    GRACE's own credentials (instance profile, env vars, or IRSA) are used to call
    sts:AssumeRole on the customer role. Only read-only access is expected on the
    assumed role (SecurityAudit, ReadOnlyAccess, or custom least-privilege policy).
    """
    role_arn = (credentials.get("role_arn") or config.get("role_arn") or "").strip()
    external_id = (credentials.get("external_id") or config.get("external_id") or "").strip()
    region = config.get("region", "us-east-1")

    if not role_arn:
        raise ConnectorFetchError(
            ConnectorError(
                code="MissingRoleArn",
                message="role_arn is required for cross-account IAM role authentication",
            )
        )
    if not external_id:
        raise ConnectorFetchError(
            ConnectorError(
                code="MissingExternalId",
                message="external_id is required for cross-account IAM role authentication",
            )
        )

    sts = boto3.client("sts", region_name=region)
    try:
        assumed = sts.assume_role(
            RoleArn=role_arn,
            RoleSessionName=SESSION_NAME,
            ExternalId=external_id,
            DurationSeconds=3600,
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "AssumeRoleFailed")
        msg = exc.response.get("Error", {}).get("Message", str(exc))
        raise ConnectorFetchError(
            ConnectorError(
                code=code,
                message=msg,
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.AWS, msg)} "
                    f"Required: sts:AssumeRole on {role_arn} with matching ExternalId. "
                    f"{FORBIDDEN_POLICY_HINTS}"
                ),
            )
        ) from exc

    creds = assumed["Credentials"]
    session = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )

    identity = session.client("sts").get_caller_identity()
    return AWSAuthSession(
        session=session,
        caller_identity=identity,
        role_arn=role_arn,
        external_id=external_id,
        region=region,
        assumed_at=assumed.get("AssumedRoleUser", {}).get("AssumedRoleId", ""),
        auth_method="sts_assume_role",
    )
