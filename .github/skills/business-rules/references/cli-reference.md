# CLI Reference

All commands: `python .github/skills/business-rules/scripts/business_rules.py <command> --project <name> [options]`
(run from the agents repo root). `--by` is the operator name; it defaults to the project operator.
Exit code 2 means a rule or validation failed; read the message, fix and resubmit.
Set `ANALYSIS_PROJECTS_ROOT` to change the default `<repo>\analysis-projects` location. Project files live in
`<ANALYSIS_ROOT>\<project>\business-rules\`.

| Command | Purpose |
|---|---|
| `init --by <name> [--target-path P ...] [--legacy-path P] [--stack a,b]` | Create the project folder |
| `set-context [--phase --target-path P ... --legacy-path --stack --journeys-of-interest --add-document D --add-module "Name=CODE" --note]` | Update intake data. Phases: Intake, Discovery, Journeys, Extraction, Review, Report, Complete |
| `save-journeys --file journeys.json [--replace]` | Validate and upsert journeys (by id or name); keeps step rule links; registers modules |
| `add-rules --file rules.json [--update]` | Add/update rules. All-or-nothing validation, ids assigned, `--update` bumps revision and resets review/SME confirmation |
| `record-ledger (--file ledger.json \| --area A --kind K --path P --status S [--reason R])` | Upsert coverage ledger entries. Kinds: file, class, procedure, page, table. Status: Examined, Skipped, NotApplicable, Pending (Skipped/NotApplicable need a reason) |
| `add-question --text T [--module M] [--rule R-..]` / `resolve-question --id Q-001 --answer A` | Project-level open questions |
| `review (--ids \| --module \| --journey \| --all) --status Approved\|ChangesRequested [--notes] [--source-verified] [--by business-rules-reviewer]` | Reviewer verdict. Approved needs `--source-verified` and zero mechanical errors; ChangesRequested needs `--notes` |
| `review-coverage --scope <module\|ALL> --status Approved\|ChangesRequested [--sample "..."] [--notes]` | Reviewer verdict on ledger and journey completeness. Approved is refused while ledger items are Pending or steps have neither rules nor a note |
| `confirm (--ids \| --module \| --journey \| --all) --by <human name> --note "..." [--status Confirmed\|Disputed]` | Human SME confirmation. Agent names are refused; note required; refused on ChangesRequested rules |
| `retire --ids A,B --reason "..."` | Retire rules (kept in JSON and change log, excluded from counts and exports) |
| `validate [--module M] [--ids A,B] [--journey J] [--json]` | Deterministic quality gate (exit 2 on errors) |
| `build-report` | Validate, then write HTML, Excel and Markdown; refuses on validation errors |
| `export-uat-requirements [--out file] [--module M] [--journey J]` | JSON array of Approved, non-disputed rules for the UAT plan |
| `status [--json]` | Counts, review/SME percentages, findings, ledger, validation, units remaining |
| `next-unit [--limit n] [--json]` | What remains: extract (journey steps without rules), ledger-pending, rework, review (with sample size), coverage-review, sme-confirmation |

## Input files

Temporary JSON files go in `<project>\tmp\`. Templates are in `../assets/`.

- Journeys: `{"journeys": [ {name, description, evidence[], steps[ {id?, name, actor, module, page?, next?[], noRulesNote?} ]} ]}`
- Rules: `{"rules": [ {category, module, title, statement, plainSummary, enforcement[...], journeySteps[], ...} ]}`
  (`ref` gives a batch-local alias for `relatedRuleIds: ["ref:alias"]`; `moduleCode` optionally sets a new module's code)
- Ledger: `{"entries": [ {area, kind, path, status, reason?} ]}`

`--update` merges the supplied keys into the existing rule: send only `id` plus the fields that change.
