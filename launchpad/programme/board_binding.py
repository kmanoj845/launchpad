"""Resolve programme engineering board binding from governance config.

GitHub uses org-level Projects v2, addressed by an integer "number".
GitLab uses group-level issue boards, addressed by an opaque board id — there
is no "number" concept, so the GitLab branches below key off the board id
instead and build "-/boards/<id>" URLs rather than "/projects/<number>".
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

from launchpad.github_client import GitHubClient, GitHubError
from launchpad.github_ops import _project_meta, _project_number_by_title
from launchpad.gitlab_client import GitLabClient
from launchpad.gitlab_ops import find_group_board


@dataclass(frozen=True)
class BoardBinding:
    org: str
    enabled: bool
    name: str
    number: int | None
    url: str

    @property
    def configured(self) -> bool:
        return self.enabled and bool(self.name.strip())


def project_board_url(org: str, number: int, *, provider: str = "github") -> str:
    if provider == "gitlab":
        host = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com").rstrip("/")
        return f"{host}/groups/{org}/-/boards/{number}"
    return f"https://github.com/orgs/{org}/projects/{number}"


def _number_from_url(url: str, *, provider: str = "github") -> int | None:
    pattern = r"/-/boards/(\d+)(?:[/?#]|$)" if provider == "gitlab" else r"/projects/(\d+)(?:[/?#]|$)"
    match = re.search(pattern, url.strip())
    if not match:
        return None
    return int(match.group(1))


def resolve_board_binding(
    org: str,
    project_board: dict[str, Any] | None,
    *,
    provider: str = "github",
) -> BoardBinding:
    """Read board binding from governance YAML (no forge API call)."""
    pb = dict(project_board or {})
    enabled = bool(pb.get("enabled"))
    name = str(pb.get("name") or "").strip()
    number_raw = pb.get("number")
    number: int | None = None
    if number_raw is not None and str(number_raw).strip() != "":
        number = int(number_raw)
    url = str(pb.get("url") or "").strip()
    if not url and number is not None:
        url = project_board_url(org, number, provider=provider)
    elif url and number is None:
        number = _number_from_url(url, provider=provider)
    return BoardBinding(
        org=org,
        enabled=enabled,
        name=name,
        number=number,
        url=url,
    )


def enrich_board_binding(
    binding: BoardBinding,
    client: GitHubClient | GitLabClient,
) -> BoardBinding:
    """Resolve project/board number and url when only the name is configured."""
    if not binding.configured:
        return binding
    if binding.number is not None and binding.url:
        return binding

    if isinstance(client, GitLabClient):
        board = find_group_board(client, binding.org, binding.name)
        if board is None:
            return binding
        board_id = int(board["id"])
        return BoardBinding(
            org=binding.org,
            enabled=binding.enabled,
            name=str(board["name"]),
            number=board_id,
            url=project_board_url(binding.org, board_id, provider="gitlab"),
        )

    number = binding.number
    if number is None:
        number = _project_number_by_title(client, binding.org, binding.name)
    if number is None:
        return binding
    try:
        meta = _project_meta(client, binding.org, number)
    except GitHubError:
        return BoardBinding(
            org=binding.org,
            enabled=binding.enabled,
            name=binding.name,
            number=number,
            url=project_board_url(binding.org, number),
        )
    return BoardBinding(
        org=binding.org,
        enabled=binding.enabled,
        name=str(meta.get("title") or binding.name),
        number=number,
        url=str(meta.get("url") or project_board_url(binding.org, number)),
    )
