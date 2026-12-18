# Stack pack: sql-server (T-SQL, stored procedures, indexes, execution plans)

Load when SQL Server or Azure SQL / RDS SQL Server is the data store: `.sql` scripts, stored procedures, views, EF/ADO.NET
queries against SQL Server. Check the compatibility level and version (features such as batch mode on rowstore, Query Store
and parameter-sensitive plan optimisation depend on it). The analysis is static plus pasted evidence: **never connect to a
database and never ask for credentials**; the developer pastes plans, statistics and DMV output.
Related: `.github/skills/db-migration/performance-tuning/SKILL.md` (post-migration tuning, service tiers, `explain-analyse.sql`)
for cloud-tier and migration questions. Primary guidance: Microsoft Learn, *SQL Server index design guide*, *Query
processing architecture guide*, *Monitor and tune for performance*, *Execution plans*.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: sql-server`.

---

## How to derive index findings from the DDL (do this before claiming a missing index)

1. Collect index definitions from the DDL scripts (`CREATE TABLE ... PRIMARY KEY/UNIQUE`, `CREATE [UNIQUE] [CLUSTERED|NONCLUSTERED]
   INDEX`, `INCLUDE`, filtered `WHERE`). Build a table: table, index name, key columns in order, included columns, unique, filtered.
2. For the code path, collect every query on each table: predicates (`WHERE`, `JOIN ... ON`), `ORDER BY`, `GROUP BY`,
   `DISTINCT`, and columns returned. Include EF LINQ by reading the expression (or the logged SQL if pasted).
3. For each predicate/join/sort, ask: is there an index whose **leading key column** matches the equality predicate, followed by
   range then sort columns (equality, then range, then order-by)? Foreign-key columns used in joins are not indexed
   automatically in SQL Server.
4. A **missing index** finding cites the query lines, the table and the DDL lines proving no suitable index exists
   (quote the full index list for that table in the excerpt or `howToConfirm`), and proposes a specific key/INCLUDE list.
5. An **unused/duplicate/overlapping index** finding needs both sides: DDL showing the redundancy (same leading keys) and,
   for "unused", `sys.dm_db_index_usage_stats` output from the developer (usage stats reset on restart; never call an
   index unused from DDL alone; label `Suspected-needs-measurement`).
6. State the write cost: each index adds maintenance to INSERT/UPDATE/DELETE and storage. Mention the table's write rate if known.
7. The "missing index" hints in plans/DMVs are suggestions from one query; merge with existing indexes rather than accepting
   them literally.

---

## SQL-01 Missing or unsuitable index

- **Look for:** filters/joins/sorts on columns with no matching leading index key (method above); foreign-key columns without
  an index; composite index in the wrong column order for the query; a clustered index key unrelated to access paths.
- **Why it hurts:** the engine scans the clustered index/heap (reads every page) instead of seeking; cost grows with table size.
- **Confirm:** actual execution plan showing Table/Clustered Index Scan with a predicate on that column; `SET STATISTICS IO ON`
  (logical reads vs table size); after adding the index in a test environment, compare logical reads and duration.
- **Fix:** `CREATE NONCLUSTERED INDEX ... (equality cols, range cols) INCLUDE (selected cols)`; consider filtered indexes for
  skewed or sparse predicates.
- **Trade-offs:** write overhead, storage, locking during build (use `ONLINE = ON` where the edition allows); too many indexes.

## SQL-02 Non-sargable predicates (functions on columns)

- **Look for:** `WHERE YEAR(OrderDate) = @y`, `CONVERT(varchar, col, ...) = ...`, `LEFT(col, 3) = 'ABC'`,
  `ISNULL(col, 0) = ...`, `col + 1 = ...`, `UPPER(col) = ...`, `DATEDIFF(...) < n` on the column side, `LIKE '%x'`.
- **Why it hurts:** the function must run for every row, so an index on the column cannot be used for a seek.
- **Confirm:** plan shows Scan with a computed predicate; logical reads close to the full table.
- **Fix:** rewrite as a range on the bare column (`OrderDate >= @start AND OrderDate < @end`), compare against the converted
  parameter instead of the column, or add a persisted computed column with an index when the expression is unavoidable.
- **Trade-offs:** rewriting must preserve semantics (time portions, nulls, collation); computed columns add storage.

## SQL-03 Implicit conversions

- **Look for:** comparing `varchar` columns to `nvarchar` parameters/literals (`N'...'`), `int` columns to `varchar` values,
  joins between columns of different types, `AddWithValue` strings from .NET, EF `string` to `varchar` mapping.
- **Why it hurts:** data-type precedence converts the lower-precedence side. If that is the column, the predicate becomes
  non-sargable (scan) and can cost CPU on every row. With some collations the conversion is on the column even for seeks.
- **Confirm:** plan warning `CONVERT_IMPLICIT` and the predicate text `CONVERT_IMPLICIT(...)` over the column; logical reads.
- **Fix:** make the parameter or column types match (explicit `SqlDbType.VarChar`, EF `IsUnicode(false)`/`HasColumnType`,
  align join column types in the schema).
- **Trade-offs:** column type changes are a schema change with data-migration risk; fixing the parameter is cheaper.

## SQL-04 SELECT *, wide rows and over-fetching

- **Look for:** `SELECT *` in procedures/views/queries; returning LOB columns (`varbinary(max)`, `nvarchar(max)`, XML) that the
  caller ignores; very wide tables (dozens of columns) read for two columns.
- **Why it hurts:** more pages read, more bytes sent, covering indexes impossible, schema changes silently change the result.
- **Confirm:** result-set size and logical reads versus a column-limited query; LOB reads in IO statistics (`lob logical reads`).
- **Fix:** list only needed columns; move rarely read LOBs to a side table; add `INCLUDE` columns for hot queries.
- **Trade-offs:** callers depending on all columns must be updated; more explicit SQL to maintain.

## SQL-05 Key lookups and covering indexes

- **Look for:** a nonclustered index seek followed by many lookups to the clustered index to fetch extra columns (plan shows
  Key Lookup/RID Lookup with a high execution count); selective-looking queries that read far more pages than rows returned.
- **Why it hurts:** each lookup is a random read; for thousands of rows it costs more than scanning.
- **Confirm:** plan operator "Key Lookup" with *Number of Executions* in the thousands; `STATISTICS IO` reads on the table.
- **Fix:** add the missing selected columns to the index with `INCLUDE`, keeping key columns minimal.
- **Trade-offs:** larger index, more write overhead; do not include every column.

## SQL-06 Cursors and row-by-row (RBAR) loops

- **Look for:** `DECLARE ... CURSOR`, `WHILE` loops with `FETCH`, or a `WHILE @i <= @max` loop that executes a statement per
  row; an `UPDATE`/`INSERT` per iteration; per-row calls to other stored procedures.
- **Why it hurts:** the engine optimises sets, not rows. Each iteration repeats statement overhead and often a seek, so the cost
  is rows x per-statement overhead; locks/log writes repeat per row.
- **Confirm:** `STATISTICS IO/TIME` or Extended Events statement counts; rows processed versus statements executed.
- **Fix:** one set-based `UPDATE ... FROM ... JOIN`, `INSERT ... SELECT`, `MERGE` (with care) or window functions
  (`SUM() OVER`, `ROW_NUMBER`) in a single statement.
- **Trade-offs:** logic with per-row branching needs `CASE` or staged set operations; large single statements enlarge
  transactions and log use, so batch (`TOP (n)` loops) when updating millions of rows.

## SQL-07 Scalar user-defined functions and multi-statement TVFs

- **Look for:** `dbo.fn_Something(col)` in the `SELECT`/`WHERE`/`JOIN` of large queries; multi-statement table-valued functions
  used in joins.
- **Why it hurts:** a scalar UDF executes once per row and blocks parallelism (before SQL Server 2019 scalar UDF inlining, and
  when inlining is not possible); multi-statement TVFs have fixed cardinality estimates (1 or 100 rows) giving bad plans.
- **Confirm:** plan shows the function called per row; `sys.dm_exec_function_stats`; compare with the logic inlined.
- **Fix:** inline the expression, convert to an inline table-valued function (`RETURNS TABLE AS RETURN SELECT`), or rely on
  scalar UDF inlining (SQL Server 2019+, compat level 150+) after checking `is_inlineable`.
- **Trade-offs:** duplicated logic if inlined manually; inline TVF semantics differ slightly.

## SQL-08 Table variables versus temp tables

- **Look for:** `DECLARE @t TABLE` holding thousands or more rows, joined to large tables.
- **Why it hurts:** table variables have no column statistics (older versions estimate one row; deferred compilation from
  SQL Server 2019 improves the row count but still no value statistics), leading to nested-loop plans that explode with many rows.
- **Confirm:** estimated versus actual rows on the table-variable operator in the actual plan.
- **Fix:** use `#temp` tables for larger sets (statistics, indexes), or add `OPTION (RECOMPILE)` where appropriate.
- **Trade-offs:** temp tables cause recompilations and tempdb use; table variables are fine for small sets.

## SQL-09 Parameter sniffing

- **Look for:** one stored procedure serving very different parameter values (for example an `@CustomerId` where a few
  customers own most rows); plans that are good for some values and terrible for others; `OPTION (RECOMPILE)` or
  `OPTIMIZE FOR` absent in a proc with a skewed key; "works after restart/recompile".
- **Why it hurts:** the plan compiled for the first sniffed value is cached and reused for all values.
- **Confirm:** Query Store (multiple plans per query), plan XML `ParameterCompiledValue` versus `ParameterRuntimeValue`,
  estimated versus actual rows mismatch; execution time varying by parameter.
- **Fix:** options in order of preference: better indexes/statistics, `OPTION (RECOMPILE)` for infrequent expensive queries,
  `OPTIMIZE FOR UNKNOWN`/`OPTIMIZE FOR (@p = value)`, split the procedure by value class, Parameter Sensitive Plan
  optimisation (SQL Server 2022, compat level 160), Query Store hints. Do not use local-variable copying blindly.
- **Trade-offs:** recompile costs CPU per execution; `OPTIMIZE FOR UNKNOWN` can give an average-but-mediocre plan.

## SQL-10 OR conditions and leading-wildcard LIKE

- **Look for:** `WHERE a = @a OR b = @b`; "catch-all" procedures `WHERE (@a IS NULL OR a = @a) AND (@b IS NULL OR b = @b)`;
  `LIKE '%text'` or `LIKE '%text%'` on large tables.
- **Why it hurts:** one plan must serve every parameter combination, so seeks are not chosen; a leading wildcard cannot use an
  index seek.
- **Confirm:** scan operators in the actual plan on the catch-all predicate; logical reads independent of which parameters are set.
- **Fix:** `OPTION (RECOMPILE)` for catch-all search procedures, dynamic SQL built with `sp_executesql` and parameters, or `UNION ALL`
  of seekable branches; full-text search or a trailing-wildcard design for text search.
- **Trade-offs:** dynamic SQL needs strict parameterisation (SQL injection) and more testing; full-text adds infrastructure.

## SQL-11 DISTINCT, ORDER BY and UNION misuse

- **Look for:** `SELECT DISTINCT` hiding a duplicate-producing join; `UNION` where `UNION ALL` is correct; `ORDER BY` in
  subqueries/views with no `TOP`; sorting large sets that the caller re-sorts; `GROUP BY` on many wide columns.
- **Why it hurts:** DISTINCT/UNION add sort or hash-aggregate steps (memory grants, tempdb spills); redundant sorts waste CPU.
- **Confirm:** plan shows Sort / Hash Match (Aggregate) with a spill warning; memory grant in plan properties.
- **Fix:** fix the join to remove duplicates (use `EXISTS` for semi-joins); `UNION ALL` when duplicates cannot occur; sort once at
  the end; support required sort with an index.
- **Trade-offs:** changing DISTINCT/UNION changes results if duplicates actually exist; verify with data.

## SQL-12 Pagination (OFFSET/FETCH and keyset)

- **Look for:** `OFFSET @n ROWS FETCH NEXT @m ROWS ONLY` with deep offsets; `ROW_NUMBER() OVER (...)` over the whole table
  then filter; `TOP` without `ORDER BY`; a total `COUNT(*)` run for every page.
- **Why it hurts:** the engine reads and discards all skipped rows; cost grows with the page number. Sorting without a
  supporting index sorts the entire result for every page.
- **Confirm:** logical reads for page 1 versus a deep page; plan Sort operator on the paging key.
- **Fix:** index the sort key (unique tie-breaker such as the primary key); keyset pagination
  (`WHERE (SortKey, Id) > (@lastSort, @lastId) ORDER BY SortKey, Id`) for deep paging; cache or approximate totals.
- **Trade-offs:** keyset does not support jumping to an arbitrary page; the UI contract changes.

## SQL-13 Locking, blocking and transaction scope

- **Look for:** transactions wrapping reads and external calls; `BEGIN TRAN` early with slow work inside; long-running updates
  with no batching; `SERIALIZABLE`/`HOLDLOCK`; `UPDLOCK` everywhere; `NOLOCK` used to mask blocking (dirty and
  missing/duplicate reads); lock escalation on large updates; missing `SET NOCOUNT ON` in procs (extra chatter).
- **Why it hurts:** writers block readers and other writers; the queue grows under concurrency and the user sees timeouts.
- **Confirm:** `sys.dm_tran_locks`, `sys.dm_os_waiting_tasks`, blocked process report, wait statistics (`LCK_M_*`), deadlock
  graphs from `system_health`.
- **Fix:** shorten transactions (no user/network waits inside), batch large changes, index to reduce rows locked, consider
  `READ_COMMITTED_SNAPSHOT` (database setting) instead of `NOLOCK`, consistent object access order to avoid deadlocks.
- **Trade-offs:** RCSI adds tempdb version-store load and changes read semantics; batching complicates atomicity.

## SQL-14 Statistics and cardinality

- **Look for:** large estimated-versus-actual row differences; very large tables with `AUTO_UPDATE_STATISTICS` off or
  a maintenance plan that never updates statistics; ascending-key columns queried for the newest rows.
- **Why it hurts:** bad estimates produce wrong join types, memory grants and index choices.
- **Confirm:** plan estimated/actual rows; `sys.dm_db_stats_properties` (last updated, modification counter) from the developer.
- **Fix:** update statistics (with sample as needed), enable async auto update for large tables, review compatibility level and
  cardinality estimator behaviour, multi-column statistics where columns are correlated.
- **Trade-offs:** statistics updates cost IO; do not rebuild indexes nightly out of habit.

## SQL-15 Unused, duplicate and overlapping indexes

- **Look for:** two indexes with the same key columns, or one whose keys are a left-prefix of another with no additional
  uniqueness; indexes named for features that no longer exist; many indexes on a write-heavy table.
- **Why it hurts:** every write updates every index; storage and backup/maintenance time grow; the optimiser has more choices to get wrong.
- **Confirm:** DDL for duplicates (static). For unused: `sys.dm_db_index_usage_stats` (reads vs updates) over a representative
  period including month-end; never drop based on DDL alone.
- **Fix:** drop or merge redundant indexes after confirming usage and constraints (unique/FK dependencies).
- **Trade-offs:** an "unused" index may serve a rare report; test and keep a rollback script.

## SQL-16 Clustered key and fragmentation

- **Look for:** random `uniqueidentifier` (`NEWID()`) clustered primary keys on write-heavy tables; wide clustered keys
  (copied into every nonclustered index); heaps (no clustered index) on large tables with updates/deletes.
- **Why it hurts:** random inserts split pages (fragmentation, more IO); wide keys bloat all indexes; heaps accumulate forwarded
  records.
- **Confirm:** `sys.dm_db_index_physical_stats` (fragmentation, page density), page splits/sec counters.
- **Fix:** `NEWSEQUENTIALID()` or an ascending surrogate key, narrow clustered key, cluster on the dominant access path.
- **Trade-offs:** key changes are invasive; fragmentation matters less on SSD/cloud storage than page density and splits.

## SQL-17 Subquery and set-logic traps

- **Look for:** `NOT IN (subquery)` where the subquery can return NULL (wrong results and poor plans); `IN (SELECT ...)` over
  large sets where `EXISTS` is clearer; correlated subqueries in the `SELECT` list per row; `COUNT(*)` to test existence;
  views nested several layers deep; `OUTER APPLY` with expensive functions per row.
- **Why it hurts:** correlated per-row evaluation scales with outer rows; nested views hide the real cost and can defeat predicate
  pushdown.
- **Confirm:** plan Nested Loops with a high inner-side execution count; row counts.
- **Fix:** `NOT EXISTS`/`EXISTS`, join to pre-aggregated derived tables, `APPLY` only when needed, flatten view layers.
- **Trade-offs:** rewrites must keep NULL semantics.

## SQL-18 Triggers and row-by-row audit

- **Look for:** triggers that loop or assume a single row (`SELECT @x = col FROM inserted`); triggers calling procedures per
  row; audit tables written per row from application loops.
- **Why it hurts:** hidden work on every write, executed once per statement but often written row by row.
- **Confirm:** actual plan of the DML includes trigger operators; duration with the trigger disabled in a test environment.
- **Fix:** make triggers set-based; move auditing to temporal tables or change tracking where suitable.
- **Trade-offs:** behaviour must stay equivalent for audit/compliance.

---

## Reading pasted evidence (text or XML)

**`SET STATISTICS IO ON` output** (per table): *Scan count*, *logical reads* (8 KB pages from cache; the primary comparison
metric), *physical reads*, *read-ahead reads*, *lob logical reads*. Compare before and after on the same data. A large logical-read
count for a small result is the signal; do not quote it as "seconds".

**`SET STATISTICS TIME ON`**: *CPU time* versus *elapsed time*. High elapsed with low CPU suggests waiting (locks, IO, memory
grant); CPU close to elapsed suggests compute-bound work.

**Execution plan (XML showplan or graphical text)**, check in this order:
1. Operators with the highest cost share and the thickest data flows; compare *Estimated* and *Actual* number of rows (large gaps
   mean bad statistics or sniffing).
2. Scan vs Seek on large tables; Key/RID Lookup *Number of Executions*.
3. Nested Loops where the inner side runs thousands of times; Hash Match or Sort with a spill-to-tempdb warning.
4. Warnings on operators: `CONVERT_IMPLICIT`, missing join predicate, excessive/insufficient memory grant, no statistics.
5. Parallelism operators (and `CXPACKET`/`CXCONSUMER` waits) and `NonParallelPlanReason`.
6. The *Missing Index* element: treat as a hint to compare with existing indexes (SQL-01 step 7), not an instruction.

Quote the plan fragment you relied on in `excerpt` (with `sourceRef.path` = the evidence file) and label the finding
`Confirmed-in-code` only if the code shows the cause. A plan alone proves the symptom, not which application path produced it.
