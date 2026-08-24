"""Tests for programme board binding resolution."""

from __future__ import annotations

from pathlib import Path

from launchpad.harness.skills_resolve import _profile_matches
from launchpad.programme.board_binding import BoardBinding, persist_board_binding, resolve_board_binding


def test_resolve_board_binding_from_number() -> None:
    binding = resolve_board_binding(
        "autrio10x",
        {"enabled": True, "name": "MOBBOT Engineering", "number": 3},
    )
    assert binding.name == "MOBBOT Engineering"
    assert binding.number == 3
    assert binding.url == "https://github.com/orgs/autrio10x/projects/3"


def test_resolve_board_binding_from_url() -> None:
    binding = resolve_board_binding(
        "autrio10x",
        {
            "enabled": True,
            "name": "MOBBOT Engineering",
            "url": "https://github.com/orgs/autrio10x/projects/5",
        },
    )
    assert binding.number == 5


_GOVERNANCE_YAML = """\
apiVersion: launchpad/v1
kind: GovernanceConfig

# Day 1: meta repo only.
org: mbl/cai/sangam

project_board:
  enabled: true
  name: "mbl/cai/sangam Board"
"""


def test_persist_board_binding_inserts_number_and_url(tmp_path: Path) -> None:
    path = tmp_path / "governance-mbl-cai-sangam.yaml"
    path.write_text(_GOVERNANCE_YAML, encoding="utf-8")
    binding = BoardBinding(
        org="mbl/cai/sangam",
        enabled=True,
        name="Development",
        number=348,
        url="https://git.idc.tarento.com/groups/mbl/cai/sangam/-/boards/348",
    )

    assert persist_board_binding(path, binding) is True

    text = path.read_text(encoding="utf-8")
    assert "  number: 348" in text
    assert "  url: https://git.idc.tarento.com/groups/mbl/cai/sangam/-/boards/348" in text
    # comments and unrelated content preserved verbatim
    assert "# Day 1: meta repo only." in text
    assert 'name: "mbl/cai/sangam Board"' in text


def test_persist_board_binding_updates_existing_number(tmp_path: Path) -> None:
    path = tmp_path / "governance-acme.yaml"
    path.write_text(
        _GOVERNANCE_YAML.replace(
            'name: "mbl/cai/sangam Board"',
            'name: "mbl/cai/sangam Board"\n  number: 1\n  url: https://stale.example/1',
        ),
        encoding="utf-8",
    )
    binding = BoardBinding(org="mbl/cai/sangam", enabled=True, name="Development", number=348, url="https://real/348")

    assert persist_board_binding(path, binding) is True

    text = path.read_text(encoding="utf-8")
    assert "  number: 348" in text
    assert "  url: https://real/348" in text
    assert "stale.example" not in text


def test_persist_board_binding_no_project_board_block_is_noop(tmp_path: Path) -> None:
    path = tmp_path / "governance-acme.yaml"
    path.write_text("org: acme\n", encoding="utf-8")
    binding = BoardBinding(org="acme", enabled=True, name="Board", number=1, url="https://x/1")

    assert persist_board_binding(path, binding) is False
    assert path.read_text(encoding="utf-8") == "org: acme\n"


def test_profile_matches_app_token() -> None:
    assert _profile_matches("python-backend", ["app"])
    assert _profile_matches("frontend", ["app"])
    assert _profile_matches("terraform-iac", ["app"])
    assert not _profile_matches("meta-pm", ["app"])
    assert _profile_matches("meta-pm", ["meta-pm"])
