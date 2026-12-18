# Rule Schema and Categories

A rule is one JSON object. Templates: `assets/rule.template.json`, `assets/rules-batch.template.json`.
IDs are assigned by the tool as `R-<MODULECODE>-NNN` (module codes via `set-context --add-module "Name=CODE"`,
or derived from the module name).

## Fields

| Field | Required | Notes |
|---|---|---|
| `id` | assigned | Omit when adding. Give an existing id only with `--update` |
| `category` | yes | One of the ten ids below |
| `module` | yes | Module/area name (same spelling everywhere) |
| `journeyIds[]` | recommended | Existing journey ids. `journeySteps` fills this in and links the steps |
| `journeySteps[]` | optional | `"J-01:S2"` or `{journeyId, stepId}`; links the rule to journey steps. Input only |
| `title` | yes | Short noun phrase |
| `statement` | yes | Technical, precise, "When/If ... then ..." with exact literals. Vague wording is rejected |
| `plainSummary` | yes | One line, business language |
| `inputs[]`, `outputs[]` | optional | Field/property names as in the code |
| `formula` | CALCULATION | Exact formula as coded |
| `thresholds{}`, `constants{}` | optional | Name -> exact literal. A value not found in any excerpt is warned |
| `messages[]` | optional | Exact user-facing text. A message not found in any excerpt is warned |
| `enforcement[]` | yes (>=1) | See below |
| `rolesAffected[]` | AUTHORISATION (warned if missing) | Role/claim names as in the code |
| `statusTransition{from,to,by}` | WORKFLOW | All three non-empty. Use `(not checked)` or `(none)` when the code does not say |
| `triggers`, `recipients` | NOTIFICATION | `triggers` required; `recipients` warned |
| `schedule` / `period` | TEMPORAL | One required |
| `auditFields[]` | AUDIT (warned) | What is recorded |
| `relatedRuleIds[]` | optional | Existing ids, or `ref:<alias>` of another rule in the same batch (`ref` field) |
| `conflicts[]` | when layers disagree | `{description, detail?, layers?}` |
| `legacy{status,sourceRef,note}` | migrated apps | `Same`, `Differs`, `MissingInNew`, `NewOnly`, `NotApplicable` |
| `confidence` | yes | `High` (read the code and the literals), `Medium` (some indirection), `Low` (inferred across several files or config) |
| `impact` | yes | `High` (money, safety, compliance, approvals), `Medium`, `Low` |
| `openQuestions[]` | optional | Anything unresolved |
| `review` | tool-managed | `{status: Unreviewed/Approved/ChangesRequested, by, at, notes}` |
| `humanConfirmation` | tool-managed | `{status: Confirmed/Disputed, by, at, note}` |
| `revision`, `revisionHistory` | tool-managed | Bumped on any substantive change; review and confirmation reset |
| `status` | tool-managed | `Active` or `Retired` (never deleted) |

### `enforcement[]` entry

```json
{"layer": "BusinessLayer", "strength": "Authoritative",
 "sourceRef": {"path": "src/Business/DiseaseProfile.cs", "symbol": "DiseaseProfile.Approve", "lines": "27-31"},
 "excerpt": "if (Status != \"Reviewed\") ...", "codebase": "target"}
```

- `layer`: `UI`, `BusinessLayer`, `Database`, `Config`, `Other`.
- `strength`: `Authoritative`, `UiOnly`, `DbOnly`, `Partial`.
- `sourceRef.lines`: `12` or `12-20` (line numbers in the file as read).
- `excerpt`: short and verbatim; at most 40 lines / 2000 characters. Replace secrets with `[REDACTED]`.
- `codebase`: optional, `target` (default) or `legacy` (for `MissingInNew` rules).

The rule's overall strength is derived: any `Authoritative` entry makes it Authoritative; all `UiOnly` is a
UI-only finding; all `DbOnly` is a hidden rule; otherwise Partial.

## Layer and strength guide

| Situation | Layer | Strength |
|---|---|---|
| CSLA rule, service check, server-side PageModel/controller validation that decides the outcome | BusinessLayer (or UI for server-side PageModel) | Authoritative |
| JavaScript/jQuery check, HTML `required`/`maxlength` only | UI | UiOnly (or Partial next to a server check) |
| Constraint, trigger, procedure with no business-layer equivalent | Database | DbOnly |
| Constraint/procedure that duplicates a business-layer rule | Database (additional entry) | Partial |
| Threshold or switch in `appsettings`/`Web.config` | Config | as the logic that uses it |

## The ten categories

| # | Id | Name | Definition | Example |
|---|---|---|---|---|
| 1 | `VALIDATION` | Validation rules (data integrity) | Required fields, formats, ranges, lengths, uniqueness | A date cannot be in the future; a code must be unique |
| 2 | `CALCULATION` | Calculation / derivation rules | Values computed from other data | Disease prioritisation score; risk ranking |
| 3 | `WORKFLOW` | Workflow / process rules | State transitions and who can move an item to the next step | Draft -> review -> approved |
| 4 | `AUTHORISATION` | Authorisation / access rules | Who can view, create, edit, approve by role or claims (RBAC) | Only a reviewer can approve a profile |
| 5 | `CONSTRAINT` | Constraint / referential rules | Relationships and dependencies between entities | A record that others depend on cannot be deleted |
| 6 | `DECISION` | Decision / eligibility rules | Conditional logic determining an outcome or path | If the score is above the threshold, raise an alert |
| 7 | `NOTIFICATION` | Notification / event-trigger rules | What happens automatically when something occurs | Send an email when a profile is submitted for review |
| 8 | `TEMPORAL` | Temporal / scheduling rules | Deadlines, expiry, retention, reporting periods | Drafts expire after N days |
| 9 | `REPORTING` | Reporting / presentation rules | What a report must contain and how data is grouped, filtered, formatted | D2R2 reports must stay equivalent after the TallPDF replacement |
| 10 | `AUDIT` | Audit / compliance rules | What must be logged, retained or reported for regulatory or security reasons | Every status change is written to the audit table |

## Statement quality

Good: "When `Approve()` is called and `Status` is not `'Reviewed'`, an `InvalidOperationException` with the
message `Profile must be reviewed before approval` is thrown; otherwise `Status` becomes `'Approved'`."

Rejected: "Validates input.", "Handles errors as appropriate.", "Applies business logic etc."

## Mechanical gate (`add-rules`, `validate`)

Errors (batch rejected): missing required field, invalid category/layer/strength/level, no enforcement with
`sourceRef.path`+`symbol`+`lines` and a non-empty excerpt, vague statement/title, category-specific field
missing, secret-like content, unknown `journeyIds`/`relatedRuleIds`, bad legacy block.
Warnings: `[NEEDS INPUT]` markers, literals not in excerpts, numeric literals that differ between
enforcement points without a recorded conflict, UI-only (finding), DB-only (hidden rule), conflicts,
no journey, possible duplicates, cited file not in the coverage ledger.
