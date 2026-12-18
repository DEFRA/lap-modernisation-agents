# Stack Pack: ASP.NET Web Forms (legacy)

Applies to `*.aspx`, `*.ascx`, `*.master` with code-behind (`.aspx.cs` / `.aspx.vb`), `Global.asax`,
`Web.config`, HTTP handlers (`*.ashx`), and ASMX/WCF services. In a migration this is usually the **legacy
codebase** used for parity.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| Validator controls: `RequiredFieldValidator`, `RangeValidator`, `RegularExpressionValidator`, `CompareValidator`, `CustomValidator` (with `ServerValidate`/`ClientValidationFunction`), `ValidationSummary`, `ErrorMessage`, `ValidationGroup`, `Page.IsValid` | Validation. `CustomValidator` server handler is the authoritative part | VALIDATION |
| Code-behind event handlers: `btnSave_Click`, `Page_Load`, `Page_PreRender`, `OnItemCommand` | Process logic, state changes, branching | WORKFLOW, DECISION |
| `Visible`, `Enabled` assignments by role in `Page_Load` / master pages; `Web.config` `<authorization>`, `<location path>` rules, `Roles.IsUserInRole`, `User.IsInRole` | Access rules | AUTHORISATION |
| Calls into the business layer (CSLA objects, `*.BLL`, `*.Business`) from code-behind | Where the authoritative logic is: follow it (see `csla-dotnet.md`) | various |
| Inline calculations in code-behind (totals, scores) | Calculations that were never moved to the business layer | CALCULATION (often UI layer) |
| `Web.config` `appSettings`, custom sections | Thresholds, switches, mail settings | DECISION, TEMPORAL, NOTIFICATION |
| `SmtpClient`, `MailMessage`, `Timer`, `Application_Start` jobs | Notifications and schedulers | NOTIFICATION, TEMPORAL |
| Report viewers, Crystal/other report files, PDF libraries (for D2R2: TallPDF) | Report content, grouping, filters, formats | REPORTING |
| `Session`, `ViewState`, query string checks used as guards | Navigation preconditions | WORKFLOW |
| `Global.asax` `Application_Error`, logging calls, audit table writes | Audit | AUDIT |

## Procedure tips

- Open the `.aspx` markup and its code-behind together; validators are declared in markup, their message
  and group in attributes, and server logic in the code-behind.
- For VB.NET use the same procedure; note that operators differ (`=` is comparison, `<>` is not-equal,
  `AndAlso`/`OrElse` short-circuit). Copy the operator as written.
- When a rule exists in both the validator control (client and server) and the business layer, record one
  rule with both enforcement entries.
- Legacy parity: use `legacy.sourceRef` to point at the code-behind/BLL location.

## Layer and strength

Validator controls and code-behind checks: `UI`. Authoritative only if they are the only server-side
enforcement and nothing deeper re-checks (then say so in a note); otherwise the business-layer entry is
`Authoritative` and the UI entry `Partial`. Client-only script validation is `UiOnly`.

## Pitfalls

- `Enabled="false"` or `Visible="false"` is not access control.
- `ValidationGroup` names decide which validators run; a validator in a different group may not apply.
- Master pages and user controls contribute rules to every page that uses them.
