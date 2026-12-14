# prayog-skills — GitLab compatibility gaps

**Status: fixed, for the human-walked skills only.** All 7 gaps below are
resolved on the `kmanoj845/prayog-skills` fork's `feat/gitlab-compat` branch
(tag `v0.5.6-gitlab-rc.1`), based off `develop`. Not yet in upstream
`drivestream-lab/prayog-skills`. This document is kept as the findings record;
see "Fix summary" below for what shipped. Gateflow's automated `ForgeClient`
is not covered: see `gateflow-forgeclient-github-only.md`.

Found while testing `feat/gitlab-provider` end-to-end against a real GitLab
group (see `gitlab-provider-status.md`, `gitlab-provider-test-plan.md`).
**Scope note:** everything below is in `prayog-skills`
(github.com/drivestream-lab/prayog-skills), a separate repo launchpad only
pins as a submodule — none of it is a `launchpad` bug, and none of it
blocked this PR.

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

## Concrete gaps found in prayog-skills' own files (all fixed)

| # | File | Gap | Fix |
|---|------|-----|-----|
| 1 | `workflow.yaml` — `prd-pr-action`, `spec-pr-action`, `prd-merge` (and any other `external-action` node) | Hardcodes `provider: github` as a literal field value. This is the orchestration file itself, not documentation — the most fundamental gap of the set. | Removed the field from all 10 `external-action` nodes — unused by any test/schema/script; provider comes from governance, never a literal here. Regression test added. |
| 2 | `skills/forge/create-board-tickets/references/output-template.md` | "Executed commands" section is `gh issue create --repo ... --parent {EPIC#} --project {board_name}` only. No GitLab path at all, and `--parent` doesn't even model cross-repo waves on GitHub either. | Documented the `relates_to` + full-path task-list pattern, empirically verified (including a real cross-repo EPIC-in-backend / wave-in-android test). |
| 3 | `skills/forge/create-board-tickets/SKILL.md` §7 (Hierarchy) | "EPIC first, then each wave as sub-issue" language implies a hierarchy primitive GitLab Free doesn't have. | Names the actual mechanism (`relates_to` + task-list) and flags the confirmed Premium+ gate on true blocking links. |
| 4 | `skills/development/spec-implementation-plan/SKILL.md` (line 7); `references/output-template.md` (lines 359-360) | Comment "Board seeding (`gh issue create`) happens after spec"; `target: org: {github-org}` / `project: {GitHub Project name}` placeholder text. | Reworded forge-neutral; actual YAML keys were already fine. |
| 5 | `skills/development/pre-implement/SKILL.md` (line 86) | Verifies `spec-lgtm` was present on the merged PR head via `gh pr view` — no GitLab MR equivalent. | Added `GET /projects/:id/merge_requests/:iid` (check `labels` + `sha`/`merge_commit_sha`) — verified via a real throwaway MR. |
| 6 | `skills/requirements/prd-impact-map/references/output-template.md` (line 204) | Recommends GitHub's `requested_reviewers` REST endpoint — GitLab's equivalent is a different shape. | Added `PUT /projects/:id/merge_requests/:iid` with `reviewer_ids` — verified live. |
| 7 | `skills/engg-reviews/post-product-questions/SKILL.md` (lines 68, 84); `skills/engg-reviews/implementation-plan.md` (line 170) | `gh pr view`, `gh pr comment {N} --repo ...`. | Added the GitLab Merge Request Notes API (`POST /projects/:id/merge_requests/:iid/notes`) — verified live.|

**One more bug found while verifying the fix itself, not in the original
pass**: the first draft of items #2 and #7's GitLab commands used
`{org}%2F{repo}` — encoding only the separator between org and repo. This
404s the moment `{org}` itself contains a `/`, which it does for any
nested GitLab group (e.g. `mbl/cai/sangam` — a first-class, common case,
not an edge case). Confirmed via direct API test (404 vs 200) and fixed by
building one fully-percent-encoded project path instead of concatenating a
raw placeholder with a literal `%2F`. A regex-based regression test scans
every fenced code block under `skills/` for this exact bug signature —
manually confirmed the regex fires on the original buggy text before
relying on it.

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

## Fix summary and testing performed

All 7 items plus the nested-group encoding bug found while verifying them
are fixed on `prayog-skills`' `feat/gitlab-compat` branch (`7aaf66b`,
`1a7d01c`). Testing performed, in order of rigor:

1. **Unit tests**: `prayog-skills`' existing suite (112 baseline) plus 1
   regression test (no workflow node may hardcode a `provider` field), 7
   doc-content tests (the GitLab guidance is actually present), and 1
   regex-based regression test (the nested-group encoding bug can't
   silently reappear) — 121 passing total, `scripts/check_consistency.py`
   green, 2 new forbidden-text entries added there too.
2. **Live API verification, not just written from API docs**: every
   GitLab command added was actually run against the real `sangam` GitLab
   sandbox and independently re-read afterward — cross-repo `relates_to`
   links, cross-repo task-list rendering via GitLab's `/markdown` API,
   `GET`/`labels`/`sha` on a real throwaway MR, `PUT reviewer_ids`,
   `POST .../notes`, and the 404-vs-200 proof of the encoding bug itself.
   All throwaway test artifacts (MR, branch) cleaned up after.
3. **What's still unverified**: the two "clarifying note" additions to
   `pre-implement`/`prd-impact-map` are prose only (no new runnable
   command to test); the pre-existing GitHub-side examples in all 7 files
   were left untouched and not re-verified this session.

## Remaining action (separate from this launchpad PR)

Open an upstream PR against `drivestream-lab/prayog-skills` and cut a release.
Then bump the skills pin in each consuming repo, including Gateflow's
`.harness-pin.yaml`.
