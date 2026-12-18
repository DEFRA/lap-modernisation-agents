# Discovery and Journeys

Used by the orchestrator in intake and journey confirmation. Read-only on all codebases.

## 1. Intake (batched questions)

Ask in one batch (question tool `vscode/askQuestions`, or a short numbered list in chat):

1. Project name and operator name (the human who runs this; used for sign-off fields).
2. Target codebase path(s): the code whose rules are to be documented (one or several repos/solutions).
3. Legacy codebase path, if the application was migrated (enables parity).
4. Optional documents: HLD/HLSA, requirements, user guides, existing business-rule lists.
5. Journeys of interest, or "discover journeys".

Offer anything found on disk (solution files, folder names) as pre-selected defaults. Record with
`init` / `set-context`. Never accept credentials.

## 2. Technology-stack detection

Identify the stack from evidence, not assumption. Look for:

| Evidence | Stack pack |
|---|---|
| `*.csproj` referencing `Csla`, classes deriving `BusinessBase<T>`, `AddBusinessRules` | `csla-dotnet.md` |
| `Pages/*.cshtml`, `*.cshtml.cs` PageModels, MVC controllers/views, `[Authorize]`, DataAnnotations | `aspnet-razor-mvc.md` |
| `*.aspx`, `*.ascx`, `*.master`, code-behind, `Web.config` | `webforms-legacy.md` |
| `*.sql`, SSDT/`.sqlproj`, migrations scripts, stored procedures, triggers | `sql-server-database.md` |
| `DbContext`, `OnModelCreating`, `IEntityTypeConfiguration`, Dapper `Query<`/`Execute` | `ef-core-dapper.md` |
| `*.js`, `*.ts`, jQuery validate, `wwwroot/js`, Razor `data-val` | `client-side-js.md` |
| Anything else or unclear | `generic.md` (says plainly that the stack is unknown) |

Record the detected packs with `set-context --stack csla-dotnet,sql-server-database,...`. Tell the human
what was detected and what could not be identified. Several packs normally apply to one application.

## 3. Module inventory and the coverage ledger

Before extracting, list what exists so that gaps are visible:

- Business-layer classes (e.g. CSLA objects), UI pages/controllers/forms, stored procedures, triggers,
  tables with constraints, report definitions, scheduled jobs, config files that hold thresholds.
- Record each as a ledger entry with `status: Pending` (`record-ledger`). Entries are marked
  `Examined`, `Skipped` (reason) or `NotApplicable` (reason) as extraction proceeds.
- Group by `area` = module name (same spelling as the rules' `module`).

## 4. Journey discovery

Prefer evidence in this order: documents/user guides, menu and navigation definitions, routes and page
flows, workflow/state code, then roles. A journey is an end-to-end task a user performs, for example
"Create and approve a disease profile". Each journey has steps:

| Field | Meaning |
|---|---|
| `id` | `J-01`... (assigned if omitted) |
| `name`, `description` | Short, business wording |
| `evidence` | Where the journey was derived from (menu item, page, document section) |
| `steps[].id` | `S1`... unique within the journey |
| `steps[].name` | What the user does at this step |
| `steps[].actor` | Role or actor (swimlane in the diagram) |
| `steps[].module` | Module/area the step belongs to |
| `steps[].page` | Page/route/screen (optional) |
| `steps[].next` | Optional list of following step ids when the flow branches or loops back |
| `steps[].noRulesNote` | Set later by the extractor when a step genuinely has no rules (with the reason) |

If the human gave journeys of interest, scope to those and say what is left out. If "discover", propose
a list and say how confident each is. Do not invent steps that you cannot tie to a page, route, class or
document.

## 5. Human gate: confirm the journey list

Show the journey list as a short table (id, name, steps, actors, modules, evidence). The human confirms,
amends or adds. Only then run `save-journeys` and set the phase to `Extraction`. Record unresolved
questions with `add-question`.

## 6. Cross-cutting rules

Rules that apply to every journey (authentication, global audit logging, base-class validation) belong
to the module where the code lives and are linked to every journey they affect through `journeyIds`.
If no journey applies, leave `journeyIds` empty; the report lists these under "Not linked to a journey".
