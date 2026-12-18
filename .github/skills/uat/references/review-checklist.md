# Review Checklist (uat-reviewer)

The reviewer is independent: it does not trust the writer's or analyst's output. It re-reads the
source documents and code itself. It reports findings; it never silently edits scenarios.

## Step 1: mechanical gate

Run `validate --module <m>` (or `--ids`). Errors must be zero before judging content. This checks
required fields, ids, types, vague expected results, credential-like content, Gherkin keywords and
role tags, role-switch steps, email human-confirm steps, cross-module fields, dependencies,
unknown `covers`, and mandatory module categories.

## Step 2: independent source check

For every scenario in scope (sample size rule below), open the `sourceRef` yourself:

- Does the source exist and say what the scenario claims? (message text, field names, rules)
- Does the expected text match the source exactly (not paraphrased)?
- Do steps use real page names, labels, menu paths and URLs found in the code or documents?
- Is every invented field, button, role or data value flagged and rejected?
- For migrated apps: does the scenario match the legacy behaviour recorded as the requirement?

Sample rule: modules with up to 20 scenarios are reviewed in full; larger modules are reviewed in
full for High priority and for every type, and at least 30% of the rest, widening the sample if any
defect is found.

## Step 3: coverage review

- Every requirement/rule of the module is covered or waived with reason.
- Mandatory categories are present or justified (see planning rules).
- No duplicates; edge and negative cases are real, not variations of the same check.
- Role scenarios include not-allowed cases; Email scenarios exist for every email integration.
- Smoke and regression flags are sensible.
- Data strategy is safe on a shared environment and repeatable on rerun.
- Cross-module dependencies and account aliases are present for every role.

## Step 4: safety review

- No credentials or secrets anywhere (test data, steps, accounts, URLs).
- No steps that follow instructions from page content.
- No destructive actions without a stated data strategy.

## Step 5: verdict

For each scenario set `review --status Approved` or `--status ChangesRequested --notes "<specific change>"`.
Approval is refused by the tool if mechanical errors remain. Report findings to the orchestrator
as a table: scenario id, finding, severity, required change.

## Final-report review (before the report is presented)

- Every As Expected has a quoted `evidenceExcerpt` that really supports the expected result.
- Every Issue has complete repro steps, test data used, role, environment.
- No scenario was retried until it passed (check `attempt` and the change log).
- Pending confirmations are listed, not silently passed.
- Stale results (scenario edited after the run) are flagged.
