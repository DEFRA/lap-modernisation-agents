# Stack pack: efcore-and-adonet (Entity Framework Core and ADO.NET data access)

Load when the code uses EF Core (or EF6, noted where it differs) or raw ADO.NET (`SqlConnection`, `SqlCommand`,
`DataTable`, Dapper-style micro-ORMs). Check the EF Core version in the `.csproj`; features are version-dependent.
Primary guidance: Microsoft Learn, *EF Core: Performance* (Efficient Querying, Efficient Updating, Advanced Performance
Topics); *ADO.NET: SqlClient performance* topics.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: efcore-and-adonet`. Pair with `sql-server.md` for what the generated SQL does in the database.

---

## EF-01 N+1 queries

- **Look for:** a query or navigation access inside a `foreach`/`for`/LINQ `Select` over the results of another query;
  `.Where(x => x.ParentId == parent.Id)` in a loop; lazy-loading proxies (`UseLazyLoadingProxies`, virtual navigations)
  touched in loops or in views; `Find`/`FirstOrDefault` per id.
- **Why it hurts:** 1 query for the parent list plus one per row. Each costs a round trip, a parse/plan lookup and a
  connection pool rent. With N = 500 that is 501 queries per request.
- **Confirm:** EF logging (`LogTo`, category `Microsoft.EntityFrameworkCore.Database.Command`) or SQL Profiler/Extended
  Events: count statements for one request at two data sizes; Application Insights dependency counts.
- **Fix:** eager load with `Include`/`ThenInclude`, or project to a DTO with a single query, or load children with one
  `Where(c => ids.Contains(c.ParentId))` query and group in memory; turn off lazy loading in hot paths.
- **Trade-offs:** `Include` of collections multiplies rows (see EF-04); a big `Contains` list generates a large `IN` or
  `OPENJSON` expression; projection loses change tracking.

## EF-02 Tracking when read-only (missing AsNoTracking)

- **Look for:** read-only queries (list screens, reports, exports) without `AsNoTracking()` or `AsNoTrackingWithIdentityResolution()`;
  a context option `QueryTrackingBehavior` left at default.
- **Why it hurts:** every entity is snapshotted and registered in the identity map; memory and CPU scale with row count.
- **Confirm:** allocation profile and query timing with and without `AsNoTracking`; `ChangeTracker.Entries().Count()` after
  the query.
- **Fix:** `AsNoTracking()` on read-only queries, or `UseQueryTrackingBehavior(QueryTrackingBehavior.NoTracking)` as the
  default with `AsTracking()` where updates are intended.
- **Trade-offs:** no automatic fix-up of navigation properties (use the identity-resolution variant if the graph is needed);
  entities cannot be saved without attaching.

## EF-03 Over-fetching (no projection)

- **Look for:** loading whole entities (all columns, including `varbinary(max)`, `nvarchar(max)`, XML) when a few columns
  are used; `ToList()` then `Select` in memory; `.Include` used only to read one property.
- **Why it hurts:** wide rows increase IO, network transfer and materialisation cost; blobs defeat covering indexes.
- **Confirm:** compare bytes transferred and logical reads for the entity query versus a projected query; check the
  generated `SELECT` column list.
- **Fix:** `.Select(x => new Dto { ... })` evaluated in the database; split rarely used large columns into their own table
  or use table splitting.
- **Trade-offs:** DTO types and mapping code; projections are not tracked.

## EF-04 Include explosion and cartesian products

- **Look for:** several collection `Include`s in one query (`.Include(o => o.Lines).Include(o => o.Payments)`); `Include`
  chains through collections of collections.
- **Why it hurts:** a single SQL join returns the cross product of the related collections: rows = lines x payments per
  order. Data is duplicated across the wire and materialised repeatedly.
- **Confirm:** logged SQL shows multiple `LEFT JOIN`s over collections; row counts returned versus entities needed; EF Core
  logs a warning for multiple collection includes without a query splitting behaviour.
- **Fix:** `AsSplitQuery()` (or `UseQuerySplittingBehavior(QuerySplittingBehavior.SplitQuery)`) for collection includes;
  or project to a DTO with separate narrow queries.
- **Trade-offs:** split queries use several round trips and can see inconsistent data between them unless run in a
  transaction/snapshot; `Skip/Take` with split queries needs a deterministic order.

## EF-05 Client-side evaluation and in-memory filtering

- **Look for:** `AsEnumerable()`, `ToList()`, or a method EF cannot translate placed before `Where`/`OrderBy`/`Take`;
  `Where` using a custom C# method; EF Core 2.x silent client evaluation; `Skip`/`Take` applied after materialising.
- **Why it hurts:** the entire table (or a large intermediate set) is fetched and filtered in the application.
- **Confirm:** logged SQL lacks the predicate; rows returned versus rows used; memory spike.
- **Fix:** write the predicate with translatable expressions; move `ToList()` to the end of the query; use `EF.Functions`
  (for example `EF.Functions.Like`) where appropriate; remove client evaluation.
- **Trade-offs:** translation limits may need a stored procedure, view or raw SQL (`FromSql`).

## EF-06 Unbounded queries and missing pagination

- **Look for:** `ToList()`/`ToListAsync()` with no `Take`; list pages and APIs returning all rows; `Count()` plus load all.
- **Why it hurts:** cost grows with table size; the page may work in development and fail in production.
- **Confirm:** row count of the table (developer-provided), response size, query duration.
- **Fix:** server-side paging with `OrderBy(stable key).Skip().Take()` or keyset pagination
  (`Where(x => x.Id > lastId).OrderBy(x => x.Id).Take(n)`) for deep pages; cap page size.
- **Trade-offs:** `Skip` cost grows with offset (keyset avoids this); total counts need their own query.

## EF-07 SaveChanges in loops and missing batching

- **Look for:** `SaveChanges()`/`SaveChangesAsync()` inside a loop; one `Add` + save per row on import; one `Remove` per id;
  per-row `UPDATE` after loading.
- **Why it hurts:** each save is a transaction and at least one round trip. EF Core batches statements *within* one
  `SaveChanges`, so saving once per row throws that away.
- **Confirm:** count `SaveChanges` calls and SQL commands per request; time at two sizes.
- **Fix:** add all entities then call `SaveChanges` once (or per chunk of a few hundred/thousand); `ExecuteUpdate`/
  `ExecuteDelete` (EF Core 7+) for set-based changes; `SqlBulkCopy` or a bulk library for very large imports.
- **Trade-offs:** one failure rolls back the chunk; bigger transactions hold locks longer; the change tracker grows (clear it
  between chunks).

## EF-08 DbContext lifetime and pooling

- **Look for:** a long-lived or static `DbContext`; one context shared across requests or threads; a new context per
  entity in a loop; huge change trackers because one context lives across a long batch.
- **Why it hurts:** a long-lived context accumulates tracked entities (memory, slow `DetectChanges`) and is not thread-safe.
- **Confirm:** tracked entity count; memory growth during a batch.
- **Fix:** scoped lifetime per request/unit of work; `AddDbContextPool` for high-throughput apps (no per-request state);
  `ChangeTracker.Clear()` between batches.
- **Trade-offs:** pooled contexts must be stateless; do not hold request state in the context.

## EF-09 Compiled queries and query-cache misses

- **Look for:** very hot queries built dynamically each call; string-concatenated raw SQL that changes per call (defeats
  plan reuse); `EF.CompileAsyncQuery` absent on a measured hot path; constants where parameters belong.
- **Why it hurts:** EF caches query translations by expression shape; dynamically varying shapes re-translate. Concatenated
  SQL creates a new plan per value.
- **Confirm:** CPU profile showing query compilation; SQL Server plan cache bloat (many single-use plans).
- **Fix:** parameterise; keep query shape stable; `EF.CompileQuery`/`CompileAsyncQuery` for measured hot paths.
- **Trade-offs:** compiled queries are less flexible; use only after measurement.

## EF-10 Row-by-row ADO.NET and DataTable abuse

- **Look for:** a `SqlCommand` executed per item in a loop; `SqlDataAdapter.Fill` of a whole table then `DataTable.Select`
  in a loop; `DataRow` lookups by string column name in inner loops; per-row `ExecuteScalar` to fetch lookups.
- **Why it hurts:** round trips per row (as GEN-02); `DataTable.Select` is a linear scan per call (O(n^2) in a loop).
- **Confirm:** count commands per request; profile the loop.
- **Fix:** one set-based command (join or `IN`/table-valued parameter), `SqlBulkCopy` for inserts, a dictionary for lookups,
  ordinals (`GetOrdinal` once) instead of repeated name lookups, `SqlDataReader` streaming instead of `DataTable` for large reads.
- **Trade-offs:** table-valued parameter types require DDL; behaviour on partial failure.

## EF-11 Connection handling

- **Look for:** a `SqlConnection` not disposed (no `using`), connections opened early and held across slow work (HTTP calls,
  file I/O), connections opened per row, `Pooling=false`, long transactions spanning user interaction, pool size left tiny
  with high concurrency.
- **Why it hurts:** leaks and long holds exhaust the pool; requests wait for a connection (timeout `Max pool size reached`).
- **Confirm:** SQL Server `sys.dm_exec_sessions` count per application; `SqlClient` pool counters/EventCounters; exception
  text about pool exhaustion.
- **Fix:** open late, close early with `using`/`await using`; keep the connection scope to the data access only; fix leaks
  first, then size the pool deliberately.
- **Trade-offs:** a larger pool moves pressure to the database; scope changes can affect transaction boundaries.

## EF-12 Parameter types and implicit conversions

- **Look for:** `AddWithValue` with strings against `varchar` columns (sends `nvarchar`); `DbType`/size not set; passing
  `DateTime` where the column is `date`; EF model with `string` property mapped to `nvarchar` while the column is `varchar`
  (missing `.IsUnicode(false)`/`HasColumnType`).
- **Why it hurts:** a parameter of higher data-type precedence forces `CONVERT_IMPLICIT` on the column, making the predicate
  non-sargable (scan instead of seek) and may produce plan warnings.
- **Confirm:** execution plan warning `CONVERT_IMPLICIT` and a scan on the predicate; compare logical reads after matching
  types. See `sql-server.md` SQL-03.
- **Fix:** explicit `SqlParameter` with `SqlDbType` and length; EF `HasColumnType("varchar(50)")`/`IsUnicode(false)`.
- **Trade-offs:** model-to-schema coupling.

## EF-13 Other EF Core points to check

- **`Contains` with huge lists** generates large `IN`/`OPENJSON`; chunk or use a temp/table-valued approach.
- **`Count()` for paging** runs an extra query; avoid on every request if not displayed.
- **Raw SQL with string concatenation** is both a security and plan-cache problem; use parameters (`FromSql` interpolation is parameterised).
- **`DetectChanges` cost** on large tracked sets: reduce tracked entities, or disable auto-detect around bulk adds.
- **EF6 (.NET Framework):** same patterns apply; `AsNoTracking`, `Include`, and no equivalent of `AsSplitQuery` (use separate queries);
  `AddRange` still calls `DetectChanges` per call.
