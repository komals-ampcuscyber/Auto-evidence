"""Azure read-only evidence fetchers via ARM and Microsoft Graph."""

import json
import re
from datetime import datetime
from typing import Any, Callable

import httpx

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.azure.auth import ARM_SCOPE, GRAPH_SCOPE, AzureAuthSession, get_token

ARM_BASE = "https://management.azure.com"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"

SUBSCRIPTION_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

from app.connectors.fetch_errors import http_safe_fetch
from app.db.models import ProviderType


def normalize_subscription_ids(value: Any) -> list[str] | None:
    """
    Accept subscription_ids as a list, JSON array string, comma-separated UUIDs,
    or a single UUID string. Rejects accidental character-split strings from UI text inputs.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        ids = [str(item).strip() for item in value if str(item).strip()]
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    ids = [str(item).strip() for item in parsed if str(item).strip()]
                else:
                    return None
            except json.JSONDecodeError:
                return None
        else:
            parts = re.split(r"[\s,;]+", raw)
            ids = [part.strip() for part in parts if part.strip()]
    else:
        return None

    valid = [sub_id for sub_id in ids if SUBSCRIPTION_UUID.match(sub_id)]
    return valid or None


def list_subscriptions(session: AzureAuthSession) -> list[str]:
    configured = normalize_subscription_ids(session.config.get("subscription_ids"))
    if configured:
        return configured
    token = get_token(session)
    data = _arm_get(token, "/subscriptions", "2022-12-01")
    return [s["subscriptionId"] for s in data.get("value", [])]


def _safe_fetch(label: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return http_safe_fetch(ProviderType.AZURE, label, fn)


def fetch_subscriptions(session: AzureAuthSession, now: datetime) -> list[RawFetchResult]:
    token = get_token(session)
    data = _arm_get(token, "/subscriptions", "2022-12-01")
    records = []
    for sub in data.get("value", []):
        sub_id = sub["subscriptionId"]
        records.append(
            make_raw_result(
                api_source="azure.subscriptions.list",
                resource_type="azure.subscription",
                resource_id=sub_id,
                raw_response=sub,
                fetched_at=now,
            )
        )
    return records


def fetch_resource_inventory(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        rgs = _arm_paginate(token, f"/subscriptions/{sub_id}/resourcegroups", "2021-04-01")
        for rg in rgs:
            records.append(
                make_raw_result(
                    api_source="azure.resource_groups.list",
                    resource_type="azure.resource_group",
                    resource_id=f"{sub_id}/{rg.get('name')}",
                    raw_response={"subscription_id": sub_id, **rg},
                    fetched_at=now,
                )
            )

        resources = _arm_paginate(token, f"/subscriptions/{sub_id}/resources", "2021-04-01")
        for resource in resources:
            records.append(
                make_raw_result(
                    api_source="azure.resources.list",
                    resource_type="azure.resource",
                    resource_id=resource.get("id") or resource.get("name"),
                    raw_response={"subscription_id": sub_id, **resource},
                    fetched_at=now,
                )
            )

        records.append(
            make_raw_result(
                api_source="azure.resources.list",
                resource_type="azure.resource_inventory",
                resource_id=sub_id,
                raw_response={
                    "subscription_id": sub_id,
                    "resource_group_count": len(rgs),
                    "resource_count": len(resources),
                },
                fetched_at=now,
            )
        )
    return records


def fetch_storage_encryption(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        accounts = _arm_paginate(
            token,
            f"/subscriptions/{sub_id}/providers/Microsoft.Storage/storageAccounts",
            "2023-01-01",
        )
        for account in accounts:
            name = account.get("name")
            records.append(
                make_raw_result(
                    api_source="azure.storage.storageAccounts.list",
                    resource_type="azure.storage.account",
                    resource_id=account.get("id") or name,
                    raw_response={
                        "subscription_id": sub_id,
                        "name": name,
                        "location": account.get("location"),
                        "kind": account.get("kind"),
                        "sku": account.get("sku"),
                        "encryption": account.get("properties", {}).get("encryption"),
                        "https_only": account.get("properties", {}).get("supportsHttpsTrafficOnly"),
                        "minimum_tls": account.get("properties", {}).get("minimumTlsVersion"),
                        "public_network_access": account.get("properties", {}).get("publicNetworkAccess"),
                    },
                    fetched_at=now,
                )
            )
    return records


def fetch_key_vaults(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        vaults = _arm_paginate(
            token,
            f"/subscriptions/{sub_id}/providers/Microsoft.KeyVault/vaults",
            "2023-07-01",
        )
        for vault in vaults:
            props = vault.get("properties", {})
            records.append(
                make_raw_result(
                    api_source="azure.keyvault.vaults.list",
                    resource_type="azure.keyvault.vault",
                    resource_id=vault.get("id") or vault.get("name"),
                    raw_response={
                        "subscription_id": sub_id,
                        "name": vault.get("name"),
                        "location": vault.get("location"),
                        "tenant_id": props.get("tenantId"),
                        "sku": props.get("sku"),
                        "enabled_for_deployment": props.get("enabledForDeployment"),
                        "enabled_for_disk_encryption": props.get("enabledForDiskEncryption"),
                        "enabled_for_template_deployment": props.get("enabledForTemplateDeployment"),
                        "enable_soft_delete": props.get("enableSoftDelete"),
                        "soft_delete_retention_days": props.get("softDeleteRetentionInDays"),
                        "enable_purge_protection": props.get("enablePurgeProtection"),
                        "public_network_access": props.get("publicNetworkAccess"),
                        "network_acls": props.get("networkAcls"),
                    },
                    fetched_at=now,
                )
            )
    return records


def fetch_policy_compliance(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        try:
            summary = _arm_post(
                token,
                f"/subscriptions/{sub_id}/providers/Microsoft.PolicyInsights/policyStates/latest/summarize",
                "2019-10-01",
                body={"queryOptions": {"top": 1000}},
            )
        except httpx.HTTPStatusError as exc:
            summary = {"error": exc.response.text, "status_code": exc.response.status_code}

        records.append(
            make_raw_result(
                api_source="azure.policy.policyStates.summarize",
                resource_type="azure.policy.compliance",
                resource_id=sub_id,
                raw_response={"subscription_id": sub_id, "summary": summary},
                fetched_at=now,
            )
        )

        assignments = _arm_paginate(
            token,
            f"/subscriptions/{sub_id}/providers/Microsoft.Authorization/policyAssignments",
            "2022-06-01",
        )
        records.append(
            make_raw_result(
                api_source="azure.authorization.policyAssignments.list",
                resource_type="azure.policy.assignments",
                resource_id=sub_id,
                raw_response={
                    "subscription_id": sub_id,
                    "assignments": assignments,
                    "assignment_count": len(assignments),
                },
                fetched_at=now,
            )
        )
    return records


def fetch_defender_recommendations(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        assessments = _arm_paginate(
            token,
            f"/subscriptions/{sub_id}/providers/Microsoft.Security/assessments",
            "2020-01-01",
        )
        try:
            scores = _arm_get(
                token,
                f"/subscriptions/{sub_id}/providers/Microsoft.Security/secureScores",
                "2020-01-01",
            )
        except httpx.HTTPStatusError as exc:
            scores = {"error": exc.response.text, "status_code": exc.response.status_code}

        records.append(
            make_raw_result(
                api_source="azure.security.assessments.list",
                resource_type="azure.defender.assessments",
                resource_id=sub_id,
                raw_response={
                    "subscription_id": sub_id,
                    "assessments": assessments[:100],
                    "assessment_count": len(assessments),
                    "secure_scores": scores,
                },
                fetched_at=now,
            )
        )
    return records


def fetch_monitor_log_analytics(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        workspaces = _arm_paginate(
            token,
            f"/subscriptions/{sub_id}/providers/Microsoft.OperationalInsights/workspaces",
            "2022-10-01",
        )
        for ws in workspaces:
            records.append(
                make_raw_result(
                    api_source="azure.operationalinsights.workspaces.list",
                    resource_type="azure.monitor.workspace",
                    resource_id=ws.get("id") or ws.get("name"),
                    raw_response={"subscription_id": sub_id, **ws},
                    fetched_at=now,
                )
            )

        try:
            diag = _arm_get(
                token,
                f"/subscriptions/{sub_id}/providers/microsoft.insights/diagnosticSettings",
                "2021-05-01",
            )
        except httpx.HTTPStatusError as exc:
            diag = {"error": exc.response.text, "status_code": exc.response.status_code}

        records.append(
            make_raw_result(
                api_source="azure.insights.diagnosticSettings.list",
                resource_type="azure.monitor.diagnostic_settings",
                resource_id=sub_id,
                raw_response={
                    "subscription_id": sub_id,
                    "workspace_count": len(workspaces),
                    "diagnostic_settings": diag,
                },
                fetched_at=now,
            )
        )
    return records


def fetch_entra_identity(session: AzureAuthSession, now: datetime) -> list[RawFetchResult]:
    if not session.config.get("fetch_tenant_identity", False):
        return [
            make_raw_result(
                api_source="azure.graph.identity",
                resource_type="azure.entra.identity",
                resource_id=session.tenant_id,
                raw_response={
                    "skipped": True,
                    "reason": "Set fetch_tenant_identity=true in config to collect Entra ID posture",
                    "required_roles": ["Global Reader or equivalent read-only directory roles"],
                },
                fetched_at=now,
            )
        ]

    graph_token = get_token(session, GRAPH_SCOPE)
    records: list[RawFetchResult] = []

    try:
        ca_policies = _graph_get(graph_token, "/identity/conditionalAccess/policies")
    except httpx.HTTPStatusError as exc:
        ca_policies = {"error": exc.response.text, "status_code": exc.response.status_code}
    records.append(
        make_raw_result(
            api_source="microsoft.graph.conditionalAccess.policies",
            resource_type="azure.entra.conditional_access",
            resource_id=session.tenant_id,
            raw_response=ca_policies,
            fetched_at=now,
        )
    )

    try:
        auth_methods = _graph_get(graph_token, "/policies/authenticationMethodsPolicy")
    except httpx.HTTPStatusError as exc:
        auth_methods = {"error": exc.response.text, "status_code": exc.response.status_code}
    records.append(
        make_raw_result(
            api_source="microsoft.graph.authenticationMethodsPolicy",
            resource_type="azure.entra.authentication_methods",
            resource_id=session.tenant_id,
            raw_response=auth_methods,
            fetched_at=now,
        )
    )

    try:
        mfa_report = _graph_get(graph_token, "/reports/authenticationMethods/userRegistrationDetails")
    except httpx.HTTPStatusError as exc:
        mfa_report = {"error": exc.response.text, "status_code": exc.response.status_code}

    records.append(
        make_raw_result(
            api_source="microsoft.graph.reports.authenticationMethods",
            resource_type="azure.entra.mfa_registration",
            resource_id=session.tenant_id,
            raw_response=mfa_report,
            fetched_at=now,
        )
    )
    return records


def fetch_purview_accounts(
    session: AzureAuthSession, subscription_ids: list[str], now: datetime
) -> list[RawFetchResult]:
    token = get_token(session)
    records: list[RawFetchResult] = []

    for sub_id in subscription_ids:
        try:
            accounts = _arm_paginate(
                token,
                f"/subscriptions/{sub_id}/providers/Microsoft.Purview/accounts",
                "2021-12-01",
            )
        except httpx.HTTPStatusError as exc:
            accounts = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="azure.purview.accounts.list",
                resource_type="azure.purview.account",
                resource_id=sub_id,
                raw_response={
                    "subscription_id": sub_id,
                    "accounts": accounts,
                    "account_count": len(accounts) if isinstance(accounts, list) else 0,
                },
                fetched_at=now,
            )
        )
    return records


def _arm_get(token: str, path: str, api_version: str) -> dict:
    response = httpx.get(
        f"{ARM_BASE}{path}",
        headers={"Authorization": f"Bearer {token}"},
        params={"api-version": api_version},
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()


def _arm_post(token: str, path: str, api_version: str, body: dict) -> dict:
    response = httpx.post(
        f"{ARM_BASE}{path}",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        params={"api-version": api_version},
        json=body,
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()


def _arm_paginate(token: str, path: str, api_version: str) -> list[dict]:
    items: list[dict] = []
    url = f"{ARM_BASE}{path}"
    params: dict[str, Any] = {"api-version": api_version}
    while url:
        response = httpx.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            params=params if url.startswith(ARM_BASE) else None,
            timeout=60.0,
        )
        response.raise_for_status()
        data = response.json()
        items.extend(data.get("value", []))
        next_link = data.get("nextLink")
        url = next_link
        params = {}
    return items


def _graph_get(token: str, path: str) -> dict:
    response = httpx.get(
        f"{GRAPH_BASE}{path}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()
