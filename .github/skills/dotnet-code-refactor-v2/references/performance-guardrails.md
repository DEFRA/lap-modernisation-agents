# Performance Guardrails (while writing code)

Apply while implementing, not after. Do not micro-optimise without evidence; do avoid the known
expensive patterns below. For an investigation of an existing slow journey, hand off to the
`performance-analyst` agent instead of guessing.

State the assumed data volume in the plan ("up to ~50k rows, 200 concurrent users"). If unknown, ask.

## Data access (largest source of real problems)

| Do | Avoid | Gate pattern |
|---|---|---|
| Fetch related data in one query (join/`Include` with care, or a second batched `IN` query); `AsSplitQuery` when `Include` fans out | A database or remote call inside a loop (N+1) | `PERF-IO-IN-LOOP` |
| Project only needed columns (`Select`) into DTOs; list columns in SQL | `SELECT *`; loading whole entities for read-only lists | `PERF-SELECT-STAR` |
| Paginate lists (`Skip/Take` or keyset for deep pages); cap `Take` | Unbounded `ToList()` on tables that grow | review |
| `AsNoTracking()` for read-only queries (follow repo convention) | Change tracking on read paths | review |
| Parameterised, sargable predicates (no function on the indexed column, matching types) | Concatenated SQL, `LIKE '%x'`, implicit conversions | `SEC-SQL-CONCAT` |
| One `SaveChanges` per unit of work; bulk APIs for batches | `SaveChanges` in a loop | `PERF-IO-IN-LOOP` |
| `Any()`/`Count` in the database | `ToList().Count`, `ToList().Any()` | `PERF-TOLIST-COUNT` |
| Check the indexes that exist (DDL scripts) for new filters/joins/orders; propose an index with the migration script and write/read trade-off | New query shape on an unindexed column | review |

## Async and threads

Async all the way; no `.Result`/`.Wait()` (`PERF-SYNC-OVER-ASYNC`); no `Task.Run` to fake async in
request paths (`PERF-TASK-RUN`); `IHttpClientFactory`, never `new HttpClient()` per call
(`PERF-NEW-HTTPCLIENT`); pass `CancellationToken`; no `Thread.Sleep`; bounded parallelism
(`Parallel.ForEachAsync` with `MaxDegreeOfParallelism`) for fan-out.

## Memory and CPU

Avoid string concatenation in loops (use `StringBuilder` / interpolated handlers); prefer
`[GeneratedRegex]` static regexes (`PERF-REGEX-NEW`); avoid multiple enumeration of `IEnumerable`
and repeated `ToList()`; stream large files/responses instead of buffering; `Span`/pooling only
where measured. Beware LOH allocations (arrays >= 85k bytes) in hot paths.

## Caching and repeated work

Cache read-mostly reference data with the repo's mechanism (`IMemoryCache`, output cache) with an
explicit expiry and a stated invalidation rule; never cache per-user or sensitive data in shared
caches; hoist invariant work out of loops; avoid recomputing derived values per row.

## Web and integration

Return only what the page needs; compress; avoid chatty multi-call page loads (aggregate server
side); set timeouts and bounded retries with backoff on remote calls; do not block on remote calls
inside lock or transaction scopes; keep transactions short.

## Algorithmic

Watch nested loops over collections (O(n^2)) and `List.Contains` in loops (use `HashSet`/
dictionary lookups); sort once; avoid repeated linear searches.

## Evidence in the PR

The PR "Performance considerations" section lists: data volume assumed, each decision (batched,
projected, paginated, cached) and why, anything deliberately not optimised, and how a reviewer can
measure it. Never claim measured gains that were not measured; say "expected" and name the
measurement to take.
