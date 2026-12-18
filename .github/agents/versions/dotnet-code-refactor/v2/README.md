# dotnet-code-refactor v2

- Version: v2
- Source entry point: .github/agents/dotnet-code-refactor-v2.agent.md
- Skill: .github/skills/dotnet-code-refactor-v2/
- Ownership: LAP Civica Migration Team
- Status: Enhancement of v1 (v1 is unchanged and remains available)
- Strategy: See .github/docs/agent-versioning-strategy.md
- Previous version: ../v1/README.md (entry point .github/agents/dotnet-code-refactor.agent.md)

## Scope and behaviour

Two modes: `refactor` (behaviour-preserving cleanup of migrated .NET 10 code, as v1) and `change`
(targeted feature/fix with tests). Both go through: repo-convention grounding, human-approved plan,
engineering/performance/security guardrails, a local quality gate with verifiable evidence, security
and performance review, branch, imperative commit without AI trailer (`-n` only after the gate),
and a draft PR using the repo's template and release labels.

## Differences from v1

| Area | v1 | v2 |
|---|---|---|
| Scope | Refactor of migrated code only | Refactor and targeted change |
| Planning | None (runs the skills in order) | Plan approved before any edit |
| Conventions | BSE-style assumptions | Reads the repo's instructions, analyzers, Sonar config, Husky, PR template, workflows |
| Quality | Zero build errors | Sonar-aligned gate: 90% new-code coverage, <= 3% duplication, analyzers, vulnerable packages, secrets, pattern checks |
| Performance | Not considered | Guardrails while coding and PR evidence |
| Security | Safety guardrails only | OWASP-mapped review plus `security-code` fast-check |
| Delivery | "Feature branch" stated, not performed | Branch, commit, draft PR, release labels via tested scripts |
| Evaluation | None | `evals/dotnet-code-refactor/` |

## Migration guidance (v1 to v2)

- Prerequisites are unchanged: run `dotnet-framework-upgrade` first.
- For the same cleanup, invoke v2 in `refactor` mode; the v1 skills are reused as-is.
- v1 wrote the HTML conversion report to `docs/code-refactor/`; v2 refactor mode still does.
- Repos need a PR template and (for releases) labels of the form `release:<component>:<level>`; v2
  reads them and never invents them. Optional repo override of gate thresholds: `.github/quality-gate.json`.
- Python 3.10+ and `gh` are required for the delivery steps.

## Deprecation

None. v1 remains supported for critical fixes only.
