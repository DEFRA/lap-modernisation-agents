# Plan: <short title>

Mode: refactor | change  
Ticket: <id or "none provided">  
Base branch: <main>  
Proposed branch: `<type>/<kebab-summary>` (from `delivery.py branch-name`)

## Goal
<one or two sentences; what and why>

## Scope
Files/areas to touch (with the reason for each):
- `<path>` — <reason>

Out of scope (explicit):
- <item>

## Approach
<how, in steps; which existing pattern is reused (cite the file)>

## Tests
- New/changed tests and what each proves
- Existing tests that must stay unchanged (characterisation): <list>

## Performance considerations
<data volumes assumed; N+1/pagination/async/allocation decisions>

## Security considerations
<inputs, authorisation, data exposure, SQL/HTML/output handling, secrets>

## Dependencies
New packages: none | <package, version, reason — needs approval>

## Release impact
Components affected (from the repo path filters): <api|web|...>; expected increment: patch|minor|major; reason.

## Risks and open questions
- <item>

## Verification
`quality_gate.py run` (format, analyzers, tests, new-code coverage >= 90%, duplication <= 3%, vulnerable packages, secrets, patterns), security review, performance review.
