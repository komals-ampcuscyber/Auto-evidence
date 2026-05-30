"""GitHub read-only evidence fetchers (GitHub App installation token)."""

from datetime import datetime
from typing import Any, Callable

import httpx
from github import Github, GithubException

from app.connectors.base import RawFetchResult, make_raw_result
from app.connectors.github.auth import GitHubAuthSession, api_get, api_paginate

PROTECTED_BRANCHES = ("main", "master")


from app.connectors.fetch_errors import github_safe_fetch


def _safe_fetch(label: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return github_safe_fetch(label, fn)


def _serialize_repo(repo: Any) -> dict[str, Any]:
    raw = getattr(repo, "raw", None) or getattr(repo, "raw_data", None)
    if isinstance(raw, dict):
        return raw
    return {
        "id": getattr(repo, "id", None),
        "name": getattr(repo, "name", None),
        "full_name": getattr(repo, "full_name", None),
        "private": getattr(repo, "private", None),
        "default_branch": getattr(repo, "default_branch", None),
    }


def list_installation_repositories(auth: GitHubAuthSession) -> list[dict[str, Any]]:
    if auth.installation_id:
        all_repos: list[dict[str, Any]] = []
        page = 1
        while True:
            data = api_get(auth.token, "/installation/repositories", {"per_page": 100, "page": page})
            batch = data.get("repositories", [])
            all_repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1
    else:
        gh = auth.github
        if auth.organization:
            org = gh.get_organization(auth.organization)
            all_repos = [_serialize_repo(r) for r in org.get_repos(type="all")[:100]]
        else:
            all_repos = [_serialize_repo(r) for r in gh.get_user().get_repos(type="all")[:100]]

    if config_repos := auth.config.get("repositories"):
        allowed = set(config_repos)
        all_repos = [r for r in all_repos if r.get("full_name") in allowed]
    return all_repos


def fetch_organization_mfa(auth: GitHubAuthSession, now: datetime) -> list[RawFetchResult]:
    org = auth.organization
    if not org:
        return []

    org_data = api_get(auth.token, f"/orgs/{org}")
    return [
        make_raw_result(
            api_source="github.orgs.get",
            resource_type="github.organization",
            resource_id=org,
            raw_response={
                "login": org_data.get("login"),
                "two_factor_requirement_enabled": org_data.get("two_factor_requirement_enabled"),
                "members_can_create_public_repositories": org_data.get("members_can_create_public_repositories"),
                "default_repository_permission": org_data.get("default_repository_permission"),
                "plan": org_data.get("plan"),
            },
            fetched_at=now,
        )
    ]


def fetch_admin_users(auth: GitHubAuthSession, now: datetime) -> list[RawFetchResult]:
    org = auth.organization
    if not org:
        return []

    admins = api_paginate(auth.token, f"/orgs/{org}/members", {"role": "admin"})
    return [
        make_raw_result(
            api_source="github.orgs.list_members",
            resource_type="github.organization.admins",
            resource_id=org,
            raw_response={"admins": admins, "count": len(admins)},
            fetched_at=now,
        )
    ]


def fetch_teams_and_members(auth: GitHubAuthSession, now: datetime) -> list[RawFetchResult]:
    org = auth.organization
    if not org:
        return []

    records: list[RawFetchResult] = []
    teams = api_paginate(auth.token, f"/orgs/{org}/teams")
    for team in teams:
        slug = team.get("slug", team.get("name", "unknown"))
        members = api_paginate(auth.token, f"/orgs/{org}/teams/{slug}/members")
        records.append(
            make_raw_result(
                api_source="github.orgs.list_team_members",
                resource_type="github.team",
                resource_id=f"{org}/{slug}",
                raw_response={"team": team, "members": members, "member_count": len(members)},
                fetched_at=now,
            )
        )
    return records


def fetch_repository_metadata(repos: list[dict], now: datetime) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for repo in repos:
        full_name = repo.get("full_name", repo.get("name", "unknown"))
        records.append(
            make_raw_result(
                api_source="github.repos.get",
                resource_type="github.repository",
                resource_id=full_name,
                raw_response={
                    "name": repo.get("name"),
                    "full_name": full_name,
                    "private": repo.get("private"),
                    "visibility": repo.get("visibility"),
                    "default_branch": repo.get("default_branch"),
                    "archived": repo.get("archived"),
                    "fork": repo.get("fork"),
                    "security_and_analysis": repo.get("security_and_analysis"),
                },
                fetched_at=now,
            )
        )
    return records


def fetch_branch_protection(auth: GitHubAuthSession, repos: list[dict], now: datetime) -> list[RawFetchResult]:
    gh: Github = auth.github
    records: list[RawFetchResult] = []

    for repo_data in repos:
        full_name = repo_data.get("full_name")
        if not full_name:
            continue
        repo = gh.get_repo(full_name)
        branches_to_check = {repo.default_branch}
        branches_to_check.update(PROTECTED_BRANCHES)

        for branch_name in branches_to_check:
            api_source = "github.repos.get_branch_protection"
            try:
                branch = repo.get_branch(branch_name)
                try:
                    protection = branch.get_protection()
                    raw_response = {
                        "branch": branch_name,
                        "required_reviews": protection.required_pull_request_reviews is not None,
                        "required_status_checks": protection.required_status_checks is not None,
                        "enforce_admins": (
                            protection.enforce_admins.enabled if protection.enforce_admins else False
                        ),
                        "raw_protection": protection.raw if hasattr(protection, "raw") else None,
                    }
                except GithubException as exc:
                    raw_response = {
                        "branch": branch_name,
                        "error": exc.data.get("message", str(exc)) if exc.data else str(exc),
                    }
            except GithubException as exc:
                if exc.status == 404:
                    continue
                raw_response = {"branch": branch_name, "error": str(exc)}

            records.append(
                make_raw_result(
                    api_source=api_source,
                    resource_type="github.branch_protection",
                    resource_id=f"{full_name}/{branch_name}",
                    raw_response=raw_response,
                    fetched_at=now,
                )
            )
    return records


def fetch_secret_scanning(auth: GitHubAuthSession, repos: list[dict], now: datetime) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for repo in repos:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        owner, name = full_name.split("/", 1)
        status = repo.get("security_and_analysis", {}).get("secret_scanning", {})
        alerts: list[Any] = []
        try:
            alerts = api_paginate(auth.token, f"/repos/{owner}/{name}/secret-scanning/alerts")
        except httpx.HTTPStatusError as exc:
            alerts = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="github.repos.secret_scanning.alerts",
                resource_type="github.secret_scanning",
                resource_id=full_name,
                raw_response={"status": status, "alerts": alerts, "alert_count": len(alerts)},
                fetched_at=now,
            )
        )
    return records


def fetch_dependabot_alerts(auth: GitHubAuthSession, repos: list[dict], now: datetime) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for repo in repos:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        owner, name = full_name.split("/", 1)
        alerts: list[Any] = []
        try:
            alerts = api_paginate(auth.token, f"/repos/{owner}/{name}/dependabot/alerts")
        except httpx.HTTPStatusError as exc:
            alerts = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="github.repos.dependabot.alerts",
                resource_type="github.dependabot",
                resource_id=full_name,
                raw_response={"alerts": alerts, "alert_count": len(alerts)},
                fetched_at=now,
            )
        )
    return records


def fetch_code_scanning(auth: GitHubAuthSession, repos: list[dict], now: datetime) -> list[RawFetchResult]:
    records: list[RawFetchResult] = []
    for repo in repos:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        owner, name = full_name.split("/", 1)
        alerts: list[Any] = []
        try:
            alerts = api_paginate(auth.token, f"/repos/{owner}/{name}/code-scanning/alerts")
        except httpx.HTTPStatusError as exc:
            alerts = [{"error": exc.response.text, "status_code": exc.response.status_code}]
        records.append(
            make_raw_result(
                api_source="github.repos.code_scanning.alerts",
                resource_type="github.code_scanning",
                resource_id=full_name,
                raw_response={"alerts": alerts, "alert_count": len(alerts)},
                fetched_at=now,
            )
        )
    return records
