"""Tests for the GitLab ForgeProvider and gitlab_ops REST helpers."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from launchpad import gitlab_ops as gl
from launchpad.forge.protocol import ForgeProvider
from launchpad.forge.providers import get_provider
from launchpad.forge.providers.gitlab import GitLabForgeProvider
from launchpad.gitlab_client import GitLabClient, GitLabError


def test_gitlab_provider_registered() -> None:
    assert get_provider("gitlab") is GitLabForgeProvider


def test_gitlab_provider_satisfies_protocol() -> None:
    with GitLabForgeProvider(dry_run=True) as forge:
        assert isinstance(forge, ForgeProvider)


class TestDryRun:
    """dry_run=True must never hit the network and must be a safe no-op."""

    def test_ensure_team_dry_run(self, capsys: pytest.CaptureFixture) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            forge.ensure_team("acme", "qa-team")
        assert "ensure team (subgroup): acme/qa-team" in capsys.readouterr().out

    def test_ensure_repo_dry_run(self, capsys: pytest.CaptureFixture) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            forge.ensure_repo("acme", "backend-api", visibility="private")
        assert "ensure repo (project): acme/backend-api" in capsys.readouterr().out

    def test_add_team_to_repo_dry_run(self, capsys: pytest.CaptureFixture) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            forge.add_team_to_repo("acme", "backend-api", "backend-devs", permission="push")
        assert "share project acme/backend-api with group backend-devs" in capsys.readouterr().out

    def test_team_repo_permission_dry_run_returns_sentinel(self) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            assert forge.team_repo_permission("acme", "backend-api", "backend-devs") == "dry-run"

    def test_ensure_project_board_dry_run_returns_id(self) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            assert forge.ensure_project_board("acme", "Engineering board") == "dry-run-board-id"

    def test_link_repo_to_project_dry_run_is_noop(self, capsys: pytest.CaptureFixture) -> None:
        with GitLabForgeProvider(dry_run=True) as forge:
            forge.link_repo_to_project("acme", "backend-api", "1")
        assert "no-op on GitLab" in capsys.readouterr().out


def _client(transport: httpx.MockTransport) -> GitLabClient:
    client = GitLabClient(token="glpat-test", dry_run=False)
    client._rest = httpx.Client(base_url="https://gitlab.example.com/api/v4", transport=transport)
    return client


def test_ensure_team_creates_subgroup_when_absent() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path == "/api/v4/groups/acme/qa-team":
            return httpx.Response(404, json={"message": "404 Group Not Found"})
        if request.url.path == "/api/v4/groups/acme":
            return httpx.Response(200, json={"id": 1, "full_path": "acme"})
        if request.url.path == "/api/v4/groups" and request.method == "POST":
            body = json.loads(request.content)
            assert body["parent_id"] == 1
            assert body["path"] == "qa-team"
            return httpx.Response(201, json={"id": 2, "full_path": "acme/qa-team"})
        raise AssertionError(f"unexpected request: {request.method} {request.url.path}")

    client = _client(httpx.MockTransport(handler))
    gl.ensure_team(client, "acme", "qa-team", description="QA")
    assert ("POST", "/api/v4/groups") in calls


def test_ensure_team_is_idempotent_when_subgroup_exists() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v4/groups/acme/qa-team":
            return httpx.Response(200, json={"id": 2, "full_path": "acme/qa-team"})
        raise AssertionError(f"unexpected POST — not idempotent: {request.method} {request.url.path}")

    client = _client(httpx.MockTransport(handler))
    gl.ensure_team(client, "acme", "qa-team")  # must not POST


def test_add_team_to_repo_shares_project_with_correct_access_level() -> None:
    shared_calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v4/projects/acme/backend-api":
            return httpx.Response(200, json={"id": 10, "shared_with_groups": []})
        if path == "/api/v4/groups/acme/backend-devs":
            return httpx.Response(200, json={"id": 20, "full_path": "acme/backend-devs"})
        if path == "/api/v4/projects/10/share":
            body = json.loads(request.content)
            shared_calls.append(body)
            return httpx.Response(201, json={})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    gl.add_team_to_repo(client, "acme", "backend-api", "backend-devs", permission="push")
    assert shared_calls == [{"group_id": 20, "group_access": 30}]  # push -> Developer (30)


def test_ensure_group_board_reuses_default_board() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v4/groups/acme":
            return httpx.Response(200, json={"id": 1})
        if path == "/api/v4/groups/1/boards" and request.method == "GET":
            return httpx.Response(200, json=[{"id": 5, "name": "Development"}])
        raise AssertionError(f"unexpected request: {request.method} {path} (should not create a new board)")

    client = _client(httpx.MockTransport(handler))
    board_id = gl.ensure_group_board(client, "acme", "Engineering board")
    assert board_id == "5"


def test_instance_tier_free() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v4/metadata"
        return httpx.Response(200, json={"version": "17.7.7-ee", "enterprise": False})

    client = _client(httpx.MockTransport(handler))
    assert gl.instance_tier(client) == "free"


def test_instance_tier_premium_or_higher() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"version": "17.7.7-ee", "enterprise": True})

    client = _client(httpx.MockTransport(handler))
    assert gl.instance_tier(client) == "premium_or_higher"


def test_instance_tier_unknown_on_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={})

    client = _client(httpx.MockTransport(handler))
    assert gl.instance_tier(client) == "unknown"


def test_ensure_group_board_404_reports_free_tier(capsys: pytest.CaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v4/groups/acme":
            return httpx.Response(200, json={"id": 1})
        if path == "/api/v4/groups/1/boards" and request.method == "GET":
            return httpx.Response(200, json=[])
        if path == "/api/v4/groups/1/boards" and request.method == "POST":
            return httpx.Response(404, json={"message": "404 Not Found"})
        if path == "/api/v4/metadata":
            return httpx.Response(200, json={"version": "17.7.7-ce", "enterprise": False})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    board_id = gl.ensure_group_board(client, "acme", "Engineering board")
    assert board_id == ""
    out = capsys.readouterr().out
    assert "confirmed Free/Core tier" in out
    assert "https://gitlab.com/groups/acme/-/boards" in out
    assert "launchpad board-bind --meta --apply" in out


def test_persist_gitlab_board_writes_number_and_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITLAB_BASE_URL", "https://git.example.com")
    config = tmp_path / "config"
    config.mkdir()
    gov = config / "governance-acme.yaml"
    gov.write_text(
        "project_board:\n  enabled: true\n  name: \"Acme Board\"\n",
        encoding="utf-8",
    )
    from launchpad.commands.init_client import _persist_gitlab_board

    _persist_gitlab_board(config, "mbl/labs/sabha", "Acme Board", "361")
    text = gov.read_text(encoding="utf-8")
    assert "number: 361" in text
    assert "url: https://git.example.com/groups/mbl/labs/sabha/-/boards/361" in text


def test_gitlab_board_followup_names_page_and_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITLAB_BASE_URL", "https://git.example.com")
    monkeypatch.delenv("LAUNCHPAD_CLIENT", raising=False)
    from launchpad.commands.init_client import _gitlab_board_followup

    lines = _gitlab_board_followup("mbl/labs/sabha", "sabha")
    assert lines == [
        "Open https://git.example.com/groups/mbl/labs/sabha/-/boards once so GitLab creates the default board.",
        "launchpad --client sabha board-bind --meta --apply",
    ]


def test_set_default_branch_seeds_develop_from_main() -> None:
    calls: list[tuple[str, str]] = []
    created: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append((request.method, path))
        if request.method == "GET" and path.endswith("/projects/acme/app"):
            return httpx.Response(200, json={"id": 9, "default_branch": "main"})
        if request.method == "GET" and path.endswith("/repository/branches/develop"):
            return httpx.Response(404, json={"message": "404 Branch Not Found"})
        if request.method == "GET" and path.endswith("/repository/branches/main"):
            return httpx.Response(200, json={"name": "main"})
        if request.method == "POST" and path.endswith("/repository/branches"):
            body = json.loads(request.content)
            created.append(body)
            return httpx.Response(201, json={"name": body["branch"]})
        if request.method == "PUT" and path.endswith("/projects/9"):
            body = json.loads(request.content)
            assert body == {"default_branch": "develop"}
            return httpx.Response(200, json={"id": 9, "default_branch": "develop"})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    gl.set_default_branch(client, "acme", "app", "develop")
    assert created == [{"branch": "develop", "ref": "main"}]
    assert any(method == "PUT" for method, _ in calls)


def test_set_default_branch_skips_seed_when_develop_exists() -> None:
    posts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/projects/acme/app"):
            return httpx.Response(200, json={"id": 9, "default_branch": "main"})
        if request.method == "GET" and path.endswith("/repository/branches/develop"):
            return httpx.Response(200, json={"name": "develop"})
        if request.method == "POST" and path.endswith("/repository/branches"):
            posts.append(path)
            return httpx.Response(201, json={})
        if request.method == "PUT" and path.endswith("/projects/9"):
            return httpx.Response(200, json={"id": 9, "default_branch": "develop"})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    gl.set_default_branch(client, "acme", "app", "develop")
    assert posts == []


def test_set_default_branch_noop_when_already_default() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/projects/acme/app"):
            return httpx.Response(200, json={"id": 9, "default_branch": "develop"})
        if request.method == "GET" and path.endswith("/repository/branches/develop"):
            return httpx.Response(200, json={"name": "develop"})
        raise AssertionError(f"unexpected mutating request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    gl.set_default_branch(client, "acme", "app", "develop")


def test_set_default_branch_errors_without_seed_tip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/projects/acme/app"):
            return httpx.Response(200, json={"id": 9, "default_branch": ""})
        if request.method == "GET" and "/repository/branches/" in path:
            return httpx.Response(404, json={"message": "404 Branch Not Found"})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    with pytest.raises(GitLabError) as exc:
        gl.set_default_branch(client, "acme", "app", "develop")
    assert exc.value.status == 400


def test_gitlab_ci_template_enforces_prefix_hygiene() -> None:
    text = (
        Path(__file__).resolve().parents[1]
        / "launchpad"
        / "templates"
        / "gitlab"
        / "gitlab-ci.yml"
    ).read_text(encoding="utf-8")
    assert "NAMING_MODE: standard" in text
    assert "policy-merge-source:" in text
    assert "feature\\/.*" not in text
    assert "CI_MERGE_REQUEST_TARGET_BRANCH_NAME =~ /^(develop|main)$/" in text
    assert "CI_PIPELINE_SOURCE == \"merge_request_event\"" in text


def test_update_branch_protection_requires_succeeding_pipeline() -> None:
    puts: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/projects/acme/app"):
            return httpx.Response(200, json={"id": 9, "path_with_namespace": "acme/app"})
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "POST" and path.endswith("/protected_branches"):
            return httpx.Response(201, json={"name": "develop"})
        if request.method == "POST" and path.endswith("/approval_rules"):
            return httpx.Response(404, json={"message": "404"})
        if request.method == "PUT" and path.endswith("/projects/9"):
            puts.append(json.loads(request.content))
            return httpx.Response(200, json={"id": 9})
        raise AssertionError(f"unexpected request: {request.method} {path}")

    client = _client(httpx.MockTransport(handler))
    gl.update_branch_protection(client, "acme", "app", "develop")
    assert puts == [
        {
            "only_allow_merge_if_pipeline_succeeds": True,
            "allow_merge_on_skipped_pipeline": False,
        }
    ]
