# Report Guide

`build-report` generates everything from the JSON. Output is under
`<ANALYSIS_ROOT>/<project>/business-rules/`:

```
reports/index.html                    overview dashboard
reports/rules.html                    filterable, searchable table of all rules
reports/journey-<slug>.html           one page per journey
reports/journey-unassigned.html       only if some rules are not linked to a journey
reports/business-rules-<project>.md   Markdown copy (with Mermaid blocks)
BusinessRules-<project>.xlsx          Excel workbook
```

The report is self-contained (inline CSS/JS/SVG, no external resources), works offline, has a print
stylesheet, and escapes all application text. Re-running replaces the previous HTML; the report version
number increases each time and the change log records the build.

## index.html

Header (project, report version, date, who built it, operator) and view toggle. Then: honest-limits
banner; draft-status banner while rules are unreviewed; KPI cards (journeys, rules, independently
reviewed %, SME-confirmed %, findings, open questions); counts for the ten categories; journey table
with completeness; **category coverage matrix** (10 categories x modules, with explicit
"none found - confirm" cells so absences are visible); by-layer and by-strength panels; **hidden rules**
(DB-only) and **UI-only** panels; **conflicts** panel; **legacy parity** panel (only when a legacy path is
recorded); coverage ledger summary with skipped/not-applicable/pending items and reasons; reviewer
coverage verdicts; open questions; scope.

## Journey pages

Step-by-step journey as an inline SVG swimlane (one lane per actor, steps left to right, loop-backs
dashed) with a coloured badge per category and count under each step. Below, each step lists its rules as
expandable cards. A workflow state diagram (SVG) and a transition table appear when WORKFLOW rules with
`statusTransition` belong to the journey. Mermaid source blocks (collapsed plain text) are provided for
the journey flow and the workflow, for teams that prefer Mermaid.

## Business view and Technical view

A toggle in the header switches every page (the choice is remembered in the browser):

| | Business view | Technical view |
|---|---|---|
| Shows | Title, one-line plain summary, roles, impact, parity, open questions, review and SME status | Exact statement, formula, thresholds/constants, exact messages, enforcement layer and strength, source `path::symbol:lines`, excerpts, conflicts |

Printing shows everything.

## Honest status

Unreviewed rules show an "Unreviewed" badge; reviewer-approved rules "Reviewer approved"; rules needing
changes "Changes requested"; SME states "SME confirmed", "SME disputed" or "Not SME-confirmed". Colour
is never the only signal: every status also has text. The report must never be described as complete.

## Excel sheets

Summary, Category Matrix, Journeys, Rules (all columns), Hidden & Conflicts, Parity, Coverage Ledger,
Open Questions, Change Log. The workbook is a read-only view; cell text is stored as text so values
starting with `=` are never executed. Close the workbook in Excel before rebuilding.

## Feeding UAT

`export-uat-requirements --project <p> [--module M] [--journey J] [--out file]` writes a JSON array of
`{id, category, module, text, sourceRef}` (plus `ruleCategory` and `impact`) for **Approved** rules only
(unreviewed, changes-requested, retired and SME-disputed rules are excluded). `category` is
`BusinessRule` to match `.github/skills/uat/assets/plan.template.json`; `text` is the technical statement;
`sourceRef` is `path::symbol:lines` of the authoritative enforcement. Give the file to `uat-analyst`
to merge into the plan's `requirements` (map module names to the UAT module names). Default output:
`<project>/tmp/uat-requirements.json`.

## Presenting results

State: the paths; counts (journeys, rules, by category); reviewed and SME-confirmed percentages;
findings (hidden, UI-only, conflicts); parity gaps; ledger skipped items; open questions; and the
honest limits. Offer next steps: SME workshop to confirm rules, more journeys, UAT export.
