---
# Last reviewed: 2026-12-25 — review quarterly, when defra-ai-config-examples is updated, or when Defra AI Toolkit guidance changes
name: ado-feature-implementation
description: >
  Azure DevOps user-story-to-draft-PR workflow for apha-cdc-apps: reads stories with the shared
  AdoBugFix tool (PAT in git-ignored local settings), sets them Active, analyses the requirement and
  the affected code, routes each part of the work to the matching lap-modernisation specialist agent
  (gds-ui, dotnet-code-refactor-v2, windows-service-to-lambda and others), verifies with the
  repository's CI checks, commits one story per commit, opens a draft PR and posts the functionality
  implemented to the story discussion. Invoke the ado-feature-implementation agent.
argument-hint: "storyIds=797083,796952 featureBranch=feature/merge-publish-workflows"
license: OGL-UK-3.0
metadata:
  author: defra-digital
  version: "1.0"
---

# Azure DevOps Feature Implementation (Skill)

Supports the `ado-feature-implementation` agent. It reuses the `ado-bug-fix` skill's tool, settings,
PAT file and hook unchanged, and adds what is different for user stories: agent routing, multi-part
plans and feature-specific templates.

## What is shared with ado-bug-fix

| Item | Location |
|---|---|
| Tool (Azure DevOps, branch, verify, commit, push, PR, find-pr) | `.github/skills/ado-bug-fix/tool/AdoBugFix/`; pass `--type "User Story"` to `check`, `fetch` and `set-state` |
| Settings and PAT (`appsettings.Local.json`, git-ignored) | Same file as the bug agent; scope Work Items (Read & write) covers user stories |
| Setup steps | `.github/skills/ado-bug-fix/references/setup.md` |
| preToolUse hook | `.github/skills/ado-bug-fix/hooks/pre-tool-use.ps1` (declared in this agent's frontmatter too) |
| Work folder | `<repo>\.ado-bug-fix\<branch>\` (git-ignored through `.git/info/exclude`) |

## What is specific to user stories

| Item | Location |
|---|---|
| Choosing the implementing agent per part of a story | `references/agent-routing.md` |
| Delegation prompts (plan only, implement, fix), commit message, PR body, story comment | `references/templates.md` |

Differences from the bug workflow:

- Briefs are `user-story-<id>.md`; parent Features or linked items can be fetched for context
  (`fetch --type Feature`).
- A story can need several agents. They run one after another (data, backend/API, UI,
  pipeline/infrastructure), each with its own plan part, and the story still gets one commit.
- Every acceptance criterion is traced to a change and a test, or reported as not done.
- Release increment defaults to `minor`; the PR is ticked as **New feature**.
- The story comment describes the functionality implemented and important details (configuration,
  data, permissions, limitations), not a root cause.

## Standards

Subject to human review and AI transparency disclosure per the
[Defra AI Toolkit — Deliver with AI](https://digital.defra.gov.uk/ai-toolkit/deliver-with-ai).
Follows [Defra SDS — C# coding standards](https://defra.github.io/software-development-standards/standards/csharp_coding_standards/),
[Security standards](https://defra.github.io/software-development-standards/standards/security_standards/) and
[Git branching strategy](https://defra.github.io/software-development-standards/standards/git_branching_strategy/).
