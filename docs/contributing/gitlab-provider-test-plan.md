# feat/gitlab-provider — test plan for merge sign-off

Purpose: give the repo owner a short, reproducible checklist to confirm
(a) the GitLab addition works, and (b) it did not regress the existing
GitHub path. Everything below has already been run once (see
`gitlab-provider-status.md` for full logs/findings) — this is the
condensed re-run checklist.

**Out of scope for this sign-off, tracked separately**: real-world testing
of `create-board-tickets` and related skills against GitLab surfaced several
GitHub-only assumptions inside `prayog-skills` itself (a separate repo this
one only pins as a submodule). See
[`prayog-skills-gitlab-gaps.md`](prayog-skills-gitlab-gaps.md) for the full
list — none of it is a `launchpad` bug or blocks this PR.

## 1. Automated

```
python -m pytest -q
```
Expect: all tests pass (197 at last run: 179 pre-merge + 18 from
main's 0.5.36 config-scalable-stacks feature this branch merged in).

## 2. GitHub regression check (does old provider still work?)

Either is sufficient:

- **Fast/no-cost**: dry-run against any already-onboarded real GitHub
  client — `launchpad --client <id> doctor`, `status --meta`,
  `init-client --meta --dry-run`. Confirm output is unchanged from
  pre-branch behavior (no GitLab-only strings, no crashes).
- **Full-fidelity** (what was actually done for this PR): fresh
  `launchpad onboard interview` → real throwaway GitHub org →
  `init-client --apply` → `apply-harness --apply` →
  `apply-gates --apply` → `apply-forge-templates --apply` →
  `board-bind --apply` → `status --meta`. Confirm:
  - `CODEOWNERS` lands at `.github/CODEOWNERS` (not repo root).
  - Forge templates render as `.github/ISSUE_TEMPLATE/*.yml` +
    `pull_request_template.md` (not GitLab markdown).
  - `status` ends fully green.

## 3. GitLab new-provider check

Same sequence as above, against a real (self-hosted or gitlab.com)
GitLab group instead:
  - `CODEOWNERS` lands at repo root (not `.github/`).
  - Forge templates render as `.gitlab/issue_templates/*.md` +
    `.gitlab/merge_request_templates/Default.md`.
  - `apply-harness` seeds `.gitlab-ci.yml`.
  - Group board: on Free/Core tier, `ensure_group_board` 404s by
    design (documented, not a bug) — open the group's Issue Boards
    page once in a browser first, then `board-bind --apply` should
    resolve and self-persist `number`/`url` into governance.yaml.
  - `status` ends fully green.

## 4. Specific regression points this merge touched

The 0.5.36 merge (`846da4f`) had exactly one real conflict —
`apply_harness.py`'s CODEOWNERS seeding — because main independently
rewrote CODEOWNERS rendering (family-based, `codeowners_render.py`)
while this branch made it provider-aware. Confirm both survived the
merge together:
  - [ ] GitHub CODEOWNERS still renders via the family system
        (`layout: <family>` in `owners.layout`) at `.github/CODEOWNERS`.
  - [ ] GitLab CODEOWNERS renders the same family content at repo-root
        `CODEOWNERS`.

## 5. Known non-blocking findings (not gates for merge)

- GitLab Free/Core: group-board REST creation 404s unconditionally;
  documented workaround (browser page-load once) — see status doc §1.
- GitLab Free/Core: MR approval-rules API 404s (Premium+ only);
  branch protection falls back to approval-count-only, matching
  GitHub parity — see status doc §2.
- GitHub Free (private repos): branch-protection API 403s
  ("Upgrade to Pro") — a GitHub plan limitation, not a launchpad bug,
  hit during this test's GitHub sandbox run.
- **Provider-agnostic, pre-existing bug found during this testing,
  unrelated to the GitLab work.** `onboard interview`'s generated
  harness template (`launchpad/onboarding/interview.py`,
  `_render_harness`) hardcodes:
  ```yaml
  community_skills:
    - source: github/awesome-copilot
      ref: v1.0.0
      skill: prd
  ```
  This ref has never been resolvable: `github/awesome-copilot` has
  **zero tags and zero releases** on GitHub (confirmed directly via
  `GET /repos/github/awesome-copilot/tags` and `.../releases/latest`
  — both empty/404). It isn't a case of the tag being deleted or
  renamed upstream; that value was never valid. Concretely, this means
  **every single fresh `onboard interview` run — on either provider —
  produces a guaranteed, reproducible failure** on the very first
  `apply-harness` (`✗ community submodule pin failed`), because
  `pin_git_ref()` tries a tag-only fetch first, then a generic
  ref fetch as fallback (which covers branches too) — and `v1.0.0`
  matches neither a tag nor a branch on that repo, so both attempts
  fail. It is non-fatal (apply-harness continues, prints a `WARN` and
  a `✗`), but it is a broken default, not an edge case.

  The fix: change `ref: v1.0.0` → `ref: main` in that one template.
  `main` is `github/awesome-copilot`'s actual default branch
  (confirmed via `GET /repos/github/awesome-copilot` →
  `default_branch: main`), so it resolves cleanly on the fallback
  fetch. Reproduced and confirmed fixed twice in this test pass: once
  on the GitLab sandbox (`sangam`), once on the GitHub sandbox
  (`launchpad-test`) — same symptom, same one-line fix, on both
  providers.

  **Independent real-world confirmation**: the actual production
  `drivestream` client's `config/harness-autrio10x.yaml` already
  contains a hand-written workaround for this exact problem, with a
  comment explaining why:
  ```yaml
  # awesome-copilot has no release tags yet — pin main @ 2026-07-09
  - source: github/awesome-copilot
    ref: 44ffa65c503feee850fad4186b21ab5c913777a9
  ```
  I.e. this issue was already independently discovered and manually
  worked around in a real programme, by pinning to a SHA on `main`
  rather than the never-valid `v1.0.0` tag — the same root cause and
  the same fix direction proposed here. This confirms the problem is
  not an artifact of the sandbox testing in this PR; every operator
  onboarding a new programme hits it and has to rediscover the same
  workaround independently unless the template default is fixed.

  Decided: this fix ships inside this PR rather than a separate one.

## Sign-off

- [ ] `pytest` green
- [ ] GitHub flow re-verified (dry-run or full sandbox)
- [ ] GitLab flow re-verified (full sandbox)
- [ ] CODEOWNERS destination correct on both providers post-merge
- [ ] Known findings above reviewed and accepted as non-blocking
