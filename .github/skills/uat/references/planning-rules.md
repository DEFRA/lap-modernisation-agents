# Planning Rules

Goal: a plan the human can confirm. Saved with `save-plan`, approved with `approve-plan`.

## Plan content (`uat-plan.json`, see `assets/plan.template.json`)

- **modules**: `code` (2-8 chars, unique, `XM` reserved), `name`, `roles`, `integrations`
  (`email`, `report`, `upload`, ...), `targets` (planned scenario count per type), `notes`.
- **requirements**: every requirement, business rule, validation message, role restriction, status
  transition, integration and legacy-parity item from the application model. Each has `id`,
  `category`, `module`, `text`, `sourceRef`. A requirement may be `waived` only with a `waiverReason`.
- **accounts**: role to account alias matrix. Aliases and roles only; never passwords, usernames
  are optional only if the human supplies them. One alias per role per module as needed, plus the
  role combinations needed by cross-module scenarios.
- **flow**: module execution order and dependencies (e.g. setup/admin first, then transactional
  modules, cross-module last).
- **entryCriteria**: environment reachable, build/version recorded, reference data loaded, test
  accounts available, mail access for email scenarios, known blockers listed.
- **exitCriteria**: e.g. `minPassRatePercent`, `maxOpenBySeverity` (`Blocker`, `Major`),
  `allSmokePass`, `noPendingConfirmations`, `allScenariosExecuted`.
- **openQuestions**: anything unresolved, with status.

## Scenario targets per module

For each module plan counts for: Positive, Negative, Edge, Validation, Workflow (each transition,
valid and invalid), Role (every permitted and every not-allowed role/action), Email, Report
(when integrations apply). Plus: a smoke set (few, critical, fast) and a regression set.
Cross-module scenarios are planned separately under `XM`.

## Mandatory categories to consider per feature

Required fields; boundaries (min/max length, dates, numbers); invalid formats; duplicates;
permissions per role incl. not-allowed and direct URL access; status transitions incl. invalid;
empty and large data; special characters; date rules; file upload (type, size); emails, PDFs,
downloads; session timeout where relevant. If a category does not apply, say why in the plan notes.

## Coverage statement

Never claim human-equivalent coverage. State: "every listed requirement and rule is traceable to
at least one scenario; gaps are listed; the human has confirmed the plan matches what they would test."

## Human gate (gate 1)

Show: module table (targets), coverage matrix and gaps, account matrix per module, flow,
entry/exit criteria, open questions. The human confirms or amends. Only then run
`approve-plan --by <name>`; the name typed by the human is the sign-off. Any later plan change
resets approval.
