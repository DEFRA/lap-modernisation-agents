# Analysis Procedure

Method (technology agnostic) first, then stack-specific patterns from the loaded packs. The analysis is a **systematic
examination of each hop for named patterns**, not a free-form opinion.

## Step 1: load the packs

Read `references/stack-packs/generic.md` plus the packs for the detected stack. Do not load packs you do not need.
Packs list, per pattern: what to look for, why it hurts, how to confirm, the standard fix, trade-offs.

## Step 2: examine each hop with these questions

For every hop on the call path, in order:

1. **How often does it run?** Per request, per row, per item, per keystroke? Find the loop or fan-out multiplier and the
   data volume that drives it (from the intake). Without a volume the finding is still possible, but the estimate says
   "volume unknown - needs input".
2. **What I/O does it do?** Database calls, remote calls, file/PDF/email. Count them per execution of the journey. Look for I/O
   in loops, lazy loading, per-row authorisation or rule checks.
3. **How much data does it move?** Rows and columns fetched versus used; pagination; payload size; projection.
4. **What does it compute?** Nested loops, repeated work, allocations, regex, serialisation, sorting, in-memory joins.
5. **What does it wait on?** Locks, transactions, thread-pool blocking (sync-over-async), connection pool, external timeouts.
6. **What could be reused?** Cacheable read-mostly data, compiled queries, shared clients.
7. **For database hops:** read the SQL, the DDL index list, and any pasted plan/statistics:
   - derive missing/duplicate/unused indexes by comparing predicates, joins, ORDER BY and GROUP BY with the index definitions
     (method in `sql-server.md`);
   - check sargability, implicit conversions, cursors and RBAR loops, scalar UDFs, table variables, parameter sniffing,
     OR/LIKE '%x', DISTINCT/ORDER BY, wide rows, pagination, locking and transaction scope, statistics.
8. **For client hops:** payload, bundling, request count, render-blocking, client-side rendering of large tables (`frontend-web.md`).

## Step 3: use the evidence

- Pasted plans, `STATISTICS IO/TIME`, slow-query output, traces and logs **support or refute** a hypothesis from the code.
  Cite them in `howToConfirm`/`trigger` and register them in the context so the validator can trace numbers.
- A symptom in evidence that matches a pattern in the code raises confidence in the finding's relevance, but only a
  recorded measurement makes it `Measured`.
- Evidence that contradicts a finding (for example a plan that already uses the index) means retire or reword the finding.

## Step 4: write findings

For each pattern instance found:

1. Quote the exact lines (verbatim). The validator checks the quote against the file when the path resolves.
2. Name the pattern (`antiPattern`) using the pack's name.
3. State the **mechanism** precisely: what executes, how often, why that costs time or memory. No "may be slow".
4. State the **trigger**: the volume or condition where it hurts, tied to the intake.
5. State **estimated impact** (High/Medium/Low), the **basis** (the volume it multiplies with), and a **magnitude note**
   in counts or complexity (never timings you did not measure).
6. Choose **confidence**:
   - `Confirmed-in-code`: the mechanism is visible in the cited lines, regardless of runtime. The *impact* is still an estimate.
   - `Suspected-needs-measurement`: plausible from code but depends on data, plans, configuration or runtime behaviour you cannot see.
   - `Measured`: only through `record-measurement`.
7. Give a **howToConfirm** that a developer can run: which plan, statistic, counter, trace or benchmark, on what data.
8. Give the **recommendation**: summary, steps, before and after code or SQL (required for effort S or M), the named
   official guidance (`docsRef`: document name and section; no invented URLs), **trade-offs**, and **risk** (what to retest).
9. Choose **effort** S (hours to a day), M (a few days), L (a sprint or more) honestly, including testing.

Submit findings in batches with `add-findings`. Validation is all-or-nothing; fix every reported error and resubmit.

## Step 5: coverage sweep

After the per-hop pass, ask again for the whole journey:

- Is there fan-out multiplied by I/O anywhere?
- Is anything unbounded (no paging, no cache limit)?
- Is any slow work done inline in the request?
- Is anything run on every request that could be cached or computed once?
- Does the database hop have an index for every predicate, join and sort?
- Did the evidence mention a symptom that no finding explains? List it as an open question, do not force a finding.

## Step 6: prioritise and present

Use `build-report` (needs a clean `validate`). Present the top findings, the quick wins, and **what to measure first**.
Do not promise outcomes; recommend measurement before and after.

## What this analysis does not do

It does not run code, change code, connect to a database, or produce load-test results. State this in the report.

## Optional hand-off

On request, produce a plain-text hand-off for a coding agent per finding (file, lines, before/after, tests to run).
The performance agents never apply it.
