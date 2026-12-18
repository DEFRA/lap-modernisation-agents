# Delivery Workflow (branch, commit, push, draft PR)

All steps use `scripts/delivery.py`. Run from the repo root (or pass `--repo`). Exit code 2 means a
rule failed: read the message, fix, rerun. Never work around a refusal.

## 1. Conventions and preflight

```
python .github/skills/dotnet-code-refactor-v2/scripts/delivery.py conventions
python .github/skills/dotnet-code-refactor-v2/scripts/delivery.py preflight --for-commit --expect-clean
```

`conventions` reports the PR template, release components (parsed from the workflow's
`dorny/paths-filter` block), release labels (via `gh label list`), branch prefixes seen, Husky and
Sonar config. `preflight` checks the git identity is the human's, the tree is clean at the start,
and (with `--for-commit`) the branch is not protected.

## 2. Branch

```
delivery.py branch-name --type bugfix|feature|hotfix|chore|docs|refactor --summary "<what>" [--ticket PTL-123]
git checkout -b <name>   # from an up-to-date base
```

Format `<feature|bugfix|hotfix|chore|docs>/<kebab-summary>`; `refactor` maps to `chore`. Never
work on or push `main`, `master`, `develop`, `release`, `production`.

## 3. Quality gate on exactly what will be committed

```
git add <explicit paths>          # never `git add -A` blindly; no unrelated files
python .github/skills/dotnet-code-refactor-v2/scripts/quality_gate.py run --solution <sln>
```

No unstaged or untracked files may remain when committing: the gate result is tied to the staged
diff hash.

## 4. Commit (hooks skipped with -n, deliberately)

The repo's Husky pre-commit runs `dotnet format --verify-no-changes` and the whole test suite. The
agent has already run those (and more) in the gate, so the commit uses `git commit -n` to avoid
running them twice. **`-n` is only allowed after a passing gate for the same staged diff**;
`delivery.py commit` enforces this.

Message file rules (`check-commit` enforces them):
- Subject <= 72 characters, capitalised, imperative mood (`Add`, `Fix`, `Remove`, `Exclude`;
  not `Added`, `Fixes`, `Updating`), no trailing full stop, at least three words, specific.
- Blank line, then an optional body explaining what and why (wrap at about 100).
- **No `Co-authored-by`, no "Generated with", no Copilot/AI attribution of any kind.**
- Author is the human's `git config user.name/email`; the script refuses AI/bot identities.
- Good: `Exclude database migration scripts from duplication detection`.
  Bad: `Updated stuff.`, `Fixes bug`, `feat: added retry`.

```
delivery.py check-commit --message-file msg.txt
delivery.py commit --message-file msg.txt
```

One logical change per commit. Several commits are fine; the gate must pass for each commit.

## 5. Push (human confirmation)

Ask the human to confirm pushing the branch. Then:

```
delivery.py push --execute --confirmed-by "<human name>"
```

Without `--execute` and `--confirmed-by` it is a dry run. Never force-push. In eval/dry-run mode
never pass `--execute`.

## 6. Release labels

```
delivery.py labels --type bugfix|feature|breaking|chore [--bump patch|minor|major | api=minor,web=patch]
```

- Components affected are derived from the changed files and the repo's own path filters (so a
  change in a shared project such as `PTL.Core` affects every component that lists it).
- Exactly one `release:<component>:<patch|minor|major>` label for each affected component; none for
  unaffected components; never a generic `release:patch`.
- Increment: bug fix or refactor/chore = `patch`; backward-compatible feature = `minor`; breaking
  change = `major`. Tests/docs-only changes affect no component, so no release label.
- Labels must already exist in the repo (`gh label list`). Never create or invent labels. If the
  increment or a label is missing, ask the human (the command exits 2 and lists what to decide).
- Also apply type labels only if the repo uses them (for example `bug`, `enhancement`).

## 7. PR body from the repo's template

```
delivery.py pr-body --data pr-data.json --out .git/agent-delivery/pr-body.md
```

Fills the repo's `.github/pull_request_template.md` (never a made-up template): description,
related tickets, type of change, how it was tested, checklist, then appended sections: AI
assistance (tool, human reviewer name), quality gate results (table from `gate-result.json`),
security review, performance considerations, release label rationale.

Rules:
- Ticket numbers only if the human gave them; otherwise the body says none was provided. Never invent.
- Tick only what is true and evidenced (tests passing). **Attestation boxes such as "I have
  self-reviewed my own diff" stay unticked for the human.**
- State what was not verified (for example "SonarCloud analysis not run locally").
- Reviewer name must come from the human.

## 8. Draft PR

```
delivery.py pr-create --title "<imperative title>" --body-file .git/agent-delivery/pr-body.md \
  --labels "release:api:patch,release:web:patch" --type chore            # dry run: prints the command
delivery.py pr-create ... --execute --confirmed-by "<human name>"        # after the human agrees
```

Always `--draft`. The command verifies the gate evidence is for HEAD, labels exist and match the
repo contract, then runs `gh pr create`. It writes `pr-artifact.json` next to the gate result.

## Repos without a .NET solution

`quality_gate.py run` needs a .NET solution, so for a Python/docs-only repo there is no gate
evidence and `delivery.py commit` refuses. Do not bypass it silently. Instead: tell the human, run
the equivalent checks that exist (`check-commit`, compile/tests, `quality_gate.py scan-patterns`),
commit with explicit paths using `git commit -n -F <file>` only after the human agrees, and state
in the PR "Quality gate results" section exactly which checks ran and that the .NET gate was not
applicable. Everything else (branch rule, identity, no trailers, template, draft PR, human
confirmation) still applies.

## What the agent asks the human during delivery

Intake (one batch): reviewer name, ticket id, release increment or component if unclear, base
branch, dry-run or real. Before push and again before `pr-create`: explicit confirmation showing
the branch, commits, gate summary, labels and PR title/body. It also asks whenever a ticket, label
or increment is missing, when the git identity is missing or looks like an AI/bot, or when the
tree is dirty. It never fills these gaps itself.

## Never

Commit or push on a protected branch; skip the gate; use `-n` without a passing gate; amend or
rewrite pushed history; force-push; add AI trailers; tick human attestations; invent tickets,
labels or reviewers; mark a PR ready for review; merge.
