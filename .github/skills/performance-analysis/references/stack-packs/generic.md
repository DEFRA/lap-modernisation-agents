# Stack pack: generic (technology-agnostic patterns)

Load this pack for **every** analysis, and as the only pack when the stack cannot be identified.
It describes algorithmic and architectural patterns that cost time or memory in any language.

## Unknown-stack rule (mandatory)

If stack detection could not identify the language, framework or data store (`stackDetected` empty or
all `Unknown`), then:

1. Use only the patterns in this file. Do not apply framework-specific advice you cannot verify.
2. Label every finding `stackPack: generic` and `confidence: Suspected-needs-measurement`. The toolkit
   rejects `Confirmed-in-code` on generic findings while the stack is unknown.
3. Phrase the recommendation as a technique, not an API call, and say plainly that the stack is
   unknown and the reader must map the technique to their framework.
4. Add "Technology stack" to the missing inputs. The report states this limit at the top.

If the stack is known, generic findings may be `Confirmed-in-code` when the mechanism is visible in
the cited lines (for example a loop that executes a query), because the evidence is the code itself.

Each pattern: **Look for** (what to grep/read), **Why it hurts**, **Confirm by measuring**,
**Standard fix**, **Trade-offs**.

---

## GEN-01 Nested loops over collections (quadratic work)

- **Look for:** a loop inside a loop over two collections; `contains`/`indexOf`/`find` on a list inside a
  loop; matching two lists by scanning one for each item of the other; string search in a loop.
- **Why it hurts:** work grows with n x m. 1,000 x 1,000 is a million comparisons; 100,000 x 100,000 is
  ten billion. Cost is invisible with test data and dominant with production data.
- **Confirm:** a benchmark or profiler sample at two data sizes (n and 10n). Quadratic growth shows as
  roughly 100x time for 10x data. Do not state a figure that was not measured.
- **Fix:** build a hash set or dictionary keyed by the join key once (O(n + m)), or sort both sides and
  merge. Move the join to the database when both sides come from it.
- **Trade-offs:** extra memory for the index; key equality and null handling must match the old logic.

## GEN-02 I/O inside a loop (N+1 and friends)

- **Look for:** a database call, HTTP call, file read, cache call or message publish inside a loop,
  including calls hidden in a method invoked per item, a property getter, or a lazy-loading navigation.
- **Why it hurts:** each call pays a fixed round trip (network, parse, auth, queueing) regardless of how
  little data it returns. 1 + N calls take N round trips.
- **Confirm:** count the calls per request (SQL profiler, query log, distributed trace span count, HTTP
  client metrics) at two data sizes. A count that grows with the data confirms it.
- **Fix:** fetch the whole set in one call (set-based query, `IN` list, join, bulk endpoint, batch API),
  then join in memory by key.
- **Trade-offs:** larger single payload and memory; very large `IN` lists need chunking; error handling
  per item must be preserved.

## GEN-03 Repeated work (recomputation and repeated queries)

- **Look for:** an invariant computed inside a loop; the same lookup/query executed on every request with
  rarely changing data; the same value derived several times in one request; configuration or
  reference data read from storage each time.
- **Why it hurts:** identical work is paid on every iteration or request.
- **Confirm:** call counts or profiler hot spots for the repeated call; cache hit potential from the
  data's change rate.
- **Fix:** hoist invariants out of the loop; memoise within the request; cache read-mostly data with an
  explicit expiry and size limit.
- **Trade-offs:** staleness; invalidation complexity; memory. Never cache per-user data under a shared key.

## GEN-04 Unbounded growth (results, collections, logs, caches)

- **Look for:** queries without a limit; collections appended to for the process lifetime; caches without
  expiry or size bound; per-request data kept in static fields; unbounded queues or retry lists.
- **Why it hurts:** cost and memory grow with data volume and uptime; failures appear only after weeks.
- **Confirm:** memory trend over time (counters, dump comparison); result-set sizes in production data.
- **Fix:** add paging/limits, expiry and size caps, bounded queues; stream instead of buffering.
- **Trade-offs:** callers must handle partial results and paging; eviction can cause cache misses.

## GEN-05 Missing batching and bulk operations

- **Look for:** one insert/update/delete/send per item in a loop; one commit per item; one message per
  item where the target supports batches.
- **Why it hurts:** per-item round trips, per-item transaction overhead and log flushes.
- **Confirm:** count round trips and commits per request; time the loop at two sizes.
- **Fix:** use the target's bulk or batch facility, or one set-based statement; commit per batch.
- **Trade-offs:** a failing item can fail the batch; decide the partial-failure behaviour explicitly;
  larger transactions hold locks longer.

## GEN-06 Chatty protocols

- **Look for:** several sequential remote calls to the same service to build one response; a client that
  fetches a list and then each detail; sequential calls that are independent of each other.
- **Why it hurts:** latency adds up call by call; sequential independent calls cannot overlap.
- **Confirm:** trace the journey and sum the spans; compare time in remote calls with total time.
- **Fix:** coarser-grained endpoint or batch call; run independent calls concurrently; cache stable results.
- **Trade-offs:** bigger payloads; concurrency raises load on the dependency; contract change.

## GEN-07 Hot-path allocation and string building

- **Look for:** string concatenation in a loop; building large objects per item; repeated parsing or
  compiling (regex, templates, serializers) inside a loop; copying large collections to filter them.
- **Why it hurts:** allocation and copying create garbage and CPU work proportional to loop size.
- **Confirm:** allocation profile or GC counters under realistic load; benchmark of the hot method.
- **Fix:** use a builder/buffer, compile or create once and reuse, filter lazily or in place.
- **Trade-offs:** readability; shared reusable objects must be thread-safe.

## GEN-08 Missing index, by analogy (any data store)

- **Look for:** filters, joins and sort keys on fields with no index/key in the schema or collection
  definition; lookups by a non-primary field in a hot path.
- **Why it hurts:** the store scans every record to find matches; cost grows with table size.
- **Confirm:** the store's explain/plan output or slow-query log for the exact query, on production-sized data.
- **Fix:** add an index covering the filter and sort columns in selectivity order for that store.
- **Trade-offs:** slower writes and more storage; verify the planner uses it.

## GEN-09 Fetch everything, filter in memory

- **Look for:** load-all followed by filter/sort/page in application code; `SELECT *` then a loop to pick rows.
- **Why it hurts:** transfers and materialises rows that are discarded; memory and network scale with the
  table, not the result.
- **Confirm:** rows returned versus rows used; payload size and memory in a trace.
- **Fix:** push the predicate, projection, sort and paging into the data store query.
- **Trade-offs:** logic moves to the query language; test equivalence of edge cases (nulls, culture, case).

## GEN-10 Long work in the request path

- **Look for:** report/PDF/email/export generation, large imports or third-party calls executed inline in a
  request handler; waiting on slow dependencies without a timeout.
- **Why it hurts:** holds a worker for the full duration; under load the pool is exhausted and unrelated
  requests queue.
- **Confirm:** request duration percentiles by route; concurrent-request and queue metrics.
- **Fix:** queue the work and return an acknowledgement or status link; add timeouts and bulkheads.
- **Trade-offs:** asynchronous UX, job storage, retry and failure handling.

## GEN-11 Missing pagination

- **Look for:** list screens and endpoints returning every row; export-style queries bound to a grid.
- **Why it hurts:** query, transfer, serialisation and rendering all scale with the full table.
- **Confirm:** row counts for the production table; response size in the network trace.
- **Fix:** server-side paging with a stable sort key (keyset for deep pages); cap page size.
- **Trade-offs:** UI changes; total counts can be costly (see the stack pack for the data store).

## GEN-12 Serialisation points

- **Look for:** one global lock around work that could run in parallel; single-threaded processing of
  independent items; a shared connection or resource used by every request.
- **Why it hurts:** throughput is capped by the serial section; latency rises under concurrency.
- **Confirm:** lock-wait and thread-state profiling under a concurrent load test.
- **Fix:** narrow the critical section, partition the lock, use concurrent structures or per-key locking.
- **Trade-offs:** concurrency bugs; harder reasoning and testing.
