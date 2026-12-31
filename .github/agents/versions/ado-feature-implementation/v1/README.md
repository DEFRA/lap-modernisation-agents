# ado-feature-implementation v1

- Version: v1
- Source entry point: .github/agents/ado-feature-implementation.agent.md
- Skill: .github/skills/ado-feature-implementation/ (tool, settings and hook shared with .github/skills/ado-bug-fix/)
- Ownership: LAP Civica Migration Team
- Status: New agent
- Strategy: See .github/docs/agent-versioning-strategy.md

## Scope and behaviour

Input: Azure DevOps user story ids and a feature branch name. Same workflow as
`ado-bug-fix-orchestrator` (read, Active state, branch from the latest `origin/main`, verify, one
commit per item, draft PR, discussion comment, no approval gates and the same escalation rules), with
these differences:

- Extra escalation rule B6: no agent fits a part, or the chosen agent needs inputs the story and the
  code do not give. When two agents fit, the more specific one is chosen and the reason recorded.
- Each story is analysed (acceptance criteria and affected code) and split into parts; each part is
  routed to the matching specialist agent by its description (`references/agent-routing.md`):
  `gds-ui` for UI, `dotnet-code-refactor-v2` (change mode) for backend functionality,
  `dotnet-framework-upgrade` only for .NET version upgrades, `windows-service-to-lambda`,
  `service-modernisation-wcf-asmx-to-rest`, PDF, identity, Graph mail, database and pipeline agents.
- Parts of one story run one after another (data, backend, UI, pipeline); the story gets one commit.
- Every acceptance criterion is traced to a change and a test, or reported as not done.
- Default release increment `minor`; the PR is ticked as New feature; the story comment lists the
  functionality implemented and important details.

## Dependencies

- The AdoBugFix tool (`--type "User Story"` for `check`, `fetch`, `set-state`), PAT file and hook from
  `.github/skills/ado-bug-fix/`.
- The specialist agents listed in the routing guide; nested orchestrators are not used.
- .NET 10 SDK and git. GitHub CLI (`gh`) to open the draft PR directly; without it the human opens it
  from a pre-filled link and the tool finds it with `find-pr`.

## Not in v1

- Playwright legacy-versus-modern parity tests for the stories.
- Work item types other than User Story (and Feature, for context only); states other than Active.
- Parallel parts: parts always run one after another.

## Deprecation

None.

## Change log

- 2026-12-29 (before release): the four approval gates (start work, routing and plan, publish, story
  comments) were replaced by escalation rules; intake no longer asks for an approver (`requestedBy`
  defaults to the git user name).
