# Gateflow's automated `ForgeClient` is GitHub-only

**Status: open limitation, not fixed.** The GitLab fixes on `prayog-skills`'
`feat/gitlab-compat` branch (see `prayog-skills-gitlab-gaps.md`) cover only the
**human-walked** skills: the `skills/forge/*` steps that a person, or an LLM
standing in for one, runs by hand. They do not cover unattended runs through
Gateflow.

## What was found

`drivestream-lab/gateflow` pins `prayog-skills` as a submodule and reads its
`workflow.yaml` and `delivery-contract.yaml` at runtime to decide when to call
its own `ForgeClient` (`src/infra_services/forge_client.py`). That client is
hardcoded to GitHub:

- `GithubSettings.api_base_url` defaults to `https://api.github.com`.
- Auth is GitHub App or PAT only (`GithubTokenProvider`).
- Every request sets `Accept: application/vnd.github+json`.
- A case-insensitive search for `gitlab` across the repo returns no matches:
  no stub, no TODO, no provider abstraction.

## Consequence

If Gateflow dispatches this workflow unattended against a GitLab-hosted
project, it fails at the first forge action (`open_draft_pr`,
`create_board_tickets`, `commit_workspace`, and so on), whatever the skill
text says. Making Gateflow GitLab-capable is separate, larger work in that
repo. It was not attempted.

## Second gap: Gateflow's pin is old

Gateflow's `.harness-pin.yaml` pinned `prayog-skills` at `v0.5.0-rc.2` when
checked. That tag predates `feat/gitlab-compat`. Even after the skills changes
are released upstream, Gateflow keeps reading the old text until someone bumps
that pin.
