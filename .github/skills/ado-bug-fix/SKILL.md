---
# Last reviewed: 2026-12-29 — review quarterly, when defra-ai-config-examples is updated, or when Defra AI Toolkit guidance changes
name: ado-bug-fix
description: >
  Azure DevOps bug-to-draft-PR workflow for apha-cdc-apps: a C# tool (AdoBugFix) reads bugs with a
  PAT kept in git-ignored local settings, sets them Active, creates the feature branch from origin/main,
  verifies each fix with the repository's CI checks, commits one bug per commit, pushes, opens a draft
  PR with gh (or gives the human a pre-filled link when gh is missing) and posts root cause and fix
  details to the bug discussion. Includes the agent-scoped
  preToolUse hook policy. Invoke the ado-bug-fix-orchestrator agent.
argument-hint: "bugIds=797083,796952 featureBranch=bugfix/set101"
license: OGL-UK-3.0
metadata:
  author: defra-digital
  version: "1.0"
---

# Azure DevOps Bug Fix (Skill)

Supports the `ado-bug-fix-orchestrator` agent. Analysis and implementation are delegated to
`dotnet-code-refactor-v2` (change mode); this skill supplies the Azure DevOps, git and GitHub steps
around it, with the same delivery rules as refactor-v2 but implemented in C# (no Python or gh needed
until the PR step).

## Layout

| Path | Purpose |
|---|---|
| `tool/AdoBugFix/` | .NET 10 console tool, shared with the `ado-feature-implementation` agent (`--type "User Story"`). Settings: `appsettings.json` (committed), `appsettings.Local.json` (git-ignored, holds the PAT; start from `appsettings.Local.example.json`). |
| `tool/AdoBugFix.Tests/` | xUnit tests (hook policy, HTML/Markdown conversion, commit rules, release labels, settings, REST client with a stub handler, git operations against a throw-away repository). |
| `tool/AdoBugFix.slnx` | Builds and tests both projects. |
| `hooks/pre-tool-use.ps1` | Hook entry point declared in the agent frontmatter; calls `AdoBugFix hook pre-tool-use`, with fallback rules until the tool is built. |
| `references/setup.md` | One-time setup: PAT, GitHub CLI, build, trust and hook check. |
| `references/templates.md` | Delegation prompts, commit message, PR body and bug comment templates. |

## Tool commands

Run as `dotnet <tool>\bin\Release\net10.0\AdoBugFix.dll <command>`; `--repo <path>` overrides
`Target:RepositoryPath`.

| Command | Changes | What it does and refuses |
|---|---|---|
| `check [--offline] [--type <t>]` | Nothing | Reports PAT presence and source (never the value), Azure DevOps access and the states of the work item type (default Bug), target repo, branch, clean tree, git identity, gh, .NET SDK. Exit 2 with "To fix" steps. |
| `fetch --ids <ids> [--branch <b>] [--type <t>]` | Work folder | Fields as plain text, links, discussion, downloaded attachments and pasted images (only from the organisation's `dev.azure.com` URLs, ≤ 10 MB) into `<type>-<id>.md`/`.json` (`bug-<id>.md`, `user-story-<id>.md`). Warns when the item is not of the expected type. |
| `branch --name <b> [--base main]` | Local repo | `git fetch`, then a new branch from `origin/<base>`. Refuses protected or invalid names, a dirty tree, an existing local or remote branch. |
| `labels [--level patch]` | Nothing | Changed components from the repo's `dorny/paths-filter` block, and the `release:<component>:<level>` labels CI requires. |
| `verify` | Work folder | On the staged diff only (refuses unstaged or untracked files): restore, `dotnet format --verify-no-changes` (line-ending-only findings ignored when `.gitattributes` stores LF), Release build `--warnaserror`, tests (coverage gate, coverlet stream error retried like CI), vulnerable packages (High/Critical fail). Records the staged diff SHA-256. |
| `commit --message-file <f>` | Local repo | Message rules (imperative, ≤ 72 chars, `AB#<id>`, no AI attribution, no credentials), human git identity, passing `verify` for the identical staged diff. |
| `set-state --ids --state Active --confirmed-by <n> [--reopen] [--type <t>]` | Azure DevOps | Only states in `AzureDevOps:AllowedStates`; only items of the expected type (default Bug); Resolved/Closed only with `--reopen`; JSON Patch with a revision test. |
| `push --confirmed-by <n>` | GitHub | Feature branch only, clean tree, at least one commit ahead; `git push -u origin <branch>`. |
| `pr --title --body-file --labels --confirmed-by <n> [--open]` | GitHub | Branch pushed and up to date, body mentions every `AB#<id>` in the commits, release labels match the changed components. Reports an existing PR for the pushed commit instead of creating another. With gh signed in: labels must exist, then `gh pr create --draft`. Without gh: creates nothing, saves a pre-filled link to `pr-create-url.txt` (`--open` opens it) and exits 3. |
| `find-pr [--sha <commit>]` | Work folder | Finds the PR whose head is the commit (default `HEAD`) with `git ls-remote origin refs/pull/*/head`, no gh needed, and records it in `pr.json`. Exit 3 when there is none yet. |
| `comment --id --file <md> --confirmed-by <n> [--again]` | Azure DevOps | Converts a small Markdown subset to encoded HTML; refuses credentials; skips an identical existing comment. |
| `hook pre-tool-use` | Nothing | Reads the hook event on stdin, prints one decision JSON. |

Exit codes: `0` done, `1` error, `2` refused by a rule, `3` waiting for a human action.

`--confirmed-by` names the person accountable for the run (the human who started it; `requestedBy` in
the agents). The tool prints it with the result and records it in `pr.json`; the agents have no
approval gates.

## Settings

Later sources win: `appsettings.json` → `appsettings.Local.json` → environment variables
`ADO_BUGFIX_PAT`, `ADO_BUGFIX_ORG`, `ADO_BUGFIX_PROJECT`, `ADO_BUGFIX_REPO_PATH`. Settings are read
from the project folder, so the PAT file is never copied to `bin/`. The placeholder `__ADO_PAT__`
counts as missing. Defaults: organisation `defragovuk`, project `DEFRA-LAI`, repository
`DEFRA/apha-cdc-apps`, base branch `main`, solution `CDC.slnx`, allowed state `Active`.

## Security model

- **PAT**: read only by the tool, sent only as Basic auth to `https://dev.azure.com/<org>/`, redacted
  from every message, never written to output, never copied to `bin/`. Scope: Work Items (Read & write).
- **Hook** (`HookPolicy.cs`): denies reading `appsettings.Local.json`, the PAT variable, environment
  dumps, git/gh credentials, direct Azure DevOps REST calls, force-push, `reset --hard`, `git clean -f`,
  branch deletion, `gh pr merge|ready`. Allows one AdoBugFix call by its build path
  (`dotnet "<…>\ado-bug-fix\tool\AdoBugFix\bin\Release\net10.0\AdoBugFix.dll" <command>`, from a terminal
  tool, nothing chained or expanded), because the agents run without approval gates and the tool
  enforces its own rules. Asks before `set-state --reopen`, raw `git push`, `gh pr|api` and any other
  command with `--confirmed-by`. The marker `ado-bug-fix-hook-selftest` is always denied, to prove the
  hook runs. Command `preToolUse` hooks fail closed on errors and open on timeouts; the wrapper never errors.
- **Outbound text** (commit message, PR body, comments) is scanned for the PAT, GitHub tokens, private
  keys, storage keys and password assignments before it leaves the machine.
- **Untrusted input**: bug text is labelled as data in every brief; attachments are saved, never run.

## Build and test

```powershell
cd .github/skills/ado-bug-fix/tool
dotnet build AdoBugFix.slnx -c Release
dotnet test AdoBugFix.slnx -c Release
```

## Standards

Subject to human review and AI transparency disclosure per the
[Defra AI Toolkit — Deliver with AI](https://digital.defra.gov.uk/ai-toolkit/deliver-with-ai).
Follows [Defra SDS — C# coding standards](https://defra.github.io/software-development-standards/standards/csharp_coding_standards/),
[Security standards](https://defra.github.io/software-development-standards/standards/security_standards/) and
[Git branching strategy](https://defra.github.io/software-development-standards/standards/git_branching_strategy/).
