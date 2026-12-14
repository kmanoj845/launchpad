from __future__ import annotations

import subprocess
from pathlib import Path

from launchpad.harness.submodules import compare_local_to_origin, pin_git_ref, pin_submodule


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_identity(repo: Path) -> None:
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")


def test_pin_git_ref_advances_mutable_remote_branch(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    source = tmp_path / "source"
    checkout = tmp_path / "checkout"

    _git(tmp_path, "init", "--bare", str(remote))
    source.mkdir()
    _git(source, "init")
    _init_identity(source)
    _git(source, "switch", "-c", "pilot")
    (source / "value.txt").write_text("one\n", encoding="utf-8")
    _git(source, "add", "value.txt")
    _git(source, "commit", "-m", "one")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-u", "origin", "pilot")
    first = _git(source, "rev-parse", "HEAD")

    _git(tmp_path, "clone", str(remote), str(checkout))
    assert pin_git_ref(checkout, "pilot")
    assert _git(checkout, "rev-parse", "HEAD") == first

    (source / "value.txt").write_text("two\n", encoding="utf-8")
    _git(source, "add", "value.txt")
    _git(source, "commit", "-m", "two")
    _git(source, "push")
    second = _git(source, "rev-parse", "HEAD")

    assert pin_git_ref(checkout, "pilot")
    assert _git(checkout, "rev-parse", "HEAD") == second
    assert _git(checkout, "branch", "--show-current") == ""


def test_pin_git_ref_advances_retargeted_tag(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    source = tmp_path / "source"
    checkout = tmp_path / "checkout"

    _git(tmp_path, "init", "--bare", str(remote))
    source.mkdir()
    _git(source, "init")
    _init_identity(source)
    _git(source, "switch", "-c", "main")
    (source / "value.txt").write_text("one\n", encoding="utf-8")
    _git(source, "add", "value.txt")
    _git(source, "commit", "-m", "one")
    _git(source, "tag", "v0.x.y-rc1")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-u", "origin", "main")
    _git(source, "push", "origin", "v0.x.y-rc1")
    first = _git(source, "rev-parse", "HEAD")

    _git(tmp_path, "clone", str(remote), str(checkout))
    assert pin_git_ref(checkout, "v0.x.y-rc1")
    assert _git(checkout, "rev-parse", "HEAD") == first

    (source / "value.txt").write_text("two\n", encoding="utf-8")
    _git(source, "add", "value.txt")
    _git(source, "commit", "-m", "two")
    _git(source, "tag", "-f", "v0.x.y-rc1")
    _git(source, "push", "--force", "origin", "v0.x.y-rc1")
    second = _git(source, "rev-parse", "HEAD")

    # Stale local tag still points at first until apply force-fetches.
    assert _git(checkout, "rev-parse", "v0.x.y-rc1") == first
    tip = compare_local_to_origin(checkout, "v0.x.y-rc1")
    assert tip.unavailable is False
    assert tip.in_sync is False
    assert tip.origin_sha == second

    assert pin_git_ref(checkout, "v0.x.y-rc1")
    assert _git(checkout, "rev-parse", "HEAD") == second
    assert _git(checkout, "rev-parse", "v0.x.y-rc1") == second

    tip_after = compare_local_to_origin(checkout, "v0.x.y-rc1")
    assert tip_after.in_sync is True


def test_pin_submodule_follows_changed_source_url(tmp_path: Path, monkeypatch) -> None:
    """Changing the declared skills source must re-point the existing checkout."""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")

    def make_remote(name: str, tag: str, *, base: Path | None = None) -> Path:
        work = tmp_path / f"{name}-work"
        if base is None:
            work.mkdir()
            _git(work, "init")
        else:
            _git(tmp_path, "clone", str(base), str(work))
        _init_identity(work)
        (work / f"{name}.txt").write_text(name, encoding="utf-8")
        _git(work, "add", ".")
        _git(work, "commit", "-m", name)
        _git(work, "tag", tag)
        bare = tmp_path / f"{name}.git"
        _git(tmp_path, "clone", "--bare", str(work), str(bare))
        return bare

    old = make_remote("old", "v1")
    new = make_remote("new", "v2")  # independent repo: v2 exists only here

    parent = tmp_path / "parent"
    parent.mkdir()
    _git(parent, "init")
    _init_identity(parent)
    (parent / "README.md").write_text("x", encoding="utf-8")
    _git(parent, "add", ".")
    _git(parent, "commit", "-m", "init")

    assert pin_submodule(parent, "skills", str(old), "v1")
    assert _git(parent / "skills", "remote", "get-url", "origin") == str(old)

    # Same checkout, new source + a tag only the new source has.
    assert pin_submodule(parent, "skills", str(new), "v2")
    assert _git(parent / "skills", "remote", "get-url", "origin") == str(new)
    assert _git(parent / "skills", "describe", "--tags") == "v2"
