"""add-repo — declare a new app repo in governance + service-catalog config.

Config-only: writes YAML (repos: in governance, services: in service-catalog),
makes no forge API calls. Run `launchpad init-client --repo <name> --apply`
afterward to actually create it on the forge.

Edits are surgical text insertions into the existing `repos:`/`services:`
block rather than a full YAML round-trip, so existing comments and
formatting elsewhere in the file are preserved.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, TextIO

from launchpad.onboarding.interview import _ask
from launchpad.schema import SchemaError
from launchpad.schema.catalog import load_catalog
from launchpad.schema.governance import load_governance
from launchpad.ui import print_next_box

_VALID_VISIBILITY = {"private", "public", "internal"}


def _find_config(config_dir: Path, pattern: str) -> Path | None:
    matches = list(config_dir.glob(pattern))
    return matches[0] if matches else None


def _insert_into_block(text: str, block_key: str, entry_lines: list[str]) -> str:
    """Append entry_lines at the end of a top-level `block_key:` mapping,
    leaving the rest of the file untouched.

    Boundary detection: the block ends at the next line that starts at
    column 0 with a non-blank, non-whitespace character (the next top-level
    key). A stray top-level comment between sections would be treated the
    same way — acceptable here since none of the kit's real templates have one.
    """
    lines = text.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if line.rstrip("\n") == f"{block_key}:":
            start = i
            break
    if start is None:
        raise SchemaError(f"could not find top-level '{block_key}:' block to edit")

    end = len(lines)
    for i in range(start + 1, len(lines)):
        stripped = lines[i].rstrip("\n")
        if stripped and not stripped[0].isspace():
            end = i
            break

    insert_at = end
    while insert_at > start + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1

    separator = ["\n"] if insert_at > start + 1 else []
    new_lines = (
        lines[:insert_at] + separator + [f"{l}\n" for l in entry_lines] + lines[insert_at:]
    )
    return "".join(new_lines)


def run_add_repo(
    name: str,
    *,
    stack: str = "",
    teams: list[str] | None = None,
    visibility: str = "",
    description: str = "",
    config_dir: Path | None = None,
    input_fn: Callable[[str], str] | None = None,
    out: TextIO = sys.stdout,
) -> int:
    if config_dir is None:
        raise RuntimeError(
            "config_dir not resolved — pass --client <id> or run launchpad onboard interview"
        )
    cdir = config_dir

    gov_path = _find_config(cdir, "governance-*.yaml")
    cat_path = _find_config(cdir, "service-catalog-*.yaml")
    if gov_path is None:
        print("ERROR: governance-<org>.yaml not found", file=sys.stderr)
        return 1
    if cat_path is None:
        print("ERROR: service-catalog-<org>.yaml not found", file=sys.stderr)
        return 1

    try:
        gov = load_governance(gov_path)
        load_catalog(cat_path)  # validate it's loadable before we touch it
    except SchemaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    name = name.strip()
    if not name:
        print("ERROR: repo name is required", file=sys.stderr)
        return 1
    if name in gov.repos:
        print(f"ERROR: repo '{name}' already declared in {gov_path.name}", file=sys.stderr)
        return 1

    known_stacks = sorted(gov.stack_profiles)
    if not known_stacks:
        print("ERROR: no stack_profiles declared in governance yaml — add one first", file=sys.stderr)
        return 1
    if not stack:
        out.write(f"  Known stacks: {', '.join(known_stacks)}\n")
        stack = _ask("Stack", known_stacks[0], input_fn=input_fn, out=out)
    if stack not in gov.stack_profiles:
        print(f"ERROR: stack '{stack}' not in stack_profiles: {known_stacks}", file=sys.stderr)
        return 1

    known_teams = gov.team_names
    if not known_teams:
        print("ERROR: no teams declared in governance yaml — add one first", file=sys.stderr)
        return 1
    if not teams:
        out.write(f"  Known teams: {', '.join(known_teams)}\n")
        raw_teams = _ask("Teams (comma-separated)", known_teams[0], input_fn=input_fn, out=out)
        teams = [t.strip() for t in raw_teams.split(",") if t.strip()]
    unknown = [t for t in teams if t not in known_teams]
    if unknown:
        print(f"ERROR: unknown teams {unknown} — declared teams: {known_teams}", file=sys.stderr)
        return 1

    visibility = visibility or "private"
    if visibility not in _VALID_VISIBILITY:
        print(f"ERROR: visibility '{visibility}' must be one of {sorted(_VALID_VISIBILITY)}", file=sys.stderr)
        return 1

    if not description:
        description = _ask("Description", name, required=False, input_fn=input_fn, out=out)
    description = description or name

    teams_yaml = "[" + ", ".join(teams) + "]"

    gov_entry = [
        f"  {name}:",
        f"    stack: {stack}",
        f"    teams: {teams_yaml}",
        f"    visibility: {visibility}",
        f"    description: {description}",
    ]
    gov_path.write_text(
        _insert_into_block(gov_path.read_text(encoding="utf-8"), "repos", gov_entry),
        encoding="utf-8",
    )

    cat_entry = [
        f"  {name}:",
        f"    stack: {stack}",
        f"    description: {description}",
        "    status: planned",
        f"    teams: {teams_yaml}",
    ]
    cat_path.write_text(
        _insert_into_block(cat_path.read_text(encoding="utf-8"), "services", cat_entry),
        encoding="utf-8",
    )

    out.write(f"\n  ✔  added '{name}'  →  {gov_path.name}, {cat_path.name}  (status: planned)\n")
    print_next_box([f"launchpad init-client --repo {name} --apply"])
    return 0
