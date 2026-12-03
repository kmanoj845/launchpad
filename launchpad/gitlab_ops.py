"""High-level GitLab REST helpers used by the GitLab ForgeProvider.

Mapping notes (see docs/multi-forge.md):
  - GitHub org        -> GitLab top-level group (org)
  - GitHub team       -> GitLab subgroup nested under org, members hold the role directly
  - GitHub repo       -> GitLab project, created under the org group
  - team -> repo grant -> "share project with group" (group_access on the subgroup)
  - project board     -> group-level issue board (works because all projects share one group)
"""

from __future__ import annotations

import os
import sys
from typing import Any

from launchpad.gitlab_client import GitLabClient, GitLabError, _enc

# GitLab access levels: https://docs.gitlab.com/ee/api/members.html#roles
_ACCESS_LEVELS = {
    "guest": 10,
    "reporter": 20,
    "pull": 20,
    "developer": 30,
    "push": 30,
    "maintainer": 40,
    "admin": 40,
    "owner": 50,
}


def _access_level(permission: str) -> int:
    level = _ACCESS_LEVELS.get(permission.lower())
    if level is None:
        raise ValueError(f"unknown GitLab permission: {permission!r}")
    return level


def _permission_name(access_level: int) -> str:
    for name, level in _ACCESS_LEVELS.items():
        if level == access_level and name in ("guest", "reporter", "developer", "maintainer", "owner"):
            return name
    return str(access_level)


def group_by_path(client: GitLabClient, path: str) -> dict[str, Any] | None:
    try:
        return client.rest("GET", f"/groups/{_enc(path)}")
    except GitLabError as exc:
        if exc.status == 404:
            return None
        raise


def project_by_path(client: GitLabClient, path: str) -> dict[str, Any] | None:
    try:
        return client.rest("GET", f"/projects/{_enc(path)}")
    except GitLabError as exc:
        if exc.status == 404:
            return None
        raise


def ensure_team(
    client: GitLabClient,
    org: str,
    name: str,
    *,
    description: str = "",
    privacy: str = "closed",
) -> None:
    """Create a subgroup org/name if absent.  Idempotent."""
    path = f"{org}/{name}"
    if group_by_path(client, path):
        print(f"Subgroup exists: {path}")
        return
    parent = group_by_path(client, org)
    if not parent:
        raise GitLabError(f"parent group not found: {org}")
    print(f"[run] create subgroup: {path}")
    client.rest(
        "POST",
        "/groups",
        json_body={
            "name": name,
            "path": name,
            "parent_id": parent["id"],
            "description": description,
            "visibility": "private" if privacy == "closed" else "public",
        },
    )


def ensure_repo(
    client: GitLabClient,
    org: str,
    name: str,
    *,
    description: str = "",
    private: bool = True,
) -> None:
    """Create project org/name if absent.  Idempotent."""
    path = f"{org}/{name}"
    if project_by_path(client, path):
        print(f"Project exists: {path}")
        return
    parent = group_by_path(client, org)
    if not parent:
        raise GitLabError(f"parent group not found: {org}")
    print(f"[run] create project: {path}")
    client.rest(
        "POST",
        "/projects",
        json_body={
            "name": name,
            "path": name,
            "namespace_id": parent["id"],
            "description": description,
            "visibility": "private" if private else "public",
            # GitHub's ensure_repo passes auto_init=True for the same reason:
            # a project with zero commits has no branches, so a later
            # set_default_branch/protect call has nothing to point at.
            "initialize_with_readme": True,
        },
    )


def add_team_to_repo(
    client: GitLabClient,
    org: str,
    repo: str,
    team_slug: str,
    permission: str = "push",
) -> None:
    """Share project org/repo with subgroup org/team_slug at the given access level."""
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        raise GitLabError(f"project not found: {org}/{repo}")
    team = group_by_path(client, f"{org}/{team_slug}")
    if not team:
        raise GitLabError(f"subgroup not found: {org}/{team_slug}")
    access_level = _access_level(permission)
    for shared in project.get("shared_with_groups") or []:
        if shared.get("group_id") == team["id"]:
            if shared.get("group_access_level") == access_level:
                print(f"Share exists: {org}/{repo} <- {team_slug} ({permission})")
                return
            break
    print(f"[run] share project {org}/{repo} with group {team_slug} ({permission})")
    client.rest(
        "POST",
        f"/projects/{project['id']}/share",
        json_body={"group_id": team["id"], "group_access": access_level},
    )


def team_repo_permission(
    client: GitLabClient,
    org: str,
    repo: str,
    team_slug: str,
) -> str | None:
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        return None
    team = group_by_path(client, f"{org}/{team_slug}")
    if not team:
        return None
    for shared in project.get("shared_with_groups") or []:
        if shared.get("group_id") == team["id"]:
            return _permission_name(shared.get("group_access_level", 0))
    return None


def get_label(
    client: GitLabClient,
    org: str,
    repo: str,
    name: str,
) -> dict[str, Any] | None:
    """Return one label or None when it does not exist.

    Normalises 'color' to the GitHub-style hex without a leading '#' so
    callers can compare across providers without branching.
    """
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        return None
    labels = client.rest("GET", f"/projects/{project['id']}/labels", params={"per_page": 100})
    if not isinstance(labels, list):
        return None
    for lb in labels:
        if lb.get("name") == name:
            lb = dict(lb)
            lb["color"] = str(lb.get("color") or "").lstrip("#")
            return lb
    return None


def ensure_label(
    client: GitLabClient,
    org: str,
    repo: str,
    name: str,
    *,
    color: str,
    description: str = "",
) -> None:
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        raise GitLabError(f"project not found: {org}/{repo}")
    pid = str(project["id"])
    labels = client.rest("GET", f"/projects/{pid}/labels", params={"per_page": 100})
    color_hex = color if color.startswith("#") else f"#{color}"
    if isinstance(labels, list) and any(lb.get("name") == name for lb in labels):
        print(f"Label exists: {org}/{repo}#{name}")
        return
    print(f"[run] create label: {org}/{repo}#{name} ({color_hex})")
    client.rest(
        "POST",
        f"/projects/{pid}/labels",
        json_body={"name": name, "color": color_hex, "description": description},
    )


def set_default_branch(client: GitLabClient, org: str, repo: str, branch: str) -> None:
    """Set default branch, creating it from the README tip when needed.

    ``initialize_with_readme: true`` starts the project on the instance default
    (usually ``main``). Programmes that set ``policy.default_branch: develop``
    then PUT that name and GitLab 400s because the branch does not exist yet.
    Seed the target from an existing tip first — same order as GitHub's
    ``set_default_branch`` (current, then main, then master).
    """
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        raise GitLabError(f"project not found: {org}/{repo}")
    current = str(project.get("default_branch") or "")
    if current == branch and branch_exists(client, org, repo, branch):
        print(f"  Default branch OK: {org}/{repo}@{branch}")
        return

    if not branch_exists(client, org, repo, branch):
        source = None
        for candidate in (current, "main", "master"):
            if candidate and candidate != branch and branch_exists(client, org, repo, candidate):
                source = candidate
                break
        if source is None:
            print(
                f"  ERROR: cannot set default branch {branch!r} on {org}/{repo} — "
                f"no seed branch (main/master/{current or '∅'}) exists yet",
                file=sys.stderr,
            )
            raise GitLabError(
                f"PUT /projects/{org}/{repo} aborted: branch {branch!r} missing "
                "and no initialize_with_readme tip to fork from",
                status=400,
            )
        ensure_branch(client, org, repo, branch, from_branch=source)

    if current == branch:
        print(f"  Default branch OK: {org}/{repo}@{branch}")
        return
    print(f"[run] default branch -> {branch}: {org}/{repo}")
    client.rest("PUT", f"/projects/{project['id']}", json_body={"default_branch": branch})


def branch_exists(client: GitLabClient, org: str, repo: str, branch: str) -> bool:
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        return False
    try:
        client.rest(
            "GET",
            f"/projects/{project['id']}/repository/branches/{_enc(branch)}",
        )
        return True
    except GitLabError:
        return False


def ensure_branch(
    client: GitLabClient,
    org: str,
    repo: str,
    branch: str,
    *,
    from_branch: str,
) -> None:
    if branch_exists(client, org, repo, branch):
        print(f"Branch exists: {org}/{repo}@{branch}")
        return
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        raise GitLabError(f"project not found: {org}/{repo}")
    print(f"[run] create branch {branch} from {from_branch} on {org}/{repo}")
    client.rest(
        "POST",
        f"/projects/{project['id']}/repository/branches",
        json_body={"branch": branch, "ref": from_branch},
    )


def update_branch_protection(
    client: GitLabClient,
    org: str,
    repo: str,
    branch: str,
    *,
    required_approvals: int = 1,
    dismiss_stale: bool = True,
) -> None:
    project = project_by_path(client, f"{org}/{repo}")
    if not project:
        raise GitLabError(f"project not found: {org}/{repo}")
    pid = str(project["id"])
    print(f"[run] branch protection: {org}/{repo}@{branch} (approvals={required_approvals})")
    try:
        client.rest("DELETE", f"/projects/{pid}/protected_branches/{_enc(branch)}")
    except GitLabError:
        pass
    # Parity with GitHub's update_branch_protection: no team/role-scoped
    # push or merge restriction (GitHub sets restrictions=None) — the only
    # real gate is the approval count below. Developer is GitLab's least
    # restrictive non-public level, so this stays a same-permission MR flow.
    client.rest(
        "POST",
        f"/projects/{pid}/protected_branches",
        json_body={
            "name": branch,
            "push_access_level": 30,  # Developer
            "merge_access_level": 30,  # Developer
        },
    )
    try:
        client.rest(
            "POST",
            f"/projects/{pid}/approval_rules",
            json_body={
                "name": "launchpad-required-approvals",
                "approvals_required": required_approvals,
                "reset_approvals_on_push": dismiss_stale,
            },
        )
    except GitLabError as exc:
        if exc.status == 404:
            print(
                f"  WARN: merge request approval rules aren't available on this GitLab "
                f"tier (Premium/Ultimate only) — required_approvals={required_approvals} "
                f"was NOT enforced for {org}/{repo}@{branch}"
            )
        else:
            raise
    # Free-tier stand-in for GitHub required status checks: a failed
    # policy-branch-name / policy-merge-source / ci job then blocks merge.
    try:
        client.rest(
            "PUT",
            f"/projects/{pid}",
            json_body={
                "only_allow_merge_if_pipeline_succeeds": True,
                "allow_merge_on_skipped_pipeline": False,
            },
        )
        print(f"  ✔  merge requires a succeeding pipeline: {org}/{repo}")
    except GitLabError as exc:
        print(
            f"  WARN: could not require succeeding pipelines for {org}/{repo} "
            f"({exc.status}): {exc}"
        )


def instance_tier(client: GitLabClient) -> str:
    """Return "free", "premium_or_higher", or "unknown" for this GitLab instance.

    ``GET /metadata`` is unauthenticated-safe and exposes ``enterprise`` —
    whether any paid license is active. It can't distinguish Premium from
    Ultimate, but that's enough to tell a real Free-tier gate (multiple
    group boards, MR approval rules) apart from a misconfigured instance.
    """
    try:
        meta = client.rest("GET", "/metadata")
    except GitLabError:
        return "unknown"
    if not isinstance(meta, dict) or "enterprise" not in meta:
        return "unknown"
    return "premium_or_higher" if meta.get("enterprise") else "free"


def find_group_board(client: GitLabClient, org: str, name: str) -> dict[str, Any] | None:
    """Return {id, name} for the named group board, or the group's sole
    default board when GitLab hasn't been asked to create one by that name.
    Read-only — never creates a board.
    """
    group = group_by_path(client, org)
    if not group:
        return None
    boards = client.rest("GET", f"/groups/{group['id']}/boards")
    if not isinstance(boards, list) or not boards:
        return None
    for board in boards:
        if board.get("name") == name:
            return {"id": board["id"], "name": board["name"]}
    return {"id": boards[0]["id"], "name": boards[0].get("name", name)}


def group_boards_page_url(org: str) -> str:
    """Browser URL that lazily provisions the group's default issue board."""
    host = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com").rstrip("/")
    return f"{host}/groups/{org}/-/boards"


def ensure_group_board(client: GitLabClient, org: str, name: str) -> str:
    """Get-or-create a group-level issue board; return its id, or "" when
    none exists and one can't be created via the API.

    All projects in the group appear on an existing board automatically —
    no per-repo link needed. GitLab Free/Core supports one group board
    (docs.gitlab.com/user/project/issue_board — *additional* boards need
    Premium+), but POST /groups/:id/boards 404s unconditionally on Free/Core
    — confirmed by direct testing (fresh subgroup, with and without a
    project inside, polled 30s: never appears via the API). The default
    board *does* eventually show up once someone opens the group's Issue
    Boards page in a browser — GitLab appears to lazily provision it on
    that page load, no explicit "Create new board" click required (its
    name comes back as GitLab's own default, "Development", not whatever
    name we asked to create). ``instance_tier`` distinguishes this
    confirmed Free-tier gate from an unexplained failure on a paid
    instance so the warning below doesn't have to hedge on that part.
    """
    group = group_by_path(client, org)
    if not group:
        raise GitLabError(f"group not found: {org}")
    gid = group["id"]
    boards = client.rest("GET", f"/groups/{gid}/boards")
    if isinstance(boards, list):
        for board in boards:
            if board.get("name") == name:
                return str(board["id"])
        if boards:
            return str(boards[0]["id"])
    try:
        print(f"[run] create group board: {org} / {name!r}")
        board = client.rest("POST", f"/groups/{gid}/boards", json_body={"name": name})
        return str(board["id"])
    except GitLabError as exc:
        if exc.status == 404:
            tier = instance_tier(client)
            boards_url = group_boards_page_url(org)
            follow = (
                f"Open {boards_url} once in a browser so GitLab creates its default "
                "board (no 'Create new board' click). Then run: "
                "launchpad board-bind --meta --apply"
            )
            if tier == "free":
                reason = (
                    "confirmed Free/Core tier — this API endpoint can't create the "
                    f"group's board. {follow}"
                )
            elif tier == "premium_or_higher":
                reason = (
                    "this instance reports a paid license, so this 404 is NOT the "
                    "usual Free-tier gate — likely a permissions or instance-config "
                    f"issue worth investigating separately. {follow}"
                )
            else:
                reason = (
                    "could not determine this instance's license tier. "
                    f"{follow}"
                )
            print(
                f"  WARN: no group board on {org} and this API endpoint can't create "
                f"one (404) — {reason}"
            )
            return ""
        raise
