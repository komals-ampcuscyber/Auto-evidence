"""Azure service principal authentication (App Registration)."""

from dataclasses import dataclass
from typing import Any

from azure.core.exceptions import ClientAuthenticationError
from azure.identity import CertificateCredential, ClientSecretCredential

from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.db.models import ProviderType

ARM_SCOPE = "https://management.azure.com/.default"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"

READ_ONLY_ROLES = [
    "Reader",
    "Security Reader",
    "Log Analytics Reader",
    "Global Reader (tenant identity only, when enabled)",
]

FORBIDDEN_ROLE_HINT = (
    "Do not assign Owner, Contributor, Global Administrator, User Administrator, "
    "Application Administrator, or any write/delete permissions."
)


@dataclass
class AzureAuthSession:
    """Authenticated Azure service principal context."""

    credential: Any
    tenant_id: str
    client_id: str
    auth_method: str
    config: dict[str, Any]


def authenticate_azure(credentials: dict, config: dict) -> AzureAuthSession:
    tenant_id = credentials["tenant_id"].strip()
    client_id = credentials["client_id"].strip()

    try:
        if credentials.get("certificate"):
            credential = CertificateCredential(
                tenant_id=tenant_id,
                client_id=client_id,
                certificate_data=credentials["certificate"].encode()
                if isinstance(credentials["certificate"], str)
                else credentials["certificate"],
            )
            auth_method = "certificate"
        elif credentials.get("client_secret"):
            credential = ClientSecretCredential(
                tenant_id=tenant_id,
                client_id=client_id,
                client_secret=credentials["client_secret"],
            )
            auth_method = "client_secret"
        else:
            raise ConnectorFetchError(
                ConnectorError(
                    code="MissingCredentials",
                    message="client_secret or certificate is required for service principal auth",
                )
            )

        credential.get_token(ARM_SCOPE)
        return AzureAuthSession(
            credential=credential,
            tenant_id=tenant_id,
            client_id=client_id,
            auth_method=auth_method,
            config=config,
        )
    except ClientAuthenticationError as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code="AuthenticationFailed",
                message=str(exc),
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.AZURE, str(exc))} {FORBIDDEN_ROLE_HINT}"
                ),
            )
        ) from exc
    except Exception as exc:
        raise ConnectorFetchError(
            ConnectorError(
                code=exc.__class__.__name__,
                message=str(exc),
                permission_hint=suggest_permission_hint(ProviderType.AZURE, str(exc)),
            )
        ) from exc


def get_token(session: AzureAuthSession, scope: str = ARM_SCOPE) -> str:
    return session.credential.get_token(scope).token
