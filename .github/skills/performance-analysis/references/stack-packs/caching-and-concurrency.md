# Stack pack: caching-and-concurrency

Load when the journey reads data that changes slowly, serves many concurrent users, uses locks, static state, background jobs, queues or
shared resources. Pair with `dotnet-aspnetcore.md` (DN-09, DN-13) for API specifics. Caching advice is dangerous when wrong: every cache
recommendation must state the staleness and the key.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: caching-and-concurrency`; categories `Caching` or `Concurrency`.

---

## CC-01 Missing cache on read-mostly data

- **Look for:** lookup tables, configuration, reference data, permission sets and rendered fragments read from the database on every
  request; the same query appearing in several requests of one journey; "per request" services that reload static data.
- **Why it hurts:** repeated identical work against the slowest tier (the database), plus lock and IO contention there.
- **Confirm:** statements per request and their data change rate (ask the developer how often the data changes); hit-rate estimate from a trial.
- **Fix:** in-process cache (`IMemoryCache`) with explicit expiry, or a distributed cache for multi-instance; cache immutable lookups at
  start-up; HTTP/output caching for anonymous GET pages; key by everything that changes the result (culture, role, tenant).
- **Trade-offs:** staleness; memory; per-instance caches diverge on scale-out; invalidation complexity.

## CC-02 Unsafe or unbounded cache

- **Look for:** a cache with no size limit or expiry; keys built from user input (unbounded key space); per-user results under a shared key
  (data leak); caching `null`/errors; static `Dictionary` used as a cache across requests (also thread-unsafe).
- **Why it hurts:** unbounded growth leads to memory pressure and eventual failure; shared keys leak data between users.
- **Confirm:** memory trend and cache entry counts; code review of key construction.
- **Fix:** size limits and expiry, bounded key space, separate keys for personalised content, `ConcurrentDictionary`/`MemoryCache` with eviction.
- **Trade-offs:** a smaller cache lowers the hit ratio.

## CC-03 Cache stampede

- **Look for:** `if (!cache.TryGetValue(...)) { value = ExpensiveCall(); cache.Set(...); }` on a hot key with many concurrent callers;
  `ConcurrentDictionary.GetOrAdd(key, factory)` where the factory is expensive (it may run more than once).
- **Why it hurts:** when an entry expires or is cold, every concurrent request runs the expensive factory at once, spiking the dependency.
- **Confirm:** dependency call counts at expiry boundaries; concurrent identical queries in a trace.
- **Fix:** single-flight per key (`Lazy<Task<T>>`, a per-key semaphore), `HybridCache` (.NET 9+) which coalesces concurrent requests; stagger
  expirations; serve stale while refreshing.
- **Trade-offs:** extra code and per-key lock state; stale-while-revalidate returns older data briefly.

## CC-04 Lock contention and coarse locking

- **Look for:** one lock guarding an entire cache or service; I/O inside the lock; `lock(this)`/`lock(typeof(...))`; `Mutex` per request;
  serialised access to a shared resource such as a single connection or file; `static` mutable state shared by requests.
- **Why it hurts:** concurrency collapses to one request at a time in the critical section; latency rises sharply as concurrency rises.
- **Confirm:** lock contention counters/events; throughput that does not scale with concurrency in a load test.
- **Fix:** narrow the critical section; partition the lock (per key); concurrent collections; immutable data swapped atomically;
  `SemaphoreSlim` with `WaitAsync` for async code.
- **Trade-offs:** subtle concurrency bugs; thorough parallel tests are needed.

## CC-05 Shared mutable state and thread-safety defects that cost time

- **Look for:** non-thread-safe collections (`Dictionary`, `List`) mutated from several threads; a `static` `DateTime`/`Random`/formatter shared
  unsafely; race conditions guarded by retries.
- **Why it hurts:** corrupted structures cause infinite loops/high CPU in `Dictionary` or crashes; defensive locking serialises work.
- **Confirm:** CPU spikes with threads inside `Dictionary.FindEntry` in stack samples; review of shared state.
- **Fix:** `ConcurrentDictionary`, `Interlocked`, immutable snapshots, per-request instances.
- **Trade-offs:** concurrent collections are slower than non-thread-safe ones in single-threaded paths.

## CC-06 Thundering herd on startup and scheduled work

- **Look for:** jobs scheduled at the same instant on every instance (cron-like timers at :00); all instances warming caches at start-up;
  background loops without jitter or leader election.
- **Why it hurts:** synchronised bursts overload the database or dependency at the same moment.
- **Confirm:** load graph on the dependency at the scheduled time; instance count multiplied by job cost.
- **Fix:** jitter, single-instance execution (distributed lock/leader election or a queue-triggered worker), staggered warm-up.
- **Trade-offs:** coordination infrastructure; delayed jobs.

## CC-07 Background work competing with user traffic

- **Look for:** long-running imports/reports/batch loops in the same process and database as the interactive app, with no throttling,
  low priority or off-peak scheduling; batch updates that hold locks.
- **Why it hurts:** CPU, memory, connection pool and lock contention shared with interactive users.
- **Confirm:** correlate latency or blocking with the job window (job logs, wait statistics).
- **Fix:** move to a separate worker or schedule off-peak; throttle with batch size and delay; use smaller transactions.
- **Trade-offs:** job completes later; more moving parts.

## CC-08 Connection pool and thread pool sizing

- **Look for:** default `Max Pool Size` (100) with many instances and high concurrency; `ThreadPool.SetMinThreads` absent where bursts
  of blocking work exist (a symptom, not a cure); many instances x pool size exceeding the database connection limit.
- **Why it hurts:** requests queue for a connection or a thread, or the database reaches its session limit.
- **Confirm:** pool exhaustion exceptions, `sys.dm_exec_sessions` counts per host, pool counters.
- **Fix:** fix leaks and blocking first (EF-11, DN-01); size the pool from measured peak concurrency; consider connection multiplexing at the proxy.
- **Trade-offs:** larger pools shift load to the database; raising minimum threads hides, rather than removes, blocking.
