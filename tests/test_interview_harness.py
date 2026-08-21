"""Tests for onboard interview day-1 YAML defaults and skills ref latest."""

from __future__ import annotations

from io import StringIO
from unittest.mock import MagicMock

import httpx
import pytest
import yaml

from launchpad.harness.skills_ref import SkillsRefResolveError, resolve_skills_ref
from launchpad.onboarding.interview import (
    _render_catalog,
    _render_governance,
    _render_harness,
    run_interview,
)


def test_render_governance_uses_operator_team_slugs() -> None:
    text = _render_governance(
        "acme",
        "acme-meta",
        pm_team="product-owners",
        pe_team="platform-eng",
    )
    raw = yaml.safe_load(text)
    names = {t["name"] for t in raw["teams"]}
    assert names == {"product-owners", "platform-eng"}
    assert raw["repos"]["acme-meta"]["teams"] == ["product-owners", "platform-eng"]
    assert "platform-core" not in text


def test_render_harness_meta_prd_ready() -> None:
    text = _render_harness("acme", pe_team="platform-eng")
    raw = yaml.safe_load(text)
    assert raw["delivery_contract"] == "sdd-delivery/v2"
    assert raw["delivery_roles"]["engineering-gate"] == "platform-eng"
    meta = raw["profiles"]["meta-pm"]
    assert meta["skills"][0]["repo"] == "prayog-skills"
    assert meta["skills"][0]["ref"] == "latest"
    assert meta["community_skills"][0]["skill"] == "prd"
    assert "python-agent-skills" not in text
    assert list(raw["profiles"]) == ["meta-pm"]


def test_render_catalog_teams() -> None:
    text = _render_catalog(
        "acme", "acme-meta", pm_team="product-owners", pe_team="platform-eng"
    )
    raw = yaml.safe_load(text)
    assert raw["services"]["acme-meta"]["teams"] == ["product-owners", "platform-eng"]


def _patch_registry(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "launchpad.onboarding.interview.CLIENTS_FILE",
        tmp_path / "clients.yaml",
    )
    monkeypatch.setattr(
        "launchpad.onboarding.interview.CONFIG_DIR",
        tmp_path,
    )
    monkeypatch.setattr(
        "launchpad.onboarding.interview.ENV_D_DIR",
        tmp_path / "env.d",
    )


def test_run_interview_writes_parameterized_yaml(tmp_path, monkeypatch) -> None:
    answers = iter(
        [
            "Demo",  # programme
            "demo",  # slug
            "github",  # forge provider
            "demo-org",  # org
            str(tmp_path / "ws"),  # workspace
            "product-owners",  # pm
            "platform-eng",  # pe
        ]
    )
    out = StringIO()

    def fake_input(prompt: str) -> str:
        return next(answers)

    _patch_registry(monkeypatch, tmp_path)

    run_interview(input_fn=fake_input, out=out)

    harness = yaml.safe_load(
        (tmp_path / "ws" / "demo-meta" / "config" / "harness-demo-org.yaml").read_text()
    )
    gov = yaml.safe_load(
        (tmp_path / "ws" / "demo-meta" / "config" / "governance-demo-org.yaml").read_text()
    )
    assert harness["delivery_roles"]["engineering-gate"] == "platform-eng"
    assert harness["profiles"]["meta-pm"]["skills"][0]["ref"] == "latest"
    assert {t["name"] for t in gov["teams"]} == {"product-owners", "platform-eng"}

    prog = yaml.safe_load(
        (tmp_path / "ws" / "demo-meta" / "config" / "programme.yaml").read_text()
    )
    assert prog["forge"]["provider"] == "github"
    env_text = (tmp_path / "env.d" / "demo.env").read_text()
    assert "GITHUB_TOKEN=github_pat_REPLACE_ME" in env_text


def test_run_interview_gitlab_provider(tmp_path, monkeypatch) -> None:
    answers = iter(
        [
            "Demo",  # programme
            "demo",  # slug
            "gitlab",  # forge provider
            "mbl/cai/demo",  # gitlab group (nested, contains '/')
            "https://git.example.com",  # self-hosted base url
            str(tmp_path / "ws"),  # workspace
            "product-owners",  # pm
            "platform-eng",  # pe
        ]
    )
    out = StringIO()

    def fake_input(prompt: str) -> str:
        return next(answers)

    _patch_registry(monkeypatch, tmp_path)

    run_interview(input_fn=fake_input, out=out)

    config_dir = tmp_path / "ws" / "demo-meta" / "config"
    # org contains '/' — filenames must be sanitized, not literally 'governance-mbl/cai/demo.yaml'
    assert (config_dir / "governance-mbl-cai-demo.yaml").is_file()
    assert not (config_dir / "mbl").exists()

    prog = yaml.safe_load((config_dir / "programme.yaml").read_text())
    assert prog["forge"]["provider"] == "gitlab"
    assert prog["org"] == "mbl/cai/demo"

    catalog = yaml.safe_load((config_dir / "service-catalog-mbl-cai-demo.yaml").read_text())
    repo_link = catalog["services"]["demo-meta"]["links"]["repo"]
    assert repo_link == "https://git.example.com/mbl/cai/demo/demo-meta"

    clients = yaml.safe_load((tmp_path / "clients.yaml").read_text())
    assert clients["clients"][0]["forge"] == "gitlab"

    env_text = (tmp_path / "env.d" / "demo.env").read_text()
    assert "GITLAB_TOKEN=glpat_REPLACE_ME" in env_text
    assert "GITLAB_BASE_URL=https://git.example.com" in env_text


def test_run_interview_gitlab_default_host_omits_base_url_env(tmp_path, monkeypatch) -> None:
    answers = iter(
        [
            "Demo",
            "demo",
            "gitlab",
            "acme",
            "",  # accept default gitlab.com
            str(tmp_path / "ws"),
            "product-owners",
            "platform-eng",
        ]
    )
    out = StringIO()

    def fake_input(prompt: str) -> str:
        return next(answers)

    _patch_registry(monkeypatch, tmp_path)
    run_interview(input_fn=fake_input, out=out)

    env_text = (tmp_path / "env.d" / "demo.env").read_text()
    assert "GITLAB_BASE_URL" not in env_text


def test_resolve_skills_ref_passthrough() -> None:
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "v0.4.3") == "v0.4.3"


def test_resolve_skills_ref_latest(monkeypatch) -> None:
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"tag_name": "v9.9.9"}

    def fake_get(url, headers=None, timeout=None):
        assert "releases/latest" in url
        return mock_response

    monkeypatch.setattr(httpx, "get", fake_get)
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "latest") == "v9.9.9"
    assert resolve_skills_ref("drivestream-lab", "prayog-skills", "LATEST") == "v9.9.9"


def test_resolve_skills_ref_latest_http_error(monkeypatch) -> None:
    mock_response = MagicMock()
    mock_response.status_code = 404

    monkeypatch.setattr(httpx, "get", lambda *a, **k: mock_response)
    with pytest.raises(SkillsRefResolveError, match="HTTP 404"):
        resolve_skills_ref("drivestream-lab", "prayog-skills", "latest")
