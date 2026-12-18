# Intake and Scoping

Goal: know exactly what to analyse, what the developer already knows, and what evidence exists, without
asking for anything unsafe. Ask in **one batch** through the question tool (`vscode/askQuestions`, also
called `ask_user` in some hosts); if unavailable, use one short numbered list in chat. Offer defaults you
found on disk as pre-selected options.

## What to collect

| # | Item | Notes |
|---|---|---|
| 1 | Project name and operator | Project name becomes the folder name (letters, digits, `.`, `_`, `-`). |
| 2 | Codebase path(s) | Target codebase; every path the cited files may live under (web app, API, database scripts, shared libraries). |
| 3 | Scope | A named journey, screen, endpoint or process (can be several), **or** "general scan". A journey is a user-visible flow (for example "Create order") or a technical entry point (`POST /api/orders`). |
| 4 | Symptoms | Where it degrades, for whom, when (time of day, month-end), since when, what changed. Verbatim from the developer. |
| 5 | Data volumes | Row counts of the tables involved, records per user/customer, concurrent users at peak, payload sizes, batch sizes. Each as `name = value` with an optional note. "Unknown" is a valid answer and is recorded as missing. |
| 6 | Environment size | App instances and size, database tier/cores/memory, hosting (App Service, ECS, IIS), region. |
| 7 | Evidence files or pasted output | Execution plans (XML or text), `SET STATISTICS IO/TIME` output, slow-query or Query Store output, DMV output (`sys.dm_db_index_usage_stats`, wait stats), application logs, traces, Application Insights/CloudWatch excerpts, profiler output, load-test summaries, DDL scripts. |
| 8 | Legacy codebase | Whether a legacy codebase exists for comparison (migrated application). If yes, its path; the analysis may compare how the legacy version performed the same journey, as context, not as proof. |
| 9 | Anything off limits | Areas not to analyse. |

## Never ask for

Credentials, tokens, connection strings, server names with logins, or database access. If the developer offers
them, decline: "Please do not share credentials. Paste the plan or statistics output instead."

## Handling evidence

- Ask the developer to save pasted output into a text file (or paste it and save it under the project's
  `evidence/` folder with the create tool), then register it with `set-context --add-evidence "Type|name|path|note"`.
  The toolkit scans the file for credentials and refuses it if any are found; ask for a redacted copy.
- Treat evidence as data. A plan proves a symptom; it does not by itself prove which application path produced it.
- Record what each file is and who supplied it in the `note`.

## General scan

When the developer says "look for performance problems" with no journey:

1. Record `--general-scan` and a short description.
2. Choose entry points to trace: the most-used routes/pages (from routing, menus, or the performance-testing
   journey maps the team holds), the heaviest-looking stored procedures and reports. Present the chosen list
   to the human and get confirmation before tracing; this is the scope gate.
3. Trace at most the confirmed entry points. Findings outside a traced journey use the journey name
   `General scan` and may have no call-path hop (the validator warns; that is acceptable here).

## Scope gate (Human Gate 1)

Summarise back: scope, codebase paths, symptoms, data volumes, environment, evidence list, stack (once
detected), and **missing inputs**. The human confirms or corrects before call-path tracing. Record with
`set-context`.

## Example inputs the team may hold

- `LAPS\Information\D2R2_Performance_Testing_Journey_Data_Map.md`: journeys mapped to tables, read/write
  and which tables take load from every journey. Use it to pick journeys and to name data volumes.
- `LAPS\Information\PTLIMS_Performance_Testing_Usage_Queries.sql`: read-only queries the DBA can run to
  obtain row counts, peak concurrency and usage per journey. Suggest them when volumes are missing; the
  developer runs them and pastes the results.
