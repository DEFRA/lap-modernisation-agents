# Reporting, Reruns and Changes

## Outputs per run

- `UAT-<project>.xlsx`: Summary, Plan (modules, accounts, flow, entry/exit criteria, open
  questions), Traceability, one sheet per module, Cross-Module, Run History, Defects, Change Log.
  Generated from JSON by `build-excel` (also by `close-run`, `build-report`, `import-excel`).
  Grey headers are generated columns; blue headers are definition columns that may be edited and
  re-imported.
- `reports/run-NNN/index.html`: overall dashboard (KPIs with run-over-run deltas, outcome donut,
  per-module bars, coverage and gaps, by type, open issues, "Needs your attention", exit criteria,
  entry checklist).
- `reports/run-NNN/module-<name>.html`: filterable scenario table with expandable rows
  (preconditions, data, Gherkin, steps, expected, actual, evidence excerpt, action log, repro
  steps, evidence, defect, confirmations). Cross-module scenarios appear as linked rows in each
  module involved and on `module-cross-module.html`.
- Reports show the **latest result per scenario as of that run** (carry-forward), with the run it
  came from. Earlier run folders are never overwritten.

## Outcomes

As Expected, Issue, Blocked, Not Run, Pending human confirmation. Issues always carry repro steps,
test data used, role/account alias, environment and build. Defects get a stable `DEF-NNN` per
scenario; repeated failures add occurrences; a later As Expected marks it Verified Fixed.

## Rerun after a fix

1. Developer states what was fixed. Optionally update the environment URL/build.
2. `start-run --rerun-failed [--with-regression]` selects Issue/Blocked/Pending/stale scenarios
   (plus regression-flagged scenarios of the affected modules). Or choose `--modules`/`--ids`.
3. A snapshot of workbook and JSON is saved in `history/` before the run starts.
4. Execute as normal. History and deltas appear in the dashboard and the Run History sheet.

## Adding or changing scenarios later

- New module: add it to the plan (`save-plan`, which resets plan approval), re-approve, then author.
- New scenario in a module: `add-scenarios` with no id.
- Edit: `add-scenarios --update` with the id, or edit definition columns in Excel and run
  `import-excel`. Both reset reviewer and human approval and mark prior results stale.
- Remove: `retire --ids --reason`.
- Every change is in the Change Log with who, when and what.

## Sign-off

Whoever runs the UAT is the sign-off. Their name is recorded by `approve-plan`, `approve-scenarios`
and `start-run`. Exit criteria are evaluated and shown, not enforced.

## Final report review

Before presenting a final report, the reviewer checks it (see `review-checklist.md`).
