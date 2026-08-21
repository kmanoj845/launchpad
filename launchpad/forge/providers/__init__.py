"""Forge provider registry.

Supported providers: github, gitlab
"""

from __future__ import annotations

from launchpad.forge.providers.github import GitHubForgeProvider
from launchpad.forge.providers.gitlab import GitLabForgeProvider

_PROVIDERS = {
    "github": GitHubForgeProvider,
    "gitlab": GitLabForgeProvider,
}


def get_provider(name: str) -> type:
    """Return the provider class for *name*."""
    if name in _PROVIDERS:
        return _PROVIDERS[name]
    raise ValueError(f"Unknown forge provider: '{name}'. Supported: {sorted(_PROVIDERS)}")


__all__ = ["get_provider", "GitHubForgeProvider", "GitLabForgeProvider"]
