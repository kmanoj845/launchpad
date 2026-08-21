"""GitLab implementation of ForgeProvider.

Delegates to gitlab_ops for idempotent REST operations.  See docs/multi-forge.md
for the GitHub <-> GitLab concept mapping (team -> subgroup, project board ->
group-level issue board, etc).
"""

from __future__ import annotations

from launchpad import gitlab_ops as gl
from launchpad.gitlab_client import GitLabClient


class GitLabForgeProvider:
    """GitLab ForgeProvider backed by GitLabClient."""

    def __init__(self, *, dry_run: bool = True) -> None:
        self._dry_run = dry_run
        self._client: GitLabClient | None = None

    def __enter__(self) -> "GitLabForgeProvider":
        self._client = GitLabClient(dry_run=self._dry_run).__enter__()
        return self

    def __exit__(self, *args: object) -> None:
        if self._client:
            self._client.__exit__(*args)
            self._client = None

    @property
    def client(self) -> GitLabClient:
        if self._client is None:
            raise RuntimeError("GitLabForgeProvider must be used as a context manager")
        return self._client

    def _effective_dry_run(self, dry_run: bool | None) -> bool:
        return self._dry_run if dry_run is None else dry_run

    # ── Teams (subgroups) ───────────────────────────────────────────────────

    def ensure_team(
        self,
        org: str,
        name: str,
        *,
        description: str = "",
        privacy: str = "closed",
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure team (subgroup): {org}/{name}")
            return
        gl.ensure_team(self.client, org, name, description=description, privacy=privacy)

    # ── Repos (projects) ─────────────────────────────────────────────────────

    def ensure_repo(
        self,
        org: str,
        name: str,
        *,
        description: str = "",
        visibility: str = "private",
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure repo (project): {org}/{name} ({visibility})")
            return
        gl.ensure_repo(
            self.client,
            org,
            name,
            description=description,
            private=(visibility == "private"),
        )

    def add_team_to_repo(
        self,
        org: str,
        repo: str,
        team: str,
        *,
        permission: str = "push",
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] share project {org}/{repo} with group {team} ({permission})")
            return
        gl.add_team_to_repo(self.client, org, repo, team, permission=permission)

    def team_repo_permission(
        self,
        org: str,
        repo: str,
        team: str,
        *,
        dry_run: bool | None = None,
    ) -> str | None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] verify group access: {team} -> {org}/{repo}")
            return "dry-run"
        return gl.team_repo_permission(self.client, org, repo, team)

    def ensure_label(
        self,
        org: str,
        repo: str,
        name: str,
        *,
        color: str,
        description: str = "",
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure label: {org}/{repo}#{name} ({color})")
            return
        gl.ensure_label(
            self.client,
            org,
            repo,
            name,
            color=color,
            description=description,
        )

    # ── Branch protection / gitflow ───────────────────────────────────────────

    def ensure_default_branch(
        self, org: str, repo: str, branch: str, *, dry_run: bool | None = None
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure default branch: {org}/{repo}@{branch}")
            return
        gl.set_default_branch(self.client, org, repo, branch)

    def ensure_branch(
        self,
        org: str,
        repo: str,
        branch: str,
        *,
        from_branch: str,
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure branch: {org}/{repo}@{branch} from {from_branch}")
            return
        gl.ensure_branch(self.client, org, repo, branch, from_branch=from_branch)

    def ensure_branch_protection(
        self,
        org: str,
        repo: str,
        branch: str,
        *,
        required_approvals: int = 1,
        dismiss_stale: bool = True,
        dry_run: bool | None = None,
    ) -> None:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure branch protection: {org}/{repo}@{branch}")
            return
        gl.update_branch_protection(
            self.client,
            org,
            repo,
            branch,
            required_approvals=required_approvals,
            dismiss_stale=dismiss_stale,
        )

    # ── Project board (group-level issue board) ──────────────────────────────

    def ensure_project_board(
        self,
        org: str,
        name: str,
        *,
        dry_run: bool | None = None,
    ) -> str:
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] ensure group board: {org} / {name!r}")
            return "dry-run-board-id"
        return gl.ensure_group_board(self.client, org, name)

    def link_repo_to_project(
        self,
        org: str,
        repo: str,
        project_id: str,
        *,
        dry_run: bool | None = None,
    ) -> None:
        # No-op: a GitLab group-level issue board already covers every project
        # in the group automatically. Kept for ForgeProvider interface parity.
        dr = self._effective_dry_run(dry_run)
        if dr:
            print(f"  [dry-run] link {org}/{repo} -> board {project_id} (no-op on GitLab)")
            return
        print(f"  [noop] {org}/{repo} already visible on group board (GitLab group boards span all projects)")
