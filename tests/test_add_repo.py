"""Tests for the add-repo command (config-only, no forge calls)."""

from __future__ import annotations

from pathlib import Path

import pytest

from launchpad.commands.add_repo import run_add_repo
from launchpad.schema.catalog import load_catalog
from launchpad.schema.governance import load_governance

_GOVERNANCE = """\
apiVersion: launchpad/v1
kind: GovernanceConfig

org: acme

stack_profiles:
  meta-pm: Programme management
  python-backend: Python / FastAPI microservice

teams:
  - name: acme-devs
    description: Developers
    privacy: closed

repos:
  acme-meta:
    stack: meta-pm
    teams: [acme-devs]
    visibility: private
    description: Meta repo

policy:
  default_branch: develop
  integration_branch: develop
  require_pr_reviews: 1
  dismiss_stale_reviews: true

project_board:
  enabled: true
  name: Acme Engineering
"""

_CATALOG = """\
apiVersion: launchpad/v1
kind: ServiceCatalog

org: acme

services:
  acme-meta:
    stack: meta-pm
    description: Meta repo
    status: live
    teams: [acme-devs]
"""


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    cdir = tmp_path / "config"
    cdir.mkdir()
    (cdir / "governance-acme.yaml").write_text(_GOVERNANCE, encoding="utf-8")
    (cdir / "service-catalog-acme.yaml").write_text(_CATALOG, encoding="utf-8")
    return cdir


def test_add_repo_writes_both_files(config_dir: Path) -> None:
    rc = run_add_repo(
        "acme-api",
        stack="python-backend",
        teams=["acme-devs"],
        description="API service",
        config_dir=config_dir,
    )
    assert rc == 0

    gov = load_governance(config_dir / "governance-acme.yaml")
    assert "acme-api" in gov.repos
    assert gov.repos["acme-api"].stack == "python-backend"
    assert gov.repos["acme-api"].teams == ["acme-devs"]
    assert gov.repos["acme-api"].visibility == "private"

    cat = load_catalog(config_dir / "service-catalog-acme.yaml")
    assert "acme-api" in cat.services
    assert cat.services["acme-api"].status == "planned"


def test_add_repo_preserves_existing_entries(config_dir: Path) -> None:
    run_add_repo("acme-api", stack="python-backend", teams=["acme-devs"], description="API", config_dir=config_dir)
    gov = load_governance(config_dir / "governance-acme.yaml")
    assert "acme-meta" in gov.repos
    assert gov.repos["acme-meta"].description == "Meta repo"
    # untouched sections still parse
    assert gov.policy["default_branch"] == "develop"
    assert gov.project_board["name"] == "Acme Engineering"


def test_add_repo_duplicate_rejected(config_dir: Path) -> None:
    run_add_repo("acme-api", stack="python-backend", teams=["acme-devs"], description="API", config_dir=config_dir)
    rc = run_add_repo("acme-api", stack="python-backend", teams=["acme-devs"], description="API", config_dir=config_dir)
    assert rc == 1


def test_add_repo_unknown_stack_rejected(config_dir: Path) -> None:
    rc = run_add_repo("acme-api", stack="nextjs-frontend", teams=["acme-devs"], config_dir=config_dir)
    assert rc == 1
    gov = load_governance(config_dir / "governance-acme.yaml")
    assert "acme-api" not in gov.repos


def test_add_repo_unknown_team_rejected(config_dir: Path) -> None:
    rc = run_add_repo("acme-api", stack="python-backend", teams=["ghost-team"], config_dir=config_dir)
    assert rc == 1
    gov = load_governance(config_dir / "governance-acme.yaml")
    assert "acme-api" not in gov.repos


def test_add_repo_second_entry_keeps_first_intact(config_dir: Path) -> None:
    run_add_repo("acme-api", stack="python-backend", teams=["acme-devs"], description="API", config_dir=config_dir)
    rc = run_add_repo("acme-portal", stack="python-backend", teams=["acme-devs"], description="Portal", config_dir=config_dir)
    assert rc == 0
    gov = load_governance(config_dir / "governance-acme.yaml")
    assert set(gov.repos) == {"acme-meta", "acme-api", "acme-portal"}


def test_add_repo_prompts_for_missing_stack_and_teams(config_dir: Path) -> None:
    answers = iter(["python-backend", "acme-devs", "prompted description"])
    rc = run_add_repo(
        "acme-cli",
        config_dir=config_dir,
        input_fn=lambda _prompt: next(answers),
    )
    assert rc == 0
    gov = load_governance(config_dir / "governance-acme.yaml")
    assert gov.repos["acme-cli"].stack == "python-backend"
    assert gov.repos["acme-cli"].description == "prompted description"
