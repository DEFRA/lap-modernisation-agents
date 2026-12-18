# Discovery Procedure

Goal: build `application-model.json` for the project, read-only, from evidence. Nothing is guessed.

## Inputs (asked by the orchestrator, recorded in `uat-context.json`)

- Target codebase path (the application to be accepted).
- Legacy codebase path, only if the project is migrated.
- Documents: HLD/HLSA, requirements, user guides, business rule documents, existing test packs.
- Optional: `e2e-baseline` page inventory (`docs/e2e-baseline/page-inventory.json`) if one exists.

If a path or document is missing, record an open question. Do not infer behaviour without a source.

## Steps

1. **Inventory modules and pages** from navigation/menu definitions, routes, controllers/Razor Pages,
   `.aspx` pages (legacy). Group pages into business modules (use the application's own names).
2. **Roles and permissions**: authentication/authorisation configuration, `[Authorize]`/policies,
   role checks in code, menu visibility rules. Record which role can do what, per module.
3. **Business rules and validations**: validators, model attributes, stored procedures, service
   methods, UI messages. For each, capture the exact message text where one exists.
4. **Workflows and status transitions**: statuses, allowed and disallowed transitions, who triggers them.
5. **Integrations**: emails (templates, recipients, triggers), reports/PDF, file upload/download,
   scheduled or batch jobs, external calls, notifications.
6. **Identity marker**: how the logged-in user and role are shown on screen (header name, role label)
   so the executor can verify the role from the page.
7. **Legacy comparison (migrated projects)**: for every legacy screen, rule, report and email,
   record whether the new application has an equivalent. Missing or changed behaviour becomes a
   requirement entry flagged `legacyParity`.
8. **Sources of truth**: every item gets `sourceRef` such as `HLD 2.1`, `src/Foo/Bar.cs: Validate()`,
   or `legacy/Pages/Edit.aspx.vb`.
9. **Open questions**: anything ambiguous, undocumented or contradictory. Batch them; do not
   interrupt the human one by one.

## `application-model.json` shape

```json
{
  "project": "D2R2",
  "modules": [
    {"name": "Requests", "pages": ["..."], "roles": ["Submitter", "Approver"],
     "rules": [{"id": "R-001", "category": "BusinessRule", "text": "...", "sourceRef": "...", "messages": ["..."]}],
     "validations": [], "statusTransitions": [], "integrations": ["email"], "legacyEquivalent": "..."}
  ],
  "roles": [{"name": "Submitter", "description": "...", "sourceRef": "..."}],
  "identityMarker": "Header shows full name and role",
  "integrations": [{"type": "email", "trigger": "...", "recipients": "...", "subject": "...", "sourceRef": "..."}],
  "openQuestions": [{"id": "Q-1", "question": "...", "status": "Open"}]
}
```

## Output summary for the human

A short readable summary: modules, roles, rule counts, integrations, parity gaps, open questions.
Save the JSON to `uat-projects/<project>/application-model.json` and set phase `Discovery` via
`set-context --phase Discovery`.
