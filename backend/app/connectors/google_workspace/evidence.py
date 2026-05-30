"""Google Workspace read-only evidence collection."""

from datetime import datetime, timedelta
from typing import Any, Callable

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.google_common.auth import GoogleAuthSession, build_api_service

DEFAULT_LOOKBACK_DAYS = 7
USER_FIELDS = (
    "users(primaryEmail,id,name,isEnrolledIn2Sv,isEnforcedIn2Sv,"
    "isMailboxSetup,suspended,creationTime,lastLoginTime,orgUnitPath)"
)


def _lookback_start(config: dict, now: datetime) -> str:
    days = int(config.get("lookback_days") or DEFAULT_LOOKBACK_DAYS)
    return (now - timedelta(days=days)).isoformat() + "Z"


def _paginate(
    request_fn: Callable[..., dict],
    items_key: str,
    *,
    max_pages: int | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page_token: str | None = None
    pages = 0
    while True:
        kwargs: dict[str, Any] = {}
        if page_token:
            kwargs["pageToken"] = page_token
        result = request_fn(**kwargs)
        items.extend(result.get(items_key, []))
        pages += 1
        page_token = result.get("nextPageToken")
        if not page_token or (max_pages is not None and pages >= max_pages):
            break
    return items


from app.connectors.fetch_errors import generic_safe_fetch
from app.db.models import ProviderType


def _safe_fetch(step: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return generic_safe_fetch(ProviderType.GOOGLE_WORKSPACE, step, fn)


def fetch_users(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    directory = build_api_service(session, "admin", "directory_v1")
    domain = session.domain
    customer = "my_customer"

    def list_users(**kwargs):
        params: dict[str, Any] = {
            "customer": customer,
            "maxResults": 500,
            "orderBy": "email",
            "projection": "full",
            "fields": USER_FIELDS,
        }
        if domain:
            params["domain"] = domain
        params.update(kwargs)
        return directory.users().list(**params).execute()

    users = _paginate(list_users, "users")
    resource_id = domain or customer
    return [
        make_raw_result(
            api_source="google.admin.directory.users.list",
            resource_type="google_workspace.user",
            resource_id=resource_id,
            raw_response={"users": users, "count": len(users), "domain": domain},
            fetched_at=now,
        )
    ]


def fetch_groups(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    directory = build_api_service(session, "admin", "directory_v1")
    domain = session.domain

    def list_groups(**kwargs):
        params: dict[str, Any] = {"maxResults": 200}
        if domain:
            params["domain"] = domain
        else:
            params["customer"] = "my_customer"
        params.update(kwargs)
        return directory.groups().list(**params).execute()

    groups = _paginate(list_groups, "groups")
    resource_id = domain or "all"
    return [
        make_raw_result(
            api_source="google.admin.directory.groups.list",
            resource_type="google_workspace.groups",
            resource_id=resource_id,
            raw_response={"groups": groups, "count": len(groups), "domain": domain},
            fetched_at=now,
        )
    ]


def fetch_two_step_verification(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    directory = build_api_service(session, "admin", "directory_v1")
    domain = session.domain

    def list_users(**kwargs):
        params: dict[str, Any] = {
            "customer": "my_customer",
            "maxResults": 500,
            "projection": "full",
            "fields": USER_FIELDS,
        }
        if domain:
            params["domain"] = domain
        params.update(kwargs)
        return directory.users().list(**params).execute()

    users = _paginate(list_users, "users")
    statuses = [
        {
            "primaryEmail": u.get("primaryEmail"),
            "id": u.get("id"),
            "isEnrolledIn2Sv": u.get("isEnrolledIn2Sv"),
            "isEnforcedIn2Sv": u.get("isEnforcedIn2Sv"),
            "suspended": u.get("suspended"),
        }
        for u in users
    ]
    enrolled = sum(1 for s in statuses if s.get("isEnrolledIn2Sv"))
    enforced = sum(1 for s in statuses if s.get("isEnforcedIn2Sv"))
    resource_id = domain or "all"
    return [
        make_raw_result(
            api_source="google.admin.directory.users.list",
            resource_type="google_workspace.two_step_verification",
            resource_id=resource_id,
            raw_response={
                "users": statuses,
                "count": len(statuses),
                "enrolled_count": enrolled,
                "enforced_count": enforced,
                "not_enrolled_count": len(statuses) - enrolled,
            },
            fetched_at=now,
        )
    ]


def fetch_login_events(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    reports = build_api_service(session, "admin", "reports_v1")
    start_time = _lookback_start(session.config, now)

    def list_activities(**kwargs):
        params: dict[str, Any] = {
            "userKey": "all",
            "applicationName": "login",
            "startTime": start_time,
            "maxResults": 1000,
        }
        params.update(kwargs)
        return reports.activities().list(**params).execute()

    activities = _paginate(list_activities, "items", max_pages=10)
    return [
        make_raw_result(
            api_source="google.admin.reports.activities.list",
            resource_type="google_workspace.login_events",
            resource_id="login",
            raw_response={
                "activities": activities,
                "count": len(activities),
                "application_name": "login",
                "start_time": start_time,
            },
            fetched_at=now,
        )
    ]


def fetch_admin_audit(session: GoogleAuthSession, now: datetime) -> list[RawFetchResult]:
    reports = build_api_service(session, "admin", "reports_v1")
    start_time = _lookback_start(session.config, now)

    def list_activities(**kwargs):
        params: dict[str, Any] = {
            "userKey": "all",
            "applicationName": "admin",
            "startTime": start_time,
            "maxResults": 1000,
        }
        params.update(kwargs)
        return reports.activities().list(**params).execute()

    activities = _paginate(list_activities, "items", max_pages=10)
    return [
        make_raw_result(
            api_source="google.admin.reports.activities.list",
            resource_type="google_workspace.admin_audit",
            resource_id="admin_audit",
            raw_response={
                "activities": activities,
                "count": len(activities),
                "application_name": "admin",
                "start_time": start_time,
            },
            fetched_at=now,
        )
    ]
