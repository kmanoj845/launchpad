"""Tests for apply-scaffold operator-facing template errors."""

from __future__ import annotations

from launchpad.commands.apply_scaffold import _parse_cookiecutter_output


SAMPLE_HOOK_OUTPUT = """
ERROR: state storage account name 'acmeacmetfstatestage' exceeds 24 chars — shorten org_prefix/client, or adjust naming in bootstrap + backend.tf together.
Stopping generation because post_gen_project hook script didn't exit successfully
Traceback (most recent call last):
  File "/Users/me/.local/pipx/venvs/launchpad/lib/python3.14/site-packages/cookiecutter/hooks.py", line 165, in run_hook_from_repo_dir
    run_hook(hook_name, project_dir, context)
cookiecutter.exceptions.FailedHookException: Hook script failed (exit status: 1)
"""


def test_parse_cookiecutter_output_extracts_hook_message():
    messages = _parse_cookiecutter_output(SAMPLE_HOOK_OUTPUT)
    assert len(messages) >= 2
    assert "exceeds 24 chars" in messages[0]
    assert "Stopping generation because" in messages[1]


def test_parse_cookiecutter_output_stops_at_traceback():
    messages = _parse_cookiecutter_output(SAMPLE_HOOK_OUTPUT)
    assert not any("Traceback" in m for m in messages)
    assert not any("FailedHookException" in m for m in messages)


def test_parse_cookiecutter_output_empty():
    assert _parse_cookiecutter_output("") == []


def test_resolve_template_url_shorthands(monkeypatch):
    from launchpad.schema.scaffold import resolve_template_url

    monkeypatch.delenv("GITLAB_BASE_URL", raising=False)
    assert resolve_template_url("gh:o/r") == "https://github.com/o/r"
    assert resolve_template_url("gl:g/sub/r") == "https://gitlab.com/g/sub/r"
    monkeypatch.setenv("GITLAB_BASE_URL", "https://git.example.com/")
    assert resolve_template_url("gl:g/sub/r") == "https://git.example.com/g/sub/r"
    assert resolve_template_url("git+https://x/y.git") == "git+https://x/y.git"


def test_foundation_section_checks_gitlab_templates(monkeypatch, capsys):
    from types import SimpleNamespace

    from launchpad.commands import status

    monkeypatch.setattr(status, "_latest_gitlab_tag", lambda path: "0.2.0")
    entry = SimpleNamespace(template="gl:grp/sub/py-foundation", ref="v0.1.0")
    status._print_foundation_section(SimpleNamespace(meta=None, repos={"app": entry}))
    out = capsys.readouterr().out
    assert "py-foundation" in out and "v0.2.0 available" in out


def test_default_board_url_by_provider(monkeypatch):
    from launchpad.commands.apply_harness import _default_board_url

    monkeypatch.delenv("GITLAB_BASE_URL", raising=False)
    assert _default_board_url("o", "github") == "https://github.com/orgs/o/projects"
    monkeypatch.setenv("GITLAB_BASE_URL", "https://git.example.com")
    assert _default_board_url("a/b", "gitlab") == "https://git.example.com/groups/a/b/-/boards"
