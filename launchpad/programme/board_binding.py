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
from pathlib import Path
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


def persist_board_binding(governance_path: Path, binding: BoardBinding) -> bool:
    """Write project_board.number/url into governance-<org>.yaml in place.

    Governance files are hand-authored and comment-heavy (stack_profiles
    guidance, "Day 1/Day N" notes) — a yaml.safe_load/dump round-trip would
    silently strip all of that. Patch only the number/url lines inside the
    existing project_board: block via regex instead, leaving everything else
    byte-for-byte untouched. Returns False (no-op) if project_board: isn't a
    block in the file, e.g. malformed or not yet present.
    """
    if binding.number is None or not binding.url:
        return False

    text = governance_path.read_text(encoding="utf-8")
    block_re = re.compile(r"^project_board:\n((?:[ \t]+\S.*\n|[ \t]*\n)*)", re.MULTILINE)
    match = block_re.search(text)
    if not match:
        return False

    block = match.group(1)
    indent_match = re.search(r"^([ \t]+)\S", block, re.MULTILINE)
    indent = indent_match.group(1) if indent_match else "  "

    def _set_key(block: str, key: str, value: str) -> str:
        key_re = re.compile(rf"^{indent}{key}:.*$", re.MULTILINE)
        line = f"{indent}{key}: {value}"
        if key_re.search(block):
            return key_re.sub(line, block, count=1)
        return block.rstrip("\n") + "\n" + line + "\n"

    new_block = _set_key(block, "number", str(binding.number))
    new_block = _set_key(new_block, "url", binding.url)
    if new_block == block:
        return False

    new_text = text[: match.start(1)] + new_block + text[match.end(1) :]
    governance_path.write_text(new_text, encoding="utf-8")
    return True
