"""GCP read-only evidence fetchers."""

from datetime import datetime
from typing import Any, Callable

import httpx

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.gcp.auth import GCPAuthSession, get_access_token

CRM_BASE = "https://cloudresourcemanager.googleapis.com/v1"
IAM_BASE = "https://iam.googleapis.com/v1"
STORAGE_BASE = "https://storage.googleapis.com/storage/v1"
LOGGING_BASE = "https://logging.googleapis.com/v2"
KMS_BASE = "https://cloudkms.googleapis.com/v1"
COMPUTE_BASE = "https://compute.googleapis.com/compute/v1"
SCC_BASE = "https://securitycenter.googleapis.com/v1"


from app.connectors.fetch_errors import http_safe_fetch
from app.db.models import ProviderType


def _safe_fetch(label: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return http_safe_fetch(ProviderType.GCP, label, fn)


def resolve_project_ids(session: GCPAuthSession) -> list[str]:
    if configured := session.config.get("project_ids"):
        return list(configured)
    if session.config.get("project_id"):
        return [session.config["project_id"]]
    if session.organization_id:
        token = get_access_token(session)
        org_id = session.organization_id.replace("organizations/", "")
        projects = _api_get_paginated(
            token,
            f"{CRM_BASE}/projects",
            params={"filter": f"parent.type:organization parent.id:{org_id}"},
        )
        return [p["projectId"] for p in projects if p.get("lifecycleState") == "ACTIVE"]
    return [session.project_id]


def fetch_projects(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        project = _api_get(token, f"{CRM_BASE}/projects/{project_id}")
        records.append(
            make_raw_result(
                api_source="cloudresourcemanager.projects.get",
                resource_type="gcp.project",
                resource_id=project_id,
                raw_response=project,
                fetched_at=now,
            )
        )
    return records


def fetch_iam_policies(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        policy = _api_post(token, f"{CRM_BASE}/projects/{project_id}:getIamPolicy", body={})
        records.append(
            make_raw_result(
                api_source="cloudresourcemanager.projects.getIamPolicy",
                resource_type="gcp.iam.policy",
                resource_id=f"projects/{project_id}",
                raw_response={"project_id": project_id, "policy": policy},
                fetched_at=now,
            )
        )
    return records


def fetch_service_accounts(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        accounts = _api_get_paginated(
            token,
            f"{IAM_BASE}/projects/{project_id}/serviceAccounts",
        )
        for account in accounts:
            records.append(
                make_raw_result(
                    api_source="iam.projects.serviceAccounts.list",
                    resource_type="gcp.iam.service_account",
                    resource_id=account.get("email") or account.get("name"),
                    raw_response={"project_id": project_id, **account},
                    fetched_at=now,
                )
            )
    return records


def fetch_storage_buckets(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        data = _api_get(token, f"{STORAGE_BASE}/b", params={"project": project_id})
        buckets = data.get("items", [])
        for bucket in buckets:
            bucket_name = bucket.get("name")
            try:
                detail = _api_get(
                    token,
                    f"{STORAGE_BASE}/b/{bucket_name}",
                    params={"projection": "full"},
                )
            except httpx.HTTPStatusError as exc:
                detail = {"error": exc.response.text, "status_code": exc.response.status_code}

            records.append(
                make_raw_result(
                    api_source="storage.buckets.get",
                    resource_type="gcp.storage.bucket",
                    resource_id=bucket_name,
                    raw_response={
                        "project_id": project_id,
                        "bucket": bucket,
                        "detail": detail,
                        "encryption": detail.get("encryption") if isinstance(detail, dict) else None,
                        "iam_configuration": detail.get("iamConfiguration") if isinstance(detail, dict) else None,
                    },
                    fetched_at=now,
                )
            )
    return records


def fetch_logging(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        sinks = _api_get_paginated(token, f"{LOGGING_BASE}/projects/{project_id}/sinks")
        records.append(
            make_raw_result(
                api_source="logging.projects.sinks.list",
                resource_type="gcp.logging.sinks",
                resource_id=project_id,
                raw_response={"project_id": project_id, "sinks": sinks, "sink_count": len(sinks)},
                fetched_at=now,
            )
        )

        try:
            logs = _api_get(token, f"{LOGGING_BASE}/projects/{project_id}/logs", params={"pageSize": 50})
        except httpx.HTTPStatusError as exc:
            logs = {"error": exc.response.text, "status_code": exc.response.status_code}

        records.append(
            make_raw_result(
                api_source="logging.projects.logs.list",
                resource_type="gcp.logging.status",
                resource_id=project_id,
                raw_response={"project_id": project_id, "logs": logs},
                fetched_at=now,
            )
        )
    return records


def fetch_kms_keys(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        locations_data = _api_get(token, f"{KMS_BASE}/projects/{project_id}/locations")
        for location in locations_data.get("locations", []):
            location_id = location.get("locationId")
            if not location_id:
                continue
            key_rings = _api_get_paginated(
                token,
                f"{KMS_BASE}/projects/{project_id}/locations/{location_id}/keyRings",
            )
            for key_ring in key_rings:
                ring_name = key_ring.get("name", "").split("/")[-1]
                crypto_keys = _api_get_paginated(
                    token,
                    f"{KMS_BASE}/projects/{project_id}/locations/{location_id}/keyRings/{ring_name}/cryptoKeys",
                )
                for key in crypto_keys:
                    records.append(
                        make_raw_result(
                            api_source="cloudkms.projects.locations.keyRings.cryptoKeys.list",
                            resource_type="gcp.kms.crypto_key",
                            resource_id=key.get("name"),
                            raw_response={"project_id": project_id, **key},
                            fetched_at=now,
                        )
                    )
    return records


def fetch_security_findings(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    if session.organization_id:
        org_id = session.organization_id.replace("organizations/", "")
        try:
            findings = _api_get_paginated(
                token,
                f"{SCC_BASE}/organizations/{org_id}/sources/-/findings",
                params={"pageSize": 100},
            )
        except httpx.HTTPStatusError as exc:
            findings = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="securitycenter.organizations.findings.list",
                resource_type="gcp.security.finding",
                resource_id=f"organizations/{org_id}",
                raw_response={"organization_id": org_id, "findings": findings, "finding_count": len(findings)},
                fetched_at=now,
            )
        )
        return records

    for project_id in project_ids:
        try:
            findings = _api_get_paginated(
                token,
                f"{SCC_BASE}/projects/{project_id}/sources/-/findings",
                params={"pageSize": 100},
            )
        except httpx.HTTPStatusError as exc:
            findings = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="securitycenter.projects.findings.list",
                resource_type="gcp.security.finding",
                resource_id=project_id,
                raw_response={"project_id": project_id, "findings": findings, "finding_count": len(findings)},
                fetched_at=now,
            )
        )
    return records


def fetch_firewall_rules(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []

    for project_id in project_ids:
        firewalls = _api_get_paginated(
            token,
            f"{COMPUTE_BASE}/projects/{project_id}/global/firewalls",
        )
        for rule in firewalls:
            records.append(
                make_raw_result(
                    api_source="compute.firewalls.list",
                    resource_type="gcp.compute.firewall",
                    resource_id=rule.get("name"),
                    raw_response={"project_id": project_id, **rule},
                    fetched_at=now,
                )
            )
    return records


def fetch_dlp(session: GCPAuthSession, project_ids: list[str], now: datetime) -> list[RawFetchResult]:
    token = get_access_token(session)
    records: list[RawFetchResult] = []
    dlp_base = "https://dlp.googleapis.com/v2"

    for project_id in project_ids:
        inspect_templates = _dlp_list(
            token,
            f"{dlp_base}/projects/{project_id}/inspectTemplates",
            "inspectTemplates",
        )
        job_triggers = _dlp_list(
            token,
            f"{dlp_base}/projects/{project_id}/jobTriggers",
            "jobTriggers",
        )

        records.append(
            make_raw_result(
                api_source="dlp.projects.inspectTemplates.list",
                resource_type="gcp.dlp.inspect_templates",
                resource_id=project_id,
                raw_response={
                    "project_id": project_id,
                    "inspect_templates": inspect_templates,
                    "template_count": len(inspect_templates) if isinstance(inspect_templates, list) else 0,
                },
                fetched_at=now,
            )
        )
        records.append(
            make_raw_result(
                api_source="dlp.projects.jobTriggers.list",
                resource_type="gcp.dlp.job_triggers",
                resource_id=project_id,
                raw_response={
                    "project_id": project_id,
                    "job_triggers": job_triggers,
                    "trigger_count": len(job_triggers) if isinstance(job_triggers, list) else 0,
                },
                fetched_at=now,
            )
        )
    return records


def _dlp_list(token: str, url: str, result_key: str) -> list:
    items: list = []
    page_token: str | None = None
    while True:
        params: dict = {"pageSize": 100}
        if page_token:
            params["pageToken"] = page_token
        try:
            data = _api_get(token, url, params)
        except httpx.HTTPStatusError as exc:
            return [{"error": exc.response.text, "status_code": exc.response.status_code}]
        items.extend(data.get(result_key, []))
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return items


def _api_get(token: str, url: str, params: dict | None = None) -> dict:
    response = httpx.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()


def _api_post(token: str, url: str, body: dict) -> dict:
    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=body,
        timeout=60.0,
    )
    response.raise_for_status()
    return response.json()


def _api_get_paginated(token: str, url: str, params: dict | None = None) -> list[dict]:
    items: list[dict] = []
    params = dict(params or {})
    next_page_token = None
    while True:
        if next_page_token:
            params["pageToken"] = next_page_token
        data = _api_get(token, url, params=params)
        if "items" in data:
            items.extend(data.get("items", []))
        elif "accounts" in data:
            items.extend(data.get("accounts", []))
        elif "findings" in data:
            items.extend(data.get("findings", []))
        elif "keyRings" in data:
            items.extend(data.get("keyRings", []))
        elif "cryptoKeys" in data:
            items.extend(data.get("cryptoKeys", []))
        elif "sinks" in data:
            items.extend(data.get("sinks", []))
        elif "projects" in data:
            items.extend(data.get("projects", []))
        next_page_token = data.get("nextPageToken")
        if not next_page_token:
            break
    return items
