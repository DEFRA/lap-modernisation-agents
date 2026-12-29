# ado-bug-fix-orchestrator v1

- Version: v1
- Source entry point: .github/agents/ado-bug-fix-orchestrator.agent.md
- Skill: .github/skills/ado-bug-fix/
- Ownership: LAP Civica Migration Team
- Status: New agent
- Strategy: See .github/docs/agent-versioning-strategy.md

## Scope and behaviour

Input: Azure DevOps bug ids and a feature branch name. Reads the bugs from `defragovuk/DEFRA-LAI`,
creates the branch from the latest `origin/main` of `DEFRA/apha-cdc-apps`, sets the bugs Active,
delegates root cause analysis, planning and implementation (with unit and integration tests) to
`dotnet-code-refactor-v2` in change mode, verifies and commits each fix separately, pushes, opens one
draft PR and posts the description, root cause analysis and fix details to each bug's discussion.

Human gates: start work (branch and Active state), plan approval, publish (push and draft PR), bug
comments. An agent-scoped `preToolUse` hook asks before remote changes and denies credential access and
destructive git operations.

## Dependencies

- `dotnet-code-refactor-v2` (unchanged; used without its Python delivery scripts).
- .NET 10 SDK and git. GitHub CLI (`gh`) to open the draft PR directly; without it the human opens it
  from a pre-filled link and the tool finds it with `find-pr`.
- An Azure DevOps PAT with Work Items (Read & write), stored by the human in the git-ignored
  `appsettings.Local.json` (or `ADO_BUGFIX_PAT`).

## Not in v1

- Playwright legacy-versus-modern parity tests for the fixes (planned as a separate step).
- Work item types other than Bug; states other than Active.
- Azure DevOps Repos or other GitHub repositories (settings exist, but only apha-cdc-apps is tested).

## Deprecation

None.
