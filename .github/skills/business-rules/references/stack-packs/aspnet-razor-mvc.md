# Stack Pack: ASP.NET Core Razor Pages / MVC

Applies to `Pages/**/*.cshtml` with `*.cshtml.cs` PageModels, MVC controllers and views, Minimal APIs,
Razor class libraries.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| `[Required]`, `[StringLength]`, `[MaxLength]`, `[Range]`, `[RegularExpression]`, `[EmailAddress]`, `[Compare]`, `[Remote]`, custom `ValidationAttribute`, `IValidatableObject.Validate` | Model validation (server-side when `ModelState.IsValid` is checked) | VALIDATION |
| FluentValidation: `AbstractValidator<T>`, `RuleFor(...).NotEmpty().MaximumLength(..)`, `.When(...)` | Validation with conditions | VALIDATION |
| `ModelState.AddModelError`, `if (!ModelState.IsValid) return Page();` | Where validation is enforced and what the message is | VALIDATION |
| `[Authorize]`, `[Authorize(Roles="...")]`, `[Authorize(Policy="...")]`, `[AllowAnonymous]`, `IAuthorizationHandler`/`AuthorizationHandler<T>`, `options.AddPolicy(...)`, `RequireRole`, `RequireClaim`, `User.IsInRole` | Authorisation and its role/claim/policy names | AUTHORISATION |
| Razor `@if (User.IsInRole(...))`, tag helpers `asp-` with conditions, menu partials | UI visibility only | AUTHORISATION (UI, usually `UiOnly`) |
| PageModel `OnPostAsync` / controller actions | Process steps, state changes, redirects on outcome | WORKFLOW, DECISION |
| Service classes called from handlers (look for the business-layer entry point, e.g. CSLA or domain services) | Where authoritative logic usually is; follow the call | various |
| `appsettings*.json` options bound by `IOptions<T>` | Thresholds, limits, retention days, feature switches | DECISION, TEMPORAL, CONSTRAINT |
| `IEmailSender`/mail service calls, `BackgroundService`, `IHostedService`, `Hangfire`/`Quartz` registrations, message handlers | Notifications and scheduled jobs | NOTIFICATION, TEMPORAL |
| Report/PDF pages, export endpoints, column lists, sort and grouping in queries | Report content and formatting | REPORTING |
| Logging/audit middleware, `SaveChanges` overrides, `ILogger` calls on state changes | Audit | AUDIT |

## Procedure tips

- Start from the page or route of the journey step; read the PageModel/controller handler fully, then follow
  each service call down. UI-level validation attributes that are checked server-side are `UI` layer,
  `Authoritative` only if nothing else decides the outcome; if a business layer re-checks, add both entries.
- `data-val-*` attributes and jQuery unobtrusive validation are client-side only (see `client-side-js.md`);
  the server-side attribute or check is the real rule.
- Message text may live in `.resx` files or `[Display]`/`ErrorMessage` strings; quote the literal.
- Policies defined in `Program.cs`/`Startup.cs` are the real definition of "who": open them and copy the
  role/claim names.
- Razor conditional markup that hides a button is not authorisation; record it as `UI`/`UiOnly` and look for
  the server-side `[Authorize]` or check.

## Layer and strength

Server-side PageModel/controller checks: `UI` layer + `Authoritative` when they decide the outcome (state it
in the entry via the excerpt), `BusinessLayer` when in services/domain. Client-side only: `UI` + `UiOnly`.

## Pitfalls

- `[Authorize]` on a base page/controller applies to derived ones; cite the base class.
- Conventions (`AddRazorPagesOptions` `AuthorizeFolder`/`AuthorizePage`) define access without attributes on
  the page itself; search startup configuration.
