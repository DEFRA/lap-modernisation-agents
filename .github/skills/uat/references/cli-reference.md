# CLI Reference

All commands: `python .github/skills/uat/scripts/uat_workbook.py <command> --project <name> [options]`
(run from the agents repo root). `--by` is the operator name; it defaults to the project operator.
Exit code 2 means a rule or validation failed; read the message, fix and resubmit.
Set `UAT_PROJECTS_ROOT` to change the default `<repo>\uat-projects` location.

| Command | Purpose |
|---|---|
| `init --by <name> [--target-path --legacy-path]` | Create `uat-projects/<project>/` |
| `set-context [--phase --target-path --legacy-path --add-document --note]` | Update intake data |
| `save-plan --file plan.json` | Validate and save the plan (resets approval if changed) |
| `approve-plan --by <name>` | Human approval of the plan |
| `add-scenarios --file scenarios.json [--update]` | Add/update scenarios; assigns ids; all-or-nothing validation |
| `retire --ids A,B --reason "..."` | Retire scenarios (kept in history) |
| `validate [--module M] [--ids A,B] [--for-execution]` | Deterministic quality gate |
| `review (--ids \| --module \| --all) --status Approved\|ChangesRequested [--notes] [--by uat-reviewer]` | Reviewer verdict |
| `approve-scenarios (--ids \| --module \| --all) --by <name>` | Human approval (needs reviewer approval first) |
| `build-excel` | Generate the workbook (fails if it is open in Excel) |
| `import-excel --by <name>` | Import edits to definition columns; resets approvals for changed rows |
| `start-run --env-url URL [--build V] [--modules A,B] [--ids ..] [--all] [--smoke] [--rerun-failed] [--with-regression] [--include-cross-module] --entry-confirmed` | Open a run; snapshots state to `history/` |
| `next --run N [--role R] [--limit n] [--json]` | Remaining scenarios of the run, ordered, with accounts and unmet dependencies |
| `record-result --run N --file result.json` | Record a result; evidence rules enforced |
| `confirm-pending --file confirm.json` | Resolve a Pending human confirmation |
| `close-run --run N` | Close; regenerate workbook and dashboards; print exit criteria |
| `build-report [--run N]` | Rebuild dashboards and workbook |
| `status` | Project summary, open run, pending items, open defects |

Temporary JSON files for `add-scenarios`, `record-result` and `confirm-pending` go in
`uat-projects/<project>/tmp/` (git-ignored with the project). Templates are in `../assets/`.
