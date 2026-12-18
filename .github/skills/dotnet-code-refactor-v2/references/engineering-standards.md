# Engineering Standards (how code is produced)

The goal is code a senior Defra .NET engineer would accept in review without comment: consistent
with the repo, simple, tested, observable, secure. Not clever, not novel.

## Order of authority

1. The repo: `.github/copilot-instructions.md`, `.editorconfig`, `Directory.Build.props`,
   `tests/Directory.Build.props`, analyzers, `SonarQube.Analysis.xml`, `.husky/task-runner.json`,
   neighbouring code.
2. Defra SDS (common and C# coding standards, security, logging, git branching).
3. Microsoft .NET design and framework guidelines.
4. Agent defaults (this document).

If two sources conflict, follow the higher one and say so in the plan. If the repo is silent and
the standards disagree or are unclear, ask.

## Before writing code

- Read 2-3 neighbouring implementations of the same kind (a similar service, repository, page
  model, test) and copy their structure, naming, DI registration, error handling and logging.
- Check the target framework, C# language version, nullable setting and analyzer level.
- Find where this behaviour is already implemented; extend rather than duplicate.
- Identify the characterisation tests that pin existing behaviour. They are protected.

## Code rules

- **Nullable and warnings:** fix the cause; never `!`-suppress or `#pragma warning disable` without
  a justification comment on the same line and plan approval.
- **Async:** async end to end, `Async` suffix, pass `CancellationToken` where the framework offers
  one, no `.Result`/`.Wait()`/`GetAwaiter().GetResult()`, no `async void` except event handlers.
- **Errors:** catch specific exceptions, never empty `catch`, never swallow. Add context, log once at
  the boundary with structured properties, rethrow or return a typed result. Expected business
  outcomes are not exceptions and are not logged at Error.
- **Logging:** the repo's telemetry/logging abstraction; structured templates (no string
  concatenation or interpolation in log messages); no personal data, secrets or full payloads.
- **Dependencies:** constructor injection; interfaces where the repo uses them; options pattern for
  configuration; `IHttpClientFactory`; `TimeProvider` where time matters to behaviour/tests.
- **Data access:** parameterised queries only; project only needed columns; paginate lists;
  respect the repo's ORM/Dapper/stored-procedure convention.
- **Design:** small cohesive methods (<= 50 lines) and classes (<= 300 lines); guard clauses; no
  static mutable state; immutable DTOs/records where the repo does; no speculative abstractions.
- **Naming and style:** whatever `.editorconfig` says; `dotnet format` must be clean.
- **Comments:** only for non-obvious intent. No commented-out code. TODOs only with a ticket.
- **Public API/contract changes:** call them out in the plan and PR; they change the release increment.
- **No new packages** unless approved in the plan (name, version, licence, maintenance status, why
  the framework cannot do it).

## Tests

- xunit (or the repo's framework), Arrange-Act-Assert, names that state behaviour
  (`Method_Condition_Expected`). Follow the neighbouring tests.
- Cover: happy path, each validation/branch, error paths, boundaries (null/empty/max), and the
  scenario that motivated the change. Mock only external boundaries.
- New-code coverage target: 90% line coverage on changed lines (see `quality-gates.md`).
- Never delete, skip, loosen or edit an existing test to make a change pass. A failing existing
  test means the production change is wrong or the plan must be revisited with the human.
- Refactor mode: characterisation tests must pass before and after, byte-for-byte unedited.

## Change discipline

- Smallest diff that fully solves the plan. No drive-by reformatting, renames or unrelated fixes;
  list them as follow-ups instead.
- Do not touch generated files, designer files, `AssemblyInfo`, vendored assets, migrations that
  have been applied.
- One logical change per commit/PR. If the task is really two, say so.

## Definition of done

Plan approved and followed; code reviewed against this list by the agent; tests added and green;
quality gate passed on the committed tree; security and performance reviews recorded; commit and
draft PR created per `delivery-workflow.md`; report states what was and was not verified.
