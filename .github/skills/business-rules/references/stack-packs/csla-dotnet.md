# Stack Pack: CSLA .NET (BusinessBase)

Applies when projects reference `Csla` / `Csla.Core` and classes derive from `BusinessBase<T>`,
`BusinessListBase<T,C>`, `ReadOnlyBase<T>`, `CommandBase<T>`, `NameValueListBase<K,V>`, `CriteriaBase<T>`.
In D2R2 the CSLA business layer is the authoritative home of the rules and is retained by the migration:
rules found here are normally `BusinessLayer` / `Authoritative`.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| `AddBusinessRules()` override: `BusinessRules.AddRule(...)` | Rule registrations and their priorities | various |
| Built-in rules: `Required`, `MaxLength`, `MinLength`, `Range`, `RegExMatch`, `MaxValue`, `MinValue`, `Dependency`, `InfoMessage`, `Lambda` | Property validation | VALIDATION |
| Classes deriving `BusinessRule` / `BusinessRuleAsync` / `PropertyRule`, `Execute(IRuleContext)` | Custom rules. Read `InputProperties`, `AffectedProperties`, `context.AddErrorResult/AddWarningResult/AddInformationResult/AddOutValue`, `PrimaryProperty`, `Priority`, `IsAsync`, `CanRun` | VALIDATION, CALCULATION, DECISION |
| `context.AddOutValue(prop, value)` | Calculated/derived value | CALCULATION |
| `AuthorizationRules` / `AddObjectAuthorizationRules` (`BusinessRules.AddRule(new IsInRole(AuthorizationActions.EditObject, "Role"))`), `IsInRole`, `IsNotInRole`, `Csla.Rules.CommonRules.*` | Object-level and property-level permissions (`CreateObject`, `GetObject`, `EditObject`, `DeleteObject`, `ReadProperty`, `WriteProperty`) | AUTHORISATION |
| `CanGetProperty`, `CanSetProperty`, `Csla.Security.AuthorizationRules`, `[ObjectAuthorizationRules]`-style static methods, `CanExecuteMethod` | Same, older CSLA versions | AUTHORISATION |
| Data portal methods: `DataPortal_Create`, `DataPortal_Fetch`, `DataPortal_Insert`, `DataPortal_Update`, `DataPortal_DeleteSelf`, `Child_*` | Defaults on create, state changes on save, cascades, calls to stored procedures | WORKFLOW, CONSTRAINT, AUDIT, TEMPORAL |
| `[Serializable]` state fields, status/state properties, methods such as `Submit()`, `Approve()`, `Reject()`, `Reopen()` and the checks inside | State transitions and who may trigger them | WORKFLOW |
| `[Csla.RunLocal]`, `[Create]`, `[Fetch]`, `[Insert]`, `[Update]` (newer CSLA) | Entry points | context |
| `IsValid`, `BrokenRulesCollection`, `CheckRules()` calls | Where validation is forced (for example before save) | VALIDATION |
| Child collections: `RemoveItem` overrides, `Remove` guards | "cannot delete" dependencies | CONSTRAINT |
| `Csla.Rules.CommonRules.CanWrite` plus state checks | Edit not allowed after approval etc. | WORKFLOW, AUTHORISATION |

## Procedure tips

- Start at the root object for the journey step (for example the editable root behind the page) and
  follow `AddBusinessRules`, then every rule class it registers, then `DataPortal_*`.
- A rule class's `InputProperties` and the registered primary property are the **inputs/outputs**; copy
  property names exactly. Record `MessageText`/resource keys as `messages`; if the text is in a resource
  file, open it and quote the literal, or cite the resource key and open a question.
- Rule `Priority` and `CascadeOnDirtyProperties` affect order; mention them only if they change the outcome.
- `CanRun`/`RunMode` conditions are part of the rule statement ("only when creating").
- Inheritance: rules in a base class apply to all derived classes; record once on the base class and note
  the derived types in `statement` only if you read them.
- Authorisation rules usually name roles or claims as strings or constants; follow the constants to their
  literal values.

## Layer and strength

Rules in CSLA objects: `BusinessLayer` + `Authoritative`. Authorisation rules registered on the object are
authoritative; menu/button hiding in the UI is a separate `UI` entry (usually `Partial`/`UiOnly`).
`DataPortal_*` that calls a stored procedure which also enforces the rule: add a `Database` entry (`Partial`).

## Pitfalls

- Do not summarise "uses CSLA validation": name each rule and its literal.
- Async rules and rules in generated partial classes are easy to miss; list the partial files in the ledger.
- Business rules defined in a code generator template are in the template, not the generated output; cite
  the template when the generated code is not under source control.
