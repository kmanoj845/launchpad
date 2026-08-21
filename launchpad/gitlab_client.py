"""GitLab REST client using PAT (GITLAB_TOKEN)."""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

_TRANSIENT_HTTP = frozenset({408, 429, 500, 502, 503, 504})
_TRANSIENT_EXC = (
    httpx.RemoteProtocolError,
    httpx.ReadTimeout,
    httpx.ConnectTimeout,
    httpx.ConnectError,
    httpx.WriteError,
)


class GitLabError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.body = body


def _api_retries() -> int:
    try:
        return max(1, int(os.environ.get("META_API_RETRIES", "3")))
    except ValueError:
        return 3


def _retry_delay_seconds(attempt: int) -> float:
    try:
        base = max(0.0, int(os.environ.get("META_API_DELAY_MS", "500")) / 1000.0)
    except ValueError:
        base = 0.5
    return base * (2**attempt)


class GitLabClient:
    def __init__(self, token: str | None = None, *, base_url: str | None = None, dry_run: bool = True) -> None:
        self.token = token or os.environ.get("GITLAB_TOKEN")
        if not self.token:
            if dry_run:
                self.token = "dry-run"
            else:
                raise GitLabError(
                    "GITLAB_TOKEN not set. Add it to ~/.config/launchpad/env.d/<client-id>.env "
                    "or export GITLAB_TOKEN. See docs/multi-laptop.md."
                )
        self.dry_run = dry_run
        api_base = (base_url or os.environ.get("GITLAB_BASE_URL") or "https://gitlab.com").rstrip("/")
        self._rest = httpx.Client(
            base_url=f"{api_base}/api/v4",
            headers={"PRIVATE-TOKEN": self.token},
            timeout=60.0,
        )

    def close(self) -> None:
        self._rest.close()

    def __enter__(self) -> GitLabClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def whoami(self) -> str:
        if self.dry_run and self.token == "dry-run":
            return "dry-run"
        return self.rest("GET", "/user")["username"]

    def _request(self, method: str, path: str, *, json_body: dict | None = None, params: dict | None = None) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(_api_retries()):
            try:
                return self._rest.request(method, path, json=json_body, params=params)
            except _TRANSIENT_EXC as exc:
                last_exc = exc
                if attempt + 1 >= _api_retries():
                    break
                delay = _retry_delay_seconds(attempt)
                print(f"  [retry] {method} {path} — {exc!s}; wait {delay:.1f}s")
                time.sleep(delay)
        raise GitLabError(f"{method} {path} failed after retries", body=str(last_exc)) from last_exc

    def rest(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
    ) -> Any:
        path = path if path.startswith("/") else f"/{path}"
        if self.dry_run and method != "GET":
            print(f"[dry-run] {method} {path}")
            return {}
        last_error: GitLabError | None = None
        for attempt in range(_api_retries()):
            r = self._request(method, path, json_body=json_body, params=params)
            if r.status_code == 204:
                return {}
            if r.status_code in _TRANSIENT_HTTP and attempt + 1 < _api_retries():
                delay = _retry_delay_seconds(attempt)
                print(f"  [retry] {method} {path} — HTTP {r.status_code}; wait {delay:.1f}s")
                time.sleep(delay)
                continue
            if r.status_code >= 400:
                last_error = GitLabError(f"{method} {path} failed", r.status_code, r.text)
                if attempt + 1 < _api_retries() and r.status_code in _TRANSIENT_HTTP:
                    time.sleep(_retry_delay_seconds(attempt))
                    continue
                raise last_error
            if not r.content:
                return {}
            return r.json()
        if last_error:
            raise last_error
        return {}

    def group_ok(self, group_path: str) -> bool:
        if self.dry_run and self.token == "dry-run":
            return True
        try:
            self.rest("GET", f"/groups/{_enc(group_path)}")
            return True
        except GitLabError:
            return False


def _enc(path: str) -> str:
    """URL-encode a GitLab namespace path (group/subgroup/project) for path params."""
    from urllib.parse import quote

    return quote(path, safe="")
