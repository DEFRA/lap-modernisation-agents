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

No approval gates: the agent asks a human only for security decisions, repeated failures (three attempts
or no progress) and work outside the bugs' requirements (escalation rules S1-S5, L1-L2 and B1-B5 in the
agent file). An agent-scoped `preToolUse` hook denies credential access and destructive git operations,
lets single AdoBugFix tool calls run without a prompt, and asks before reopening a closed work item or
any raw push or gh call.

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

## Change log

- 2026-12-29 (before release): the four approval gates (start work, plan, publish, bug comments) were
  replaced by escalation rules; intake no longer asks for an approver (`requestedBy` defaults to the git
  user name); the hook allows the tool's own commands.
