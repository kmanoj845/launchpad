# prayog-skills — GitLab compatibility gaps

Found while testing `feat/gitlab-provider` end-to-end against a real GitLab
group (see `gitlab-provider-status.md`, `gitlab-provider-test-plan.md`).
**Scope note:** everything below is in `prayog-skills`
(github.com/drivestream-lab/prayog-skills), a separate repo launchpad only
pins as a submodule — none of it is a `launchpad` bug, and none of it
blocks this PR. Filed here for traceability before doing the actual fix
work in that repo.

## What launchpad itself already gets right

Confirmed end-to-end on 4 real GitLab repos (`sangam-meta`, `sangam-backend`,
`sangam-android`, `sangam-ios`): repo/team/branch creation, board creation +
linking + persistence (`board-bind`), CODEOWNERS destination (repo root vs
`.github/`), forge issue/MR templates, delivery-gate label creation
(`impact-map-*`, `spec-*`, `wave-accepted`), skills materialization. No
changes needed on the launchpad side for anything in this document.

## Method

Manually walked the `create-board-tickets` skill's documented process (T0-T5)
against a real WorkManifest (adapted from the skill's own
`prompts/fixtures/happy_path.inputs.yaml`-equivalent `valid.yaml` contract
fixture), targeting the real `sangam` GitLab group — since no `ForgeClient`
implementation exists inside `prayog-skills` itself (confirmed by search;
it's referenced only in prose, presumably implemented in a separate
orchestrator this session had no access to). Verified every claim via
direct GitLab API reads afterward — not by trusting the skill's own
"success" narrative.

## Confirmed working on GitLab (once translated by hand)

- Creating EPIC + wave issues with an initiative label — works via a plain
  `POST /projects/:id/issues` with `labels=`, auto-creates the label if
  absent.
- Cross-repo hierarchy (an EPIC in one repo, waves in different repos —
  the real FE+BE / mobile+backend case) — works via:
  - GitLab's `relates_to` issue-links API, cross-project (`target_project_id`
    on a different repo than the source issue) — confirmed via API.
  - A task-list in the EPIC body using GitLab's full cross-project reference
    syntax (`namespace/project#iid` instead of bare `#iid` for same-repo)
    — confirmed via GitLab's `/markdown` render API: both same-repo and
    cross-repo references render as real clickable `gfm-issue` links with
    correct `href`/`data-project`/`data-iid`, and the task list's
    `task_completion_status` counts both.
- Group boards auto-include every project's issues (no explicit
  "add to board" step needed, unlike GitHub Projects v2).

## Confirmed NOT working / not supported on this GitLab tier

- **True parent/child issue hierarchy** (`blocks`/`is_blocked_by` link
  types) — 404s / rejected on Free/Core; Premium+ only. Confirmed via
  direct API test (both form-encoded and JSON bodies). `relates_to` +
  task-list is the only Free-tier substitute for hierarchy.

## Concrete gaps found in prayog-skills' own files

| # | File | Gap |
|---|------|-----|
| 1 | `workflow.yaml` — `prd-pr-action`, `spec-pr-action`, `prd-merge` (and any other `external-action` node) | Hardcodes `provider: github` as a literal field value. This is the orchestration file itself, not documentation — the most fundamental gap of the set. |
| 2 | `skills/forge/create-board-tickets/references/output-template.md` | "Executed commands" section is `gh issue create --repo ... --parent {EPIC#} --project {board_name}` only. No GitLab path at all, and `--parent` doesn't even model cross-repo waves on GitHub either — needs to document the `relates_to` + full-path task-list pattern proven above (which is itself a *better* pattern than gh's single-repo `--parent`, not just a GitLab port). |
| 3 | `skills/forge/create-board-tickets/SKILL.md` §7 (Hierarchy) | "EPIC first, then each wave as sub-issue" language implies a hierarchy primitive GitLab Free doesn't have. Needs to name the actual mechanism (`relates_to` + task-list) and flag the Premium+ gate on true blocking links. |
| 4 | `skills/development/spec-implementation-plan/SKILL.md` (line 7); `references/output-template.md` (lines 359-360) | Comment "Board seeding (`gh issue create`) happens after spec"; `target: org: {github-org}` / `project: {GitHub Project name}` placeholder text. The actual YAML keys (`target.org`, `target.project`) are already forge-neutral — only the human-facing placeholder text needs rewording. |
| 5 | `skills/development/pre-implement/SKILL.md` (line 86) | Verifies `spec-lgtm` was present on the merged PR head via `gh pr view` — no GitLab MR equivalent (`GET /projects/:id/merge_requests/:iid`, check `labels`). |
| 6 | `skills/requirements/prd-impact-map/references/output-template.md` (line 204) | Recommends GitHub's `requested_reviewers` REST endpoint for adding a reviewer — GitLab's equivalent is `PUT /projects/:id/merge_requests/:iid` with `reviewer_ids`, a different shape, not a drop-in rename. |
| 7 | `skills/engg-reviews/post-product-questions/SKILL.md` (lines 68, 84); `skills/engg-reviews/implementation-plan.md` (line 170) | `gh pr view`, `gh pr comment {N} --repo ...` — need GitLab Merge Request Notes API equivalents (`POST /projects/:id/merge_requests/:iid/notes`). |

## Positive precedent

`skills/forge/open-draft-pr/` — the skill that actually opens PRs/MRs and
applies the `-pending` labels (`apply_labels` from `workflow.yaml`) — has
**zero** hardcoded GitHub-only commands anywhere in it (`SKILL.md` or any
reference file). It's already fully tool-neutral. This proves the pattern
is achievable without a rewrite; the 7 items above are the concrete
remaining gaps, not a wholesale redesign.

## Also found: title-convention consistency note (own testing mistake, not a skill bug)

While hand-emulating the skill, wave issues for a cross-repo test initiative
were mistakenly given ad hoc titles (`WBE`, `WAND`) instead of the
documented sequential convention (`[{INITIATIVE} W0] ...`,
`[{INITIATIVE} W1] ...` — sequential across the whole initiative regardless
of which repo each wave lives in; repo identity is tracked structurally via
the WorkManifest's `work[].repo` field, not encoded in the title). Not a
skill defect — a reminder for whoever does the actual fix work to follow
`spec-implementation-plan`'s title template exactly rather than improvising.

## Suggested next steps

1. Fix item #1 (`workflow.yaml`'s hardcoded `provider: github`) first — it's
   the orchestration layer, and the other 6 are downstream of it in practice
   (an agent walking the workflow hits #1 before ever reaching the others).
2. For items #2/#3 (`create-board-tickets`), write the GitLab path using the
   confirmed-working `relates_to` + full-path-task-list pattern rather than
   inventing a new one.
3. For items #5/#6/#7, the fix is mechanical — swap each `gh` command for
   the equivalent GitLab REST call already named above.
4. Test thoroughly against a real GitLab sandbox the same way this PR's
   GitLab support was tested (throwaway group, real API calls, independent
   verification reads — not just trusting each skill's own success
   narrative), plus the existing `prayog-skills` unit test suite
   (`tests/test_workmanifest_contract.py`, fixture-based happy-path tests)
   extended with GitLab-specific fixtures/assertions where the gap is
   forge-specific.
