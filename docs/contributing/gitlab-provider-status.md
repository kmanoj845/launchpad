# GitLab provider — status

Branch: `feat/gitlab-provider`

## Done

- `schema/programme.py` — `forge.provider: gitlab` accepted.
- `gitlab_client.py` / `gitlab_ops.py` — REST layer (subgroups-as-teams, projects,
  labels, protected branches, group-level issue boards, read-only `get_label` /
  `find_group_board`).
- `forge/providers/gitlab.py` — `GitLabForgeProvider`, registered in
  `forge/providers/__init__.py`, satisfies the `ForgeProvider` protocol.
- `forge/templates/gitlab.py` + `templates/gitlab/**` — markdown issue/MR
  templates (`.gitlab/issue_templates/`, `.gitlab/merge_request_templates/`)
  and a `.gitlab-ci.yml` (ci + policy-branch-name jobs, mirrors the two
  GitHub Actions workflows `apply-harness` auto-seeds).
- `render.py` — provider-aware board/playbook URLs (gitlab.com vs github.com,
  or self-hosted via `GITLAB_BASE_URL`).
- CLI commands dispatch through `get_provider(prog.forge_provider)` instead
  of hardcoding GitHub: `init_client.py`, `apply_gates.py`, `status.py`,
  `doctor.py`, `cli.py`, `board_bind.py`/`board_binding.py` (GitLab has no
  Projects v2 "number" — rewritten to key off the group board id).
- `apply_harness.py` made provider-aware: CODEOWNERS destination
  (`CODEOWNERS` at repo root for GitLab vs `.github/CODEOWNERS`), CI seeding
  (`.gitlab-ci.yml` vs `.github/workflows/*.yml`), board-binding provider
  threaded through.
- Unit tests: `tests/test_gitlab_provider.py`, updated `tests/test_schema.py`
  and `tests/test_apply_forge_templates.py`. Full suite green (163 passed)
  throughout, verified via an isolated venv that never touched the real
  pipx-installed `launchpad`.
- `add-repo` command (`launchpad/commands/add_repo.py`) — config-only,
  declares a new app repo in governance + service-catalog YAML (prompts for
  stack/teams, validated against what's already declared) so repos no
  longer need hand-editing the YAML. No forge calls; `init-client --repo
  <name> --apply` is still the actual creation step. 7 new tests.
- `onboard interview` now asks for the forge provider (github/gitlab) and,
  for gitlab, the group path + optional self-hosted base URL — previously
  hardcoded to GitHub with no way to onboard a GitLab programme without
  hand-editing `programme.yaml` afterward. This also fixed a real bug the
  question exposed: config filenames were built as `f"governance-{org}.yaml"`
  using `org` verbatim, which breaks for GitLab's slash-containing nested-group
  paths (would try to create subdirectories). Filenames now use a sanitized
  `org.replace("/", "-")` suffix; the real `org` value is unaffected inside
  each file's content. 2 new tests (self-hosted URL, default-host omits
  `GITLAB_BASE_URL` from the env stub).

## Verified against a real GitLab instance (2026-08-21)

Tested end-to-end against `git.idc.tarento.com` (self-hosted GitLab CE
17.7.7, confirmed Free/Core via `/metadata` → `"enterprise": false`), group
`mbl/cai/sdd.test`, client id `sdd-test`. Full pipeline exercised for both a
meta repo (`sdd-test-meta`, profile `meta-pm`) and an app repo
(`sdd-test-app`, profile `python-backend`, `delivery_contract: sdd-delivery/v2`):
`init-client`, `apply-forge-templates`, `apply-harness`, `apply-gates`,
`board-bind`, `status`, `doctor`, `whoami` — all green on the app repo's
final `status` run (governance, harness, forge templates, delivery gates,
skills bundle all ✔).

### Bugs found and fixed during this test

1. **Group-level issue board creation 404s via this API endpoint on this
   instance.** Confirmed by direct testing (2026-08-22): `POST
   /groups/:id/boards` 404s unconditionally on Free/Core — reproduced on a
   throwaway subgroup, with and without a project inside it, polled 30s
   with no board ever appearing via the API. The default board *does*
   eventually show up once someone opens the group's Issue Boards page in
   a browser — GitLab appears to lazily provision it on that page load
   alone (its name comes back as GitLab's default, `"Development"`, not
   whatever name was requested), no explicit "Create new board" click
   confirmed necessary. `instance_tier()` (queries `GET /metadata`'s
   `enterprise` flag) now distinguishes this confirmed Free-tier gate from
   an unexplained 404 on a paid instance in the warning text.
   `ensure_group_board` catches the 404 and returns `""` with this warning
   instead of crashing `init-client`; callers already treat falsy
   `board_id` as "skip linking."
2. **Merge request approval rules also 404 on Free/Core tier** (Premium+
   only). `update_branch_protection` now catches this and warns instead of
   aborting branch protection entirely.
3. **`ensure_repo` created projects with zero commits/branches**, so the
   very next call (`set_default_branch`) failed — GitLab has no branches
   until something is pushed. Fixed by passing
   `initialize_with_readme: true` (GitLab's equivalent of GitHub's
   `auto_init: true`, which `github_ops.ensure_repo` already relies on).
4. **That fix exposed a real bug shared by both providers**: `_setup_local_repo`'s
   Case B (local config dir exists, not yet a git repo) does
   `git init` + commit + `git push` with no fetch/merge first — always
   conflicts with the remote's auto-init commit. Latent on GitHub too
   (`auto_init: True` predates this work), just never triggered until GitLab's
   `initialize_with_readme` made the same collision reproducible. Fixed by
   fetching + merging (`--allow-unrelated-histories`) before the push.
5. **`status.py`'s `_forge_templates_ok`/`_forge_templates_stale` had a
   leftover `if provider != "github": return True`** — a guard I missed
   removing when the GitLab template layout went from "not implemented" to
   real. Caused a false "Forge templates: present" even with zero files on
   disk. Fixed.
6. **`resolve_board_binding(org, gov.project_board)` in `status.py` was
   called without `provider=`**, silently defaulting to GitHub URL/regex
   logic. Fixed — `forge_provider` is now computed earlier in `_run_status`
   and threaded through.
7. **Two cosmetic hint bugs** in NEXT-box text: `init_client.py` built a
   scaffold-filename suggestion as `scaffold-{org}.yaml` — breaks for
   GitLab's slash-containing nested-group org values; now uses the actually
   discovered `scaffold-*.yaml` file. `apply_forge_templates.py` and
   `apply_harness.py` both hardcoded `git add .github/...` in the "next
   steps" hint regardless of provider; now branches on `provider`.
8. **`programme/board_binding.py`'s `project_board_url` hardcoded
   `https://gitlab.com/...`** regardless of `GITLAB_BASE_URL` — printed the
   wrong host for this self-hosted instance. Fixed to read
   `GITLAB_BASE_URL`, same pattern as `render.py`/`init_client.py`.

### Confirmed working end-to-end

Subgroup-as-team creation and idempotency, project creation, project↔group
sharing at the correct GitLab access level, branch creation/protection,
label creation, delivery-gate label + team-permission verification,
`.gitlab-ci.yml`/CODEOWNERS/AGENTS.md/`.harness-pin.yaml` seeding, prayog-skills
submodule pinning (cross-host: a GitHub-hosted submodule inside a
GitLab-hosted repo works fine), `status`/`doctor`/`whoami` provider dispatch.
Group-board resolution confirmed fully working once a board exists (user
opened the group's Issue Boards page once in the browser): `board-bind`,
`init-client`'s board-linking step, and `status`'s "Programme board" check
all correctly resolve/report the real board id, name, and (self-hosted)
URL after persisting the resolved `number`/`url` into governance.yaml.

## Still not done

- **`apply-scaffold`**: exercised only in the "disabled, no-op" path (no
  cookiecutter template repo available for this test) — the actual
  cookiecutter-materialization code was not exercised against GitLab.
- **Role-based merge restriction** ("PE team merges app repos", "PM team
  merges meta gated on impact-map LGTM") is not enforced by either provider.
  GitHub's live path (`github_ops.update_branch_protection`) sets
  `restrictions: None` — only `required_approving_review_count`, no
  team-scoped gate. GitLab's approval-rules API is Premium-only anyway
  (confirmed on this instance). Decision (2026-08-21, discussed with user):
  leave both at approval-count-only parity; real enforcement is future work
  requiring, on GitHub, `require_code_owner_reviews` + `restrictions.teams`
  wired into the live path; on GitLab Free, a CI-pipeline-required-check
  workaround for anything role-scoped.
- **`main`/`develop` branch protection has no actual required-approval
  enforcement on this GitLab tier** (see bug #2 above) — branch protection
  exists (push/merge at Developer level, matching GitHub parity) but the
  "N approvals required" policy value is not technically enforced, only
  advisory. This mirrors upstream GitHub behavior on this feature set, not a
  GitLab-specific gap.
- Group board linkage requires a manual one-time step on this instance:
  someone must open the group's Issue Boards page in the browser once
  before `ensure_group_board`/`board-bind` can find a board to use — the
  REST create-board call doesn't work even though GitLab Free is documented
  to support one group board via the UI.

## Second end-to-end pass (2026-08-24)

Re-tested against `git.idc.tarento.com`, group `mbl/cai/sangam`, client id
`sangam` (meta repo only, profile `meta-pm`), on top of the fixes above.
`init-client`, `apply-harness`, `apply-forge-templates`, `apply-gates`,
`board-bind`, `status` all green.

Confirmed `ref: latest` now correctly resolves `prayog-skills` to `v0.5.3`
(published as a real GitHub Release 2026-08-22) with a populated
`forge_skills` list — the bug-#1-era manual pin workaround is no longer
needed for this profile.

One more bug found and fixed:

9. **`board-bind --apply` resolved the real board number/url via the forge
   API but never persisted them into `governance-<org>.yaml`** — it only
   printed a manual "Tip: add to governance..." message. `status`'s
   "Programme board" check kept reporting missing until an operator
   hand-edited the file. Fixed with `persist_board_binding()`
   (`programme/board_binding.py`): patches just the `project_board.number`/
   `url` lines via regex rather than a full YAML dump, since governance
   files are hand-authored and comment-heavy (a `yaml.safe_load`/`dump`
   round-trip would strip all of that). 3 new tests.

Also flagged, not fixed (out of scope — a bad test-fixture value, not a
launchpad bug): a `community_skills` entry pinning `github/awesome-copilot`
at `ref: v1.0.0` failed because that repo has no tags or releases at all;
changed to `ref: main` in the test client's own config.

## Cleanup

Sandbox artifacts left on `git.idc.tarento.com`: group `mbl/cai/sdd.test`
(created by the user), subgroup `sdd-test-devs`, projects `sdd-test-meta` and
`sdd-test-app`. Delete the group when done to remove everything at once.
Local clones: `~/Workspace/sdd-test/`. Local client registration:
`~/.config/launchpad/clients.yaml` (id `sdd-test`) and
`~/.config/launchpad/env.d/sdd-test.env` — remove both if the sandbox group
is deleted.

Second pass: group `mbl/cai/sangam` (created by the user), subgroup
`pe-team`, project `sangam-meta`. Delete the group to remove everything at
once. Local clone: `~/Workspace/sangam-meta/`. Local client registration:
`~/.config/launchpad/clients.yaml` (id `sangam`) and
`~/.config/launchpad/env.d/sangam.env` — remove both if the sandbox group
is deleted.
