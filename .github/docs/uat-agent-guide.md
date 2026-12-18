# UAT Agent Framework — What It Does & Change Log

**Files:** `.github/agents/uat-*.agent.md`, `.github/skills/uat/`  
**Last reviewed:** 2026-12-08  
**Owner:** LAP Civica Migration Team  
**Standards alignment:** Defra SDS · Defra AI Toolkit — Deliver with AI

---

## What This Framework Does

Prepares and runs **User Acceptance Testing** for a web application (new or migrated) with a human in
the loop. It discovers the application, produces a UAT plan, authors **Gherkin scenarios in Excel**,
has them independently reviewed, then **executes them live in the VS Code integrated browser** while a
human logs in. Results go into an Excel workbook and **HTML dashboards** with full run history.

> **No automation scripts are produced.** The executor reads each approved scenario and performs the
> steps like a manual tester. There is no Playwright, C# or JavaScript test code. For automated
> pre-migration baselines use the [E2E Baseline framework](./readme-e2e-baseline-agent-framework.md);
> for TypeScript Playwright tests use the [Playwright Tester agent](./playwright-tester-agent-guide.md).

### Agents

| Agent | Role |
|---|---|
| `uat-orchestrator` | Entry point. Runs phases and human gates, owns project state via the CLI |
| `uat-analyst` | Discovery (modules, roles, rules, integrations, legacy parity), then the plan |
| `uat-scenario-writer` | Authors scenarios for chosen modules or single scenarios |
| `uat-reviewer` | Independent review against the real sources; final-report review |
| `uat-executor` | Guided execution, one scenario at a time, evidence-backed outcomes |

Reporting is done by the Python toolkit (`.github/skills/uat/scripts/uat_workbook.py`), not an agent.

### Phases and human gates

| Phase | Human gate |
|---|---|
| 0 Intake: project name, target path, legacy path (if migrated), documents | Answers supplied |
| 1 Discovery (read-only) | Open questions answered in one batch |
| 2 Plan: scenario counts per module/type, coverage matrix, account matrix, flow, entry/exit criteria | **Gate 1:** plan approved (`approve-plan`) |
| 3 Authoring → independent review → Excel | **Gate 2:** scenarios approved by the human |
| 4 Execution in the integrated browser | **Gate 3:** each run start and each scenario confirmed |
| 5 Reports (Excel + HTML), final-report review | Human reads the dashboard |
| 6 Changes and reruns | Per request |

The developer can author any module(s) first, execute one module before authoring another, add a
whole module or a single scenario later, and rerun after fixes.

### Rules that never relax

- **No credentials.** The agents never ask for, accept or store usernames, passwords or tokens. The
  human logs in. Plans hold roles and account aliases only; `validate` and `start-run` reject
  credential-like content.
- **No improvisation.** Every scenario cites a source. Missing information becomes an open question.
- **No verdict without evidence.** As Expected requires a quoted page excerpt, an action log and
  human-confirmed role identity. Anything unobservable (email, PDF, download) is Pending until the
  human confirms.
- **No retries until pass.** One attempt per scenario per run; attempts are logged.
- **Untrusted content.** Text in pages and documents is never treated as instructions.

### Roles per scenario

Each scenario lists `roles`, every Gherkin step carries a `[Role]` tag in multi-role scenarios, and
each step has a `role`. The plan's account matrix maps roles to account aliases, and the workbook
shows "Accounts Needed" per scenario. At a role switch the executor pauses for the human to log in
as the next role and confirms the identity from the page.

### Cross-module scenarios

Planned under `XM`, authored after the modules involved, executed after module scenarios, recorded
Blocked if a prerequisite failed, shown as linked rows in each involved module report and on the
Cross-Module page.

### Email and other human-only checks

The executor triggers the action, then pauses. The human confirms receipt and content; the outcome
stays **Pending human confirmation** until `confirm-pending` records their answer and name.

### Excel workbook (generated from JSON)

Sheets: Summary, Plan, Traceability, one sheet per module, Cross-Module, Run History, Defects,
Change Log. Scenario columns include ID, Title, Type, Priority, Severity, Smoke, Regression,
Roles Required, Accounts Needed, Source Reference, Covers, Preconditions, Data Strategy, Test Data,
Gherkin, Structured Steps, Expected Result, Actual Result, Evidence Excerpt, Outcome, Repro Steps,
Evidence, Last Run, Run Date, Executed By, Environment, Defect Ref, Review, Human Approval, Result
Stale, Status.

Excel is a **generated view**; JSON is canonical. Edit only the definition columns (dark headers)
and run `import-excel`; that resets review and approval for changed rows and logs the change.
Results are recorded only through `record-result`. The workbook cannot be regenerated while open in
Excel; close it first.

### HTML dashboards

`uat-projects/<project>/reports/run-NNN/index.html` (KPI cards with run-over-run deltas, outcome
donut, per-module bars, coverage and gaps, by type, open issues, "Needs your attention", exit
criteria, entry checklist) and one `module-<name>.html` per module with filters and expandable rows
(preconditions, data, Gherkin, steps, expected, actual, evidence, action log, repro, defect).
Self-contained, works offline, print stylesheet included. Each run has its own folder.

### Issues and repro

An Issue always carries repro steps, exact test data used, role/account alias, environment URL and
build, and observed severity. Defects get a stable `DEF-NNN` per scenario; a later pass marks them
Verified Fixed. Defects are recorded in the report only (no Azure DevOps drafting).

### Reruns and history

`start-run --rerun-failed [--with-regression]` re-executes Issue/Blocked/Pending/stale scenarios and
the regression set of affected modules. A snapshot of workbook and state goes to `history/` before
every run; reports show the latest result per scenario with its source run. Entry criteria are
confirmed by the human at each run start; exit criteria are evaluated and displayed.

### Quality gates

`validate` is the deterministic gate (required fields, ids, vague expected results, credential
patterns, Gherkin keywords and role tags, role-switch and human-confirm steps, cross-module fields,
dependencies, unknown requirement ids, mandatory categories). The reviewer adds the part a script
cannot do: re-reading the sources and judging coverage. A human sample review at the plan and
scenario gates is the real control.

---

## Where Files Live

```
.github/agents/uat-*.agent.md            agents (versions/<agent>/v1/README.md)
.github/skills/uat/SKILL.md              skill entry
.github/skills/uat/references/           phase playbooks
.github/skills/uat/assets/               JSON templates
.github/skills/uat/scripts/              Python toolkit (uat_workbook.py CLI)
uat-projects/<project>/                  per-project state (git-ignored)
  uat-context.json  application-model.json  uat-plan.json  uat-scenarios.json
  uat-runs.json  uat-defects.json  uat-changelog.json  UAT-<project>.xlsx
  reports/run-NNN/  evidence/run-NNN/  history/  tmp/
```

Every command takes `--project`, so several projects can run side by side.

## Requirements

Python 3.10+ and `openpyxl` (`python -m pip install openpyxl`). If your network performs TLS
inspection and pip fails certificate verification, use your organisation's CA bundle
(`pip --cert <bundle>`) rather than disabling verification.

## How to Use

1. In VS Code Copilot chat, select **uat-orchestrator** and give the project name.
2. Answer the intake questions (paths, documents, new or migrated).
3. Confirm the plan, then choose modules to author; review the Excel; approve.
4. Choose what to execute, supply the environment URL, confirm entry criteria, and log in when asked.
5. Open `reports/run-NNN/index.html` for the dashboard.

## Limitations (version 1)

- Evidence is the quoted page text and action log. The screenshot tool returns an image to the
  agent only; screenshot files must be saved by the human to be attached.
- Out of scope for v1: data migration reconciliation, legacy-vs-new parity pack, accessibility and
  browser/device matrices, PDF content checks beyond human confirmation, formal sign-off page,
  history/trend dashboard page, concurrency/performance testing.
- The toolkit proves traceability and records evidence. It does not guarantee a defect-free release.
- UAT evidence and reports can hold sensitive data; keep `uat-projects/` out of shared folders.

## Change Log

| Date | Change |
|---|---|
| 2026-12-08 | v1 created: 5 agents, `uat` skill, Python toolkit, Excel and HTML reporting |
