# CLI Reference

All commands: `python .github/skills/performance-analysis/scripts/perf_analysis.py <command> --project <name> [options]`
(run from the agents repo root). `--by` is the operator name; it defaults to the project operator
(the reviewer defaults to `performance-reviewer`). Exit code 2 means a rule or validation failed; read the
message, fix and resubmit. Set `ANALYSIS_PROJECTS_ROOT` to change the default `<repo>\analysis-projects` location.
Project state: `<root>\<project>\performance\`.

| Command | Purpose |
|---|---|
| `init --by <name> [--codebase-path P ...] [--legacy-path P]` | Create the project folder |
| `set-context [--file intake.json] [--phase] [--codebase-path P] [--legacy-path P] [--scope-description T] [--journey J] [--general-scan] [--symptom T] [--data-volume "name=value\|note"] [--environment T] [--stack "name\|version\|pack1,pack2\|Detected"] [--add-evidence "Type\|name\|path\|note"] [--note T]` | Record intake. Flags append; lists inside `--file` replace stored lists. Rejects credentials and unknown packs; copies evidence files into `evidence/` after a secret scan |
| `save-callpath --file callpath.json` | Validate and save one journey's call path (replaces the same journey) |
| `add-findings --file findings.json [--update]` | Add findings (ids `F-NNN` assigned) or revise with `--update` and `id`. All-or-nothing validation; content changes reset the review |
| `review (--ids F-001,F-002 \| --all \| --journey "J") --status Approved\|ChangesRequested [--notes T] [--by performance-reviewer]` | Reviewer verdict. Approval needs a clean validation and an author different from the reviewer |
| `record-measurement --finding F-001 --metric T --unit U --before N [--after N] --source T --measured-on YYYY-MM-DD [--environment T] [--notes T]` | Attach developer-provided measured values; the only way a finding becomes `Measured`; resets its review |
| `retire (--ids F-001 \| --all) --reason T [--fixed]` | Mark findings Retired, or Fixed with `--fixed` (kept in history) |
| `validate [--ids F-001] [--json]` | Deterministic quality gate (exit 2 on errors) |
| `build-report [--no-excel]` | Build `reports/index.html`, `reports/findings.html`, `reports/performance-report.md` and the workbook; refuses on validation errors |
| `status [--json]` | Phase, stack, call paths, counts by impact/confidence/review, measurements, validation, report freshness, missing inputs |
| `next-step [--json]` | The next action, which agent does it, and the command |

## JSON inputs

Templates in `../assets/`: `intake.template.json`, `callpath.template.json`, `finding.template.json`,
`findings-batch.template.json`. Keys beginning with `_` (comments) are ignored. Put temporary JSON in
`<root>\<project>\performance\tmp\`.

## Intake JSON keys

`codebasePaths[]`, `legacyCodebasePath`, `scope{generalScan, journeys[], description}`, `symptoms[]`,
`dataVolumes[{name, value, note}]`, `environment`, `stackDetected[{name, version, packs[], confidence}]`,
`evidence[{type, name, path, note}]` (types: QueryPlan, IOStatistics, SlowQueryLog, ApplicationLog, Trace, AppInsights,
Profiler, LoadTest, DDL, Other), `notes[]`. Phases: Intake, StackDetection, CallPath, Analysis, Review, Report, Done.

## Typical flow

```
init -> set-context -> save-callpath -> add-findings -> validate -> review (reviewer) -> [revise: add-findings --update]
     -> build-report -> (developer measures) record-measurement -> retire --fixed -> build-report
```

`next-step` tells you where you are. `status` summarises.

## Validation messages you will see

`mechanism is vague`, `Excerpt is not verbatim from <file>`, `Unknown callPathHopId`, `Confidence 'Measured' requires a
measurement record`, `estimatedImpact.basis must reference a trigger or data volume`, `quotes '250' with a unit, which is not in
the provided volumes, evidence, code or measurements`, `Credential-like content detected`, `recommendation.before (code or SQL)
is required when effort is S or M`, `Duplicate of F-00N`. Fix the finding and resubmit the whole batch.
