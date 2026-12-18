# Stack Pack: Client-side JavaScript / TypeScript

Applies to `*.js`, `*.ts`, `wwwroot/js`, inline `<script>`, jQuery/jQuery Validate, unobtrusive validation
(`data-val-*`), HTML5 attributes, and front-end frameworks. Client-side logic is **never authoritative**: it
can be bypassed. Its rules are `UI` and normally `UiOnly`, or `Partial` when a server-side counterpart exists.
A rule found only here is a finding ("UI only") for the report.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| HTML attributes `required`, `maxlength`, `min`, `max`, `pattern`, `type="email/date/number"` | Basic validation | VALIDATION |
| `data-val`, `data-val-required`, `data-val-length-max`, `data-val-regex`, `data-val-range` (generated from server annotations) | Client mirror of a server rule: the server attribute is the real rule | VALIDATION |
| jQuery Validate `rules: {...}`, `messages: {...}`, `$.validator.addMethod` | Custom validation and exact messages | VALIDATION |
| `if (...) { alert(...); return false; }`, `event.preventDefault()`, `setCustomValidity` | Blocking submission, with the message | VALIDATION, DECISION |
| Show/hide/enable/disable code driven by role, state or value (`.hide()`, `.prop('disabled', ...)`, `classList.toggle`) | UI visibility: access/state rules mirrored on screen | AUTHORISATION, WORKFLOW, DECISION |
| Calculations in script (totals, scores, derived fields) | Client-side calculations that must match the server | CALCULATION |
| Date logic (`new Date()`, comparisons, `addDays`) | Date/deadline checks | VALIDATION, TEMPORAL |
| `fetch`/`$.ajax` to endpoints with conditions on responses | Where the real rule is: follow to the endpoint | various |
| Confirm dialogs (`confirm('Are you sure...')`) | Process guards (UI only) | WORKFLOW |

## Procedure tips

- Always look for the server-side counterpart (PageModel/controller, CSLA, stored procedure). If one exists,
  record ONE rule with both entries (business layer `Authoritative`, script `Partial`). If it differs from the
  script (different limit/message), record a **conflict**. If none is found after a real search, record
  `UiOnly` and say what was searched.
- Quote the literal limits and message strings exactly (`'Notes must be 200 characters or fewer'`).
- Minified or bundled files: cite the source files if present, otherwise the bundle with a Low confidence and an open question.
- Framework components (Angular/React/Vue): validators in components and form definitions follow the same logic;
  name the component as `symbol`.

## Pitfalls

- Do not claim a rule is enforced because the form blocks it. Without a server check it is not.
- Hidden fields and disabled buttons are presentation, not access control.
