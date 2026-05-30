"""GitHub connector - read-only evidence via GitHub App installation token."""

from datetime import datetime

from github import Auth, Github, GithubException

from app.connectors.base import (
    ConnectorAuthContext,
    ConnectorTestResult,
    RawFetchResult,
    StandardConnector,
)
from app.connectors.connection_errors import suggest_permission_hint
from app.connectors.errors import ConnectorError, ConnectorFetchError
from app.connectors.github import evidence as gh_evidence
from app.connectors.github.auth import (
    FORBIDDEN_PERMISSION_HINT,
    READ_ONLY_PERMISSIONS,
    GitHubAuthSession,
    authenticate_github_app,
)
from app.db.models import ProviderType

FULL_SYNC_STEPS = [
    "organization_mfa",
    "admin_users",
    "teams",
    "repositories",
    "branch_protection",
    "secret_scanning",
    "dependabot",
    "code_scanning",
]

JOB_FETCHERS = {
    "github_mfa_enforcement": ["organization_mfa", "admin_users"],
    "github_branch_protection": ["repositories", "branch_protection"],
    "github_secret_scanning": ["repositories", "secret_scanning"],
    "github_dependabot_alerts": ["repositories", "dependabot"],
    "github_code_scanning": ["repositories", "code_scanning"],
}


class GitHubConnector(StandardConnector):
    """
    GitHub evidence connector using GitHub App installation access tokens.

    Authentication: GitHub App (app_id + installation_id + private_key).
    Personal access tokens are supported only as a legacy fallback for connection tests.
    """

    provider = ProviderType.GITHUB

    @property
    def required_credentials(self) -> list[str]:
        return ["app_id", "installation_id", "private_key"]

    @property
    def read_only_scopes(self) -> list[str]:
        return READ_ONLY_PERMISSIONS

    def authenticate(self, credentials: dict, config: dict) -> ConnectorAuthContext:
        if self._is_github_app(credentials):
            session = authenticate_github_app(credentials, config)
        else:
            session = self._legacy_pat_session(credentials, config)
        return ConnectorAuthContext(provider=self.provider, config=config, client=session)

    def test_connection(self, credentials: dict, config: dict) -> ConnectorTestResult:
        try:
            if self._is_github_app(credentials):
                session = authenticate_github_app(credentials, config)
                repos = gh_evidence.list_installation_repositories(session)
                return ConnectorTestResult(
                    success=True,
                    message="GitHub App installation token generated successfully",
                    account_id=session.account_login,
                    org_id=session.organization,
                    details={
                        "installation_id": session.installation_id,
                        "app_id": session.app_id,
                        "account_type": session.account_type,
                        "organization": session.organization,
                        "repository_count": len(repos),
                        "auth_method": "github_app_installation_token",
                        "read_only_permissions": self.read_only_scopes,
                    },
                )

            gh = self._build_pat_client(credentials)
            user = gh.get_user()
            return ConnectorTestResult(
                success=True,
                message="GitHub PAT connection successful (legacy — prefer GitHub App)",
                account_id=user.login,
                details={"login": user.login, "auth_method": "personal_access_token"},
            )
        except ConnectorFetchError as exc:
            return ConnectorTestResult(
                success=False,
                message=exc.error.message,
                permission_hint=exc.error.permission_hint,
            )
        except GithubException as exc:
            msg = exc.data.get("message", str(exc)) if exc.data else str(exc)
            return ConnectorTestResult(
                success=False,
                message=msg,
                permission_hint=suggest_permission_hint(ProviderType.GITHUB, msg),
            )

    def fetch_evidence(self, job_type: str, auth: ConnectorAuthContext) -> list[RawFetchResult]:
        session: GitHubAuthSession = auth.client
        now = datetime.utcnow()
        repos = gh_evidence.list_installation_repositories(session)

        steps = JOB_FETCHERS.get(job_type, FULL_SYNC_STEPS)
        records: list[RawFetchResult] = []
        for step in steps:
            records.extend(
                gh_evidence._safe_fetch(step, lambda s=step: self._run_step(s, session, repos, now))
            )
        return records

    def normalize_basic_metadata(self, record: RawFetchResult, job_type: str) -> dict:
        metadata = super().normalize_basic_metadata(record, job_type)
        metadata["collection_scope"] = "read_only"
        metadata["auth_method"] = "github_app_installation_token"
        return metadata

    def handle_errors(self, error: Exception) -> ConnectorError | Exception:
        if isinstance(error, ConnectorFetchError):
            return error.error
        if isinstance(error, GithubException):
            msg = error.data.get("message", str(error)) if error.data else str(error)
            return ConnectorError(
                code=str(error.status),
                message=msg,
                permission_hint=(
                    f"{suggest_permission_hint(ProviderType.GITHUB, msg)} {FORBIDDEN_PERMISSION_HINT}"
                ),
            )
        return super().handle_errors(error)

    def _run_step(
        self,
        step: str,
        session: GitHubAuthSession,
        repos: list,
        now: datetime,
    ) -> list[RawFetchResult]:
        if step == "organization_mfa":
            return gh_evidence.fetch_organization_mfa(session, now)
        if step == "admin_users":
            return gh_evidence.fetch_admin_users(session, now)
        if step == "teams":
            return gh_evidence.fetch_teams_and_members(session, now)
        if step == "repositories":
            return gh_evidence.fetch_repository_metadata(repos, now)
        if step == "branch_protection":
            return gh_evidence.fetch_branch_protection(session, repos, now)
        if step == "secret_scanning":
            return gh_evidence.fetch_secret_scanning(session, repos, now)
        if step == "dependabot":
            return gh_evidence.fetch_dependabot_alerts(session, repos, now)
        if step == "code_scanning":
            return gh_evidence.fetch_code_scanning(session, repos, now)
        return []

    def _is_github_app(self, credentials: dict) -> bool:
        return bool(
            credentials.get("app_id")
            and credentials.get("private_key")
            and credentials.get("installation_id") is not None
        )

    def _legacy_pat_session(self, credentials: dict, config: dict) -> GitHubAuthSession:
        gh = self._build_pat_client(credentials)
        user = gh.get_user()
        return GitHubAuthSession(
            github=gh,
            token=credentials.get("token", ""),
            installation_id=0,
            app_id="",
            config=config,
            account_login=user.login,
            account_type=user.type,
            organization=config.get("organization"),
        )

    def _build_pat_client(self, credentials: dict) -> Github:
        return Github(auth=Auth.Token(credentials["token"]))
