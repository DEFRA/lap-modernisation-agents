# Choosing the implementing agent

Read the story (title, description, acceptance criteria, linked items) and the affected code
(`Explore`). Split the work into parts and choose one agent per part from the table below, matching
the work to the agent's own description. Order the parts so each builds on the previous one: data,
then backend/API, then UI, then pipeline/infrastructure. When two agents fit, choose the one whose
description names the part's technology most specifically. Record the choice and the reason in the
plan's Acceptance section and the PR; there is no approval gate for routing.

| The part of the story is mainly… | Agent | Typical signals | Inputs to give it |
|---|---|---|---|
| A new or changed UI page, form, component or page content | `gds-ui` | page, screen, form, button, link, content, GOV.UK, accessibility | Page or route, the GOV.UK component or pattern, the data it shows (from the backend part) |
| Backend functionality in the .NET 10 code: endpoint, service, business rule, validation, query, data access | `dotnet-code-refactor-v2` (change mode) | API, endpoint, service, calculate, save, validate, rule, repository, query | Mode `change`, solution `CDC.slnx`, the plan part |
| Upgrading .NET, the target framework, project format or NuGet packages | `dotnet-framework-upgrade` | upgrade to .NET, target framework, package upgrade | `solutionFolder`, `sourceFramework`, `targetFramework`, `reportOutputFolder` = `<work>\agent-output\dotnet-framework-upgrade` |
| A Windows Service moving to AWS Lambda | `windows-service-to-lambda` | Windows Service, scheduled job, Lambda | `solutionFolder`, `sourceFramework`, `iacToolchain`, `lambdaRuntime`, `awsRegion` (optional `secretsBackend`, `vpcEnabled`, `dlqRetentionDays`); where the handlers, IaC and tests go in the repository; `reportOutputFolder` = `<work>\agent-output\windows-service-to-lambda` |
| WCF or ASMX services replaced with REST or in-process calls | `service-modernisation-wcf-asmx-to-rest` | WCF, ASMX, SOAP, web service | The services in scope (see its Inputs and Outputs section) |
| One programmatic PDF report converted to a Razor view | `pdf-report-converter` | report, PDF, TallPDF, print | The report class name; one report per run |
| A Crystal Reports `.rpt` report | `pdf-report-modernizer` | Crystal, .rpt | The report file |
| Sign-in with Entra ID | `Identity Migration — OIDC Sub-Agent (Modern .NET)` or `Identity Migration — SAML Sub-Agent (Modern .NET)` | sign in, Entra, SSO, roles | Scenario (for example `WindowsAuthToOIDC`), app registration placeholders only |
| Sending email through Microsoft Graph | `GraphAPI Send Mail Agent` | email, notification, Graph | Sender and recipient roles; never client secrets |
| SQL Server schema, stored procedures or data | `Database Migration Agent - SQL Server` | table, column, stored procedure, migration script | Connection details are entered by the human, never through chat |
| A CI/CD pipeline or GitHub Actions workflow | `DevOps Pipeline Modernizer` | pipeline, workflow, deploy, GitHub Actions | The workflow files in scope (it has no terminal; `verify` runs the checks) |
| Tests only (coverage, test automation) | `dotnet-test-automation-and-quality-agent` | tests, coverage, test automation | The code under test |
| Unclear, or none of the above | Escalate to the human (rule B6) | | Do not guess |

Examples: "Show the profile history on a new page" is two parts, backend (`dotnet-code-refactor-v2`,
the query and handler data) then UI (`gds-ui`, the page). "Move the nightly import service to Lambda"
is one part (`windows-service-to-lambda`). "Merge the build and publish workflows" is one part
(`DevOps Pipeline Modernizer`).

## Supporting agents

- `Explore`: read-only code search for the impact analysis (Step 4).
- `security-code`: run on the changed files when a part touches authentication, authorisation, input
  handling or secrets. It reports; it does not change code.

## Agents not used for implementation

- Orchestrators that start their own subagents (`pdf-migration-orchestrator`, the Identity Migration
  Orchestrator, `e2e-baseline-orchestrator`, `uat-orchestrator`, `business-rules-orchestrator`,
  `performance-analyst`). A subagent cannot start further subagents unless
  `chat.subagents.allowInvocationsFromSubagents` is on, so call their sub-agents directly, as the
  table does for identity and PDF work.
- Read-only analysts (`performance-reviewer`, `business-rules-*`, `uat-*`): they produce reports, not
  code. Suggest them to the human as follow-ups when useful.
- `SSIS to ADF Migration Agent`: apha-cdc-apps has no SSIS packages.

## Rules for every implementing agent (they go into the prompt)

1. Work on the current branch only: no branches, staging, commits, pushes or PRs, and no delivery
   scripts of its own.
2. Change only the files of the accepted plan part. Code, IaC and tests that are deliverables go to the
   repository paths agreed in the plan. Reports, inventories and logs go to
   `<work>\agent-output\<agent>\`, never into the repository.
3. Tests travel with the change. Never weaken, skip, delete or edit an existing test.
4. No new packages unless the plan lists them. No credentials in prompts, code or output.
5. Its own instructions may ask for inputs: the prompt gives them. If something is still missing, it
   lists a question in its reply instead of guessing.
6. The reply must contain the requested report. An empty reply is a failure.
