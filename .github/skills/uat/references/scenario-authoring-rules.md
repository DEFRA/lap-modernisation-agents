# Scenario Authoring Rules

Authoring means writing test cases (Gherkin plus structured steps) into JSON that is saved with
`add-scenarios` and shown in Excel. **No automation code is produced.** The executor will perform
the steps live in the integrated browser with no saved selectors, so the scenario must be precise.

## Required fields (the `validate` command enforces these)

| Field | Rule |
|---|---|
| `id` | Omit for new scenarios; the tool assigns `<MODULE CODE>-NNN` (`XM-NNN` cross-module) |
| `module` | Exact plan module name; cross-module uses `Cross-Module` |
| `title` | Short, specific |
| `type` | Positive, Negative, Edge, Role, Validation, Workflow, Email, Report, CrossModule |
| `priority` / `severity` | High/Medium/Low and Blocker/Major/Minor/Cosmetic (severity = impact if it fails) |
| `smoke` / `regression` | Booleans; smoke = few critical fast checks run first |
| `roles` | Every role used. The per-role account alias comes from the plan account matrix |
| `sourceRef` | Where the behaviour is defined (HLD section, code location, legacy page, user doc) |
| `covers` | Requirement/rule ids from the plan (traceability). Unknown ids are rejected |
| `preconditions` | State needed before the scenario; who/what must exist |
| `dataStrategy` | What data is created or consumed, uniqueness (suffix/timestamp), cleanup or reset notes |
| `testData` | Exact literal values. Never credentials |
| `gherkin` | Feature-style Given/When/Then with a `[Role]` tag on every step of a multi-role scenario |
| `steps` | Structured steps (below) |
| `expected` | Exact, observable results |
| `dependsOn` | Scenario ids that must have passed first (optional) |
| `requiresHumanConfirmation` | `true` for Email (and anything the agent cannot observe) |

## Gherkin

```
Scenario: Approver is notified when a request is submitted
  Given [Submitter] is on the 'New request' page
  When [Submitter] submits a request titled 'UAT Email 001'
  Then [Approver] receives an email with subject 'New request awaiting approval'
```

- Login is not a scenario step. Use "is logged in" in preconditions; the human logs in.
- Single-role scenarios may omit the tag. Multi-role scenarios must tag every step.
- Use the real labels, button text, URLs and messages from the application.

## Structured steps

Each step: `n` (1..), `kind`, `role`, `action`, `target`, `value`, `expected`, and `module` for
cross-module steps.

- `navigate`: open a page or menu path (`target` = menu path or URL path).
- `action`: click/type/select/upload (`target` = the visible label; `value` = literal data).
- `verify`: observe and compare (`expected` is mandatory and concrete).
- `human-confirm`: ask the human to check something the agent cannot see (email, PDF, download).
- `role-switch`: the human must log in as another role before the next step.

Every scenario needs at least one `verify` or `human-confirm` step. If the role changes between
steps, include a `role-switch` step.

## Expected results

Concrete and checkable: exact message text, field values, status labels, counts, URL/page heading.
Rejected: "works correctly", "as expected", "appropriate", "successfully" alone, "etc.", "TBD",
"as per requirements". Put literals in quotes. If the exact text is unknown, record an open
question and write `[NEEDS INPUT: exact message text]`; the scenario cannot be executed until fixed.

## Types and what each must cover

- **Positive**: main flows per role, each permitted action.
- **Negative**: invalid input, missing mandatory fields, wrong formats, rejected transitions.
- **Edge**: boundaries (length, date, number limits), empty/large data, special characters, duplicates.
- **Role**: each role permitted and not-allowed (including direct URL access to a forbidden page).
- **Validation**: each validation message, exact text.
- **Workflow**: each status transition, valid and invalid.
- **Email**: trigger, recipient, subject, key body content; always `human-confirm` receipt.
- **Report**: report/PDF/download generated; human-confirmed content checklist.
- **CrossModule**: end-to-end flows spanning modules/roles (module in each step).

## Test data

Prefer unique values (`<name> <yyyymmddhhmm>`) so reruns do not collide. State whether data is
consumed. Do not use real personal data. No credentials in any field.

## Adding and changing later

Developers may ask for a new module, a new scenario in a module, or a change. Use
`add-scenarios` (all-or-nothing validation). Changing an existing scenario needs `--update`; it
bumps the revision and resets reviewer and human approval; earlier results are shown as stale
until rerun. Never delete: use `retire` with a reason.
