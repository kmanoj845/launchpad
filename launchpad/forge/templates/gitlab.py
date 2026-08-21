"""GitLab forge layout — maps kit templates to .gitlab/ paths.

GitLab issue templates are plain markdown (no YAML issue-forms, no chooser
config) so there is no equivalent of GitHub's ISSUE_TEMPLATE/config.yml.
"""

from __future__ import annotations

from launchpad.forge.templates.github import ForgeTemplateEntry

PROVIDER = "gitlab"

# Meta repo: full forms with Codebase field (kit issues/*.gitlab.md).
META_ENTRIES: tuple[ForgeTemplateEntry, ...] = (
    ForgeTemplateEntry("gitlab/issues/feature.md", ".gitlab/issue_templates/Feature.md"),
    ForgeTemplateEntry("gitlab/issues/bug.md", ".gitlab/issue_templates/Bug.md"),
    ForgeTemplateEntry("gitlab/issues/chore.md", ".gitlab/issue_templates/Chore.md"),
    ForgeTemplateEntry("gitlab/merge_request_template.md", ".gitlab/merge_request_templates/Default.md"),
)

# App repo: no Codebase field (kit issues/*.app.gitlab.md).
APP_ENTRIES: tuple[ForgeTemplateEntry, ...] = (
    ForgeTemplateEntry("gitlab/issues/feature.app.md", ".gitlab/issue_templates/Feature.md"),
    ForgeTemplateEntry("gitlab/issues/bug.app.md", ".gitlab/issue_templates/Bug.md"),
    ForgeTemplateEntry("gitlab/issues/chore.app.md", ".gitlab/issue_templates/Chore.md"),
    ForgeTemplateEntry("gitlab/merge_request_template.md", ".gitlab/merge_request_templates/Default.md"),
)


def entries(*, is_meta: bool) -> tuple[ForgeTemplateEntry, ...]:
    return META_ENTRIES if is_meta else APP_ENTRIES
