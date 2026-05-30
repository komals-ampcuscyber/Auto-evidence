"""Jira read-only evidence fetchers."""

from datetime import datetime
from typing import Any, Callable

from jira import JIRA
from jira.exceptions import JIRAError

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.jira.auth import JiraAuthSession
from app.connectors.jira.queries import (
    FULL_SYNC_QUERY_KEYS,
    ISSUE_QUERIES,
    IssueQuery,
    build_jql,
)

ISSUE_FIELDS = (
    "summary,status,issuetype,project,assignee,reporter,created,updated,resolution,"
    "comment,attachment,labels,priority,description"
)
MAX_ISSUES_PER_QUERY = 100


from app.connectors.fetch_errors import jira_safe_fetch


def _safe_fetch(label: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return jira_safe_fetch(label, fn)


def resolve_project_keys(session: JiraAuthSession) -> list[str]:
    if keys := session.config.get("project_keys"):
        return list(keys)
    return [p.key for p in session.client.projects()]


def fetch_projects(session: JiraAuthSession, project_keys: list[str], now: datetime) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for key in project_keys:
        project = session.client.project(key)
        records.append(
            make_raw_result(
                api_source="jira.projects.get",
                resource_type="jira.project",
                resource_id=key,
                raw_response={
                    "key": project.key,
                    "name": project.name,
                    "project_type": getattr(project, "projectTypeKey", None),
                    "lead": _serialize_user(getattr(project, "lead", None)),
                },
                fetched_at=now,
            )
        )
    return records


def fetch_workflows(session: JiraAuthSession, now: datetime) -> list[RawFetchResult]:
    """Workflow schemes are optional — not all Jira Cloud API clients expose them."""
    try:
        schemes = session.client.workflow_schemes()
        return [
            make_raw_result(
                api_source="jira.workflow_schemes.get",
                resource_type="jira.workflows",
                resource_id="all",
                raw_response={"workflow_schemes": [w.raw for w in schemes]},
                fetched_at=now,
            )
        ]
    except (AttributeError, JIRAError):
        return [
            make_raw_result(
                api_source="jira.workflow_schemes.get",
                resource_type="jira.workflows",
                resource_id="all",
                raw_response={"workflow_schemes": [], "note": "workflow_schemes API unavailable"},
                fetched_at=now,
            )
        ]


def fetch_issues_by_query(
    session: JiraAuthSession,
    query: IssueQuery,
    project_keys: list[str],
    now: datetime,
) -> list[RawFetchResult]:
    lookback_days = int(session.config.get("lookback_days", 90))
    include_attachments = bool(session.config.get("include_attachments", False))
    jql_overrides = session.config.get("jql_overrides") or {}

    jql = jql_overrides.get(query.key) or build_jql(query, project_keys, lookback_days)
    jira = session.client

    issues = jira.search_issues(
        jql,
        maxResults=MAX_ISSUES_PER_QUERY,
        fields=ISSUE_FIELDS,
        expand="changelog",
    )

    records: list[RawFetchResult] = []
    for issue in issues:
        records.append(
            make_raw_result(
                api_source="jira.search.search",
                resource_type=query.resource_type,
                resource_id=issue.key,
                raw_response=_serialize_issue(issue, include_attachments=include_attachments),
                fetched_at=now,
            )
        )

    records.append(
        make_raw_result(
            api_source="jira.search.search",
            resource_type="jira.issue_search",
            resource_id=query.key,
            raw_response={
                "query_key": query.key,
                "description": query.description,
                "jql": jql,
                "issue_count": len(issues),
                "issue_keys": [i.key for i in issues],
            },
            fetched_at=now,
        )
    )
    return records


def fetch_query_keys(
    session: JiraAuthSession,
    project_keys: list[str],
    query_keys: list[str],
    now: datetime,
) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for key in query_keys:
        query = ISSUE_QUERIES[key]
        records.extend(fetch_issues_by_query(session, query, project_keys, now))
    return records


def _serialize_issue(issue, *, include_attachments: bool) -> dict[str, Any]:
    fields = issue.fields
    changelog = _serialize_changelog(issue)
    comments = _serialize_comments(fields)
    attachments = _serialize_attachments(fields, include_content=include_attachments)

    return {
        "key": issue.key,
        "id": issue.id,
        "summary": getattr(fields, "summary", None),
        "description": getattr(fields, "description", None),
        "status": _serialize_status(getattr(fields, "status", None)),
        "issuetype": _serialize_named(getattr(fields, "issuetype", None)),
        "project": _serialize_named(getattr(fields, "project", None)),
        "priority": _serialize_named(getattr(fields, "priority", None)),
        "labels": list(getattr(fields, "labels", []) or []),
        "assignee": _serialize_user(getattr(fields, "assignee", None)),
        "reporter": _serialize_user(getattr(fields, "reporter", None)),
        "created": str(getattr(fields, "created", "")),
        "updated": str(getattr(fields, "updated", "")),
        "resolution": _serialize_named(getattr(fields, "resolution", None)),
        "approval_status": _extract_approval_status(fields, changelog),
        "workflow_history": changelog,
        "comments": comments,
        "attachments": attachments,
        "timestamps": {
            "created": str(getattr(fields, "created", "")),
            "updated": str(getattr(fields, "updated", "")),
        },
    }


def _serialize_changelog(issue) -> list[dict[str, Any]]:
    histories = []
    changelog = getattr(issue, "changelog", None)
    if not changelog:
        return histories
    for history in getattr(changelog, "histories", []) or []:
        items = []
        for item in getattr(history, "items", []) or []:
            items.append(
                {
                    "field": getattr(item, "field", None),
                    "from": getattr(item, "fromString", None),
                    "to": getattr(item, "toString", None),
                }
            )
        histories.append(
            {
                "id": getattr(history, "id", None),
                "author": _serialize_user(getattr(history, "author", None)),
                "created": str(getattr(history, "created", "")),
                "items": items,
            }
        )
    return histories


def _serialize_comments(fields) -> list[dict[str, Any]]:
    comment_block = getattr(fields, "comment", None)
    if not comment_block:
        return []
    comments = []
    for comment in getattr(comment_block, "comments", []) or []:
        comments.append(
            {
                "id": getattr(comment, "id", None),
                "author": _serialize_user(getattr(comment, "author", None)),
                "body": getattr(comment, "body", None),
                "created": str(getattr(comment, "created", "")),
                "updated": str(getattr(comment, "updated", "")),
            }
        )
    return comments


def _serialize_attachments(fields, *, include_content: bool) -> list[dict[str, Any]]:
    attachments = getattr(fields, "attachment", None) or []
    serialized = []
    for attachment in attachments:
        entry = {
            "id": getattr(attachment, "id", None),
            "filename": getattr(attachment, "filename", None),
            "mimeType": getattr(attachment, "mimeType", None),
            "size": getattr(attachment, "size", None),
            "created": str(getattr(attachment, "created", "")),
            "author": _serialize_user(getattr(attachment, "author", None)),
        }
        if include_content:
            entry["content_url"] = getattr(attachment, "content", None)
        serialized.append(entry)
    return serialized


def _extract_approval_status(fields, changelog: list[dict[str, Any]]) -> dict[str, Any]:
    status = _serialize_status(getattr(fields, "status", None))
    transitions = []
    for history in changelog:
        for item in history.get("items", []):
            if item.get("field") == "status":
                transitions.append(
                    {
                        "from": item.get("from"),
                        "to": item.get("to"),
                        "at": history.get("created"),
                        "author": history.get("author"),
                    }
                )
    return {"current_status": status, "status_transitions": transitions}


def _serialize_status(status) -> dict[str, Any] | None:
    if not status:
        return None
    category = getattr(status, "statusCategory", None)
    return {
        "name": getattr(status, "name", None),
        "id": getattr(status, "id", None),
        "category": getattr(category, "name", None) if category else None,
    }


def _serialize_named(obj) -> dict[str, Any] | None:
    if not obj:
        return None
    return {"id": getattr(obj, "id", None), "name": getattr(obj, "name", None)}


def _serialize_user(user) -> dict[str, Any] | None:
    if not user:
        return None
    return {
        "accountId": getattr(user, "accountId", None),
        "displayName": getattr(user, "displayName", None),
        "emailAddress": getattr(user, "emailAddress", None),
    }
