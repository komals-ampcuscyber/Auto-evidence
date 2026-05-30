"""JQL query templates for Jira evidence collection."""

from dataclasses import dataclass


@dataclass(frozen=True)
class IssueQuery:
    """Read-only JQL definition for a ticket category."""

    key: str
    resource_type: str
    jql_template: str
    description: str


def project_clause(project_keys: list[str]) -> str:
    if len(project_keys) == 1:
        return f'project = "{project_keys[0]}"'
    keys = ", ".join(project_keys)
    return f"project in ({keys})"


def build_jql(query: IssueQuery, project_keys: list[str], lookback_days: int) -> str:
    projects = project_clause(project_keys)
    return query.jql_template.format(projects=projects, lookback_days=lookback_days)


ISSUE_QUERIES: dict[str, IssueQuery] = {
    "change_requests": IssueQuery(
        key="change_requests",
        resource_type="jira.change_issue",
        description="Change request tickets",
        jql_template=(
            '{projects} AND issuetype = Change AND updated >= -{lookback_days}d '
            "ORDER BY updated DESC"
        ),
    ),
    "change_approval": IssueQuery(
        key="change_approval",
        resource_type="jira.change_issue",
        description="Approved or completed change tickets",
        jql_template=(
            '{projects} AND issuetype = Change AND status in (Approved, Done) '
            "AND updated >= -{lookback_days}d ORDER BY updated DESC"
        ),
    ),
    "remediation": IssueQuery(
        key="remediation",
        resource_type="jira.remediation_issue",
        description="Remediation tickets",
        jql_template=(
            '{projects} AND (issuetype in (Bug, Task) OR labels = remediation) '
            "AND updated >= -{lookback_days}d ORDER BY updated DESC"
        ),
    ),
    "incident": IssueQuery(
        key="incident",
        resource_type="jira.incident_issue",
        description="Incident tickets",
        jql_template=(
            '{projects} AND issuetype = Incident AND updated >= -{lookback_days}d '
            "ORDER BY updated DESC"
        ),
    ),
    "risk_acceptance": IssueQuery(
        key="risk_acceptance",
        resource_type="jira.risk_acceptance_issue",
        description="Risk acceptance tickets",
        jql_template=(
            '{projects} AND (issuetype = "Risk Acceptance" OR labels = risk-acceptance) '
            "AND updated >= -{lookback_days}d ORDER BY updated DESC"
        ),
    ),
}

JOB_QUERY_KEYS: dict[str, list[str]] = {
    "jira_change_approval": ["change_approval", "change_requests"],
    "jira_remediation_tickets": ["remediation"],
    "jira_incident_tickets": ["incident"],
    "jira_risk_acceptance_tickets": ["risk_acceptance"],
}

FULL_SYNC_QUERY_KEYS = [
    "change_requests",
    "change_approval",
    "remediation",
    "incident",
    "risk_acceptance",
]
