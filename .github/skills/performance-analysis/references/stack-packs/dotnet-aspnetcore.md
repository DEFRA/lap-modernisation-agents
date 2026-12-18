# Stack pack: dotnet-aspnetcore (ASP.NET Core / modern .NET)

Load when the project is ASP.NET Core (Razor Pages, MVC, Web API, minimal APIs, Blazor Server) on .NET 6+.
Check the target framework in the `.csproj` first: some advice below depends on the version (stated per item).
Primary guidance: Microsoft Learn, *ASP.NET Core performance best practices*; *.NET performance* articles.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: dotnet-aspnetcore` and name the pattern in `antiPattern`.

---

## DN-01 Sync-over-async and ThreadPool starvation

- **Look for:** `.Result`, `.Wait()`, `.GetAwaiter().GetResult()`, `Task.WaitAll` on tasks inside request handling,
  page handlers, middleware, filters, constructors, or services called from them.
- **Why it hurts:** the request thread blocks while the awaited operation needs another pool thread to complete. Under
  concurrency the pool runs out of free threads; the runtime injects new threads slowly, so latency spikes and requests
  queue even though CPU is low.
- **Confirm:** `dotnet-counters` (`ThreadPool Queue Length`, `ThreadPool Thread Count`, `Monitor Lock Contention Count`)
  during a concurrent load test; `dotnet-stack` or a dump showing many threads blocked in `Wait`.
- **Fix:** make the call chain async end to end (`async Task<IActionResult>`, `await`), use the async API of the library
  (`ToListAsync`, `ReadAsAsync`, `SendAsync`).
- **Trade-offs:** the change ripples up the call chain (interfaces, overrides); async adds a small state-machine cost, so do
  not convert pure CPU-bound, non-blocking methods.

## DN-02 Blocking I/O inside async code

- **Look for:** `File.ReadAllText`, `StreamReader.ReadToEnd`, `Thread.Sleep`, synchronous EF calls (`ToList`, `SaveChanges`),
  `HttpClient.Send` or `WebClient` inside request handling in an async method.
- **Why it hurts:** the same starvation mechanism as DN-01; the method is async but still holds a thread.
- **Confirm:** as DN-01; CPU profile with thread time showing waits in I/O calls.
- **Fix:** use `*Async` APIs (`File.ReadAllTextAsync`, `ToListAsync`, `await Task.Delay`).
- **Trade-offs:** none significant; verify the library offers a true async path (not a wrapper around a blocking call).

## DN-03 Task.Run misuse and fire-and-forget

- **Look for:** `Task.Run(() => SomeSyncWork())` inside controllers/handlers; `await Task.Run(...)` around async or
  I/O-bound work; un-awaited tasks started in a request that capture scoped services (`DbContext`, `HttpContext`).
- **Why it hurts:** on ASP.NET Core the request already runs on a pool thread. `Task.Run` adds scheduling cost and moves
  work to another pool thread, with no throughput gain; un-awaited work outlives the scope and may fail or race.
- **Confirm:** thread-pool counters under load; compare throughput with the `Task.Run` removed.
- **Fix:** call the work directly (await real async I/O). For genuinely long background work use a hosted
  `BackgroundService` with a queue (for example `System.Threading.Channels`), creating a new DI scope per job.
- **Trade-offs:** background processing changes the user experience (acknowledge now, complete later) and needs retry and
  failure handling.

## DN-04 ConfigureAwait guidance (do not over-report)

- **Look for:** `ConfigureAwait(false)` missing or present.
- **Why it matters:** ASP.NET Core has no `SynchronizationContext`, so `ConfigureAwait(false)` gives no benefit in
  application code. It is recommended in shared libraries that may run under a context (WPF, WinForms, legacy ASP.NET).
- **Rule:** do not raise missing `ConfigureAwait(false)` in an ASP.NET Core app as a performance finding. Raise it only for
  libraries also consumed by UI or classic ASP.NET (see `aspnet-webforms-legacy`).

## DN-05 Allocation-heavy hot paths and string concatenation

- **Look for:** `s += ...` or `string.Concat` in loops; `string.Format`/interpolation in tight loops; `Substring`/`Split`
  per item on large inputs; boxing of value types into `object`; repeated `ToArray()`/`ToList()` copies; `new` objects per
  item that could be reused; `params` allocations in hot calls.
- **Why it hurts:** each concatenation copies the whole string (O(n^2) over a loop); allocations raise GC frequency and pause
  time under load.
- **Confirm:** `dotnet-counters` (`Allocation Rate`, `Gen 0/1/2 GC Count`), `dotnet-trace` allocation sampling,
  BenchmarkDotNet with `[MemoryDiagnoser]` on the isolated method.
- **Fix:** `StringBuilder` (or `string.Join`) for loops; `Span<T>`/`ReadOnlySpan<char>` for slicing; `ArrayPool<T>` for
  temporary buffers; avoid boxing via generics.
- **Trade-offs:** readability; pooled buffers must be returned and cleared when holding sensitive data. Do not micro-optimise
  code that is not on a measured hot path.

## DN-06 LINQ: multiple enumeration, early materialisation, hidden O(n^2)

- **Look for:** an `IEnumerable<T>` or `IQueryable<T>` enumerated more than once (`Count()` then `foreach`, `Any()` then
  `First()`); `.ToList()` before `.Where()`/`.Take()`; `.Count() > 0` instead of `.Any()` on queries; `list.Contains(x)` or
  `list.Any(...)` inside a `Where`/loop over another list; `OrderBy` inside a loop; `Select` with a method doing I/O.
- **Why it hurts:** deferred execution re-runs the whole pipeline (and any query behind it) on every enumeration;
  materialising before filtering moves all rows into memory; a nested scan is O(n x m).
- **Confirm:** count query/IO executions per request (EF logging, SQL profiler); BenchmarkDotNet at two sizes.
- **Fix:** enumerate once into a list or array when it is reused; filter and page before `ToList`; use `Any()`; replace a
  nested scan with a `HashSet<T>`/`Dictionary<TKey,TValue>` or `ToLookup`.
- **Trade-offs:** materialising costs memory; ensure semantics (ordering, laziness, snapshot) are unchanged.

## DN-07 Regular expressions

- **Look for:** `new Regex(...)` inside a method called per item or request; `Regex.IsMatch` with a dynamic pattern; patterns
  with nested quantifiers (`(a+)+`) over user input; `RegexOptions.Compiled` used on rarely used patterns.
- **Why it hurts:** constructing and interpreting a regex per call is repeated work; the static `Regex` cache holds only a
  limited number of patterns; nested quantifiers cause catastrophic backtracking (CPU burn, a DoS vector).
- **Confirm:** CPU profile showing `Regex` construction or `Match`; benchmark on adversarial input.
- **Fix:** .NET 7+: `[GeneratedRegex(...)]` source-generated static partial method (compile-time, startup-friendly);
  otherwise a `static readonly Regex` with `RegexOptions.Compiled` only for hot patterns. Rewrite backtracking-prone patterns
  and set a `matchTimeout`; consider `RegexOptions.NonBacktracking` (.NET 7+).
- **Trade-offs:** source generation increases assembly size; `Compiled` raises startup cost; non-backtracking drops some
  features (backreferences, lookarounds).

## DN-08 HttpClient lifetime

- **Look for:** `new HttpClient()` per request or in a `using` block in a hot path; `HttpClient` stored in a static field
  with the default handler in a long-running service (DNS changes ignored).
- **Why it hurts:** a new client per call exhausts sockets (TIME_WAIT) and repeats connection setup and TLS handshakes; a
  single static client with default settings never refreshes DNS.
- **Confirm:** `netstat` socket counts, `dotnet-counters` (`System.Net.Http`/`System.Net.Sockets`), latency of the first
  versus reused connections.
- **Fix:** `IHttpClientFactory` (named/typed clients) or a long-lived client with
  `SocketsHttpHandler { PooledConnectionLifetime = ... }`; add resilience policies deliberately (see `integration-and-io`).
- **Trade-offs:** configuration indirection; handler lifetime must be understood to avoid stale DNS.

## DN-09 Caching (in-memory, output, response)

- **Look for:** reference or read-mostly data re-read on each request; no `IMemoryCache`/output caching on expensive
  GET endpoints; caches without `SizeLimit`/expiry; cache-aside code with no protection against a stampede.
- **Why it hurts:** repeated identical queries and rendering; unbounded caches become a memory leak; many concurrent misses
  all run the expensive factory at once.
- **Confirm:** request/query counts for the same key; hit ratio after a trial; memory trend.
- **Fix:** `IMemoryCache` with absolute/sliding expiry and a size limit; `AddOutputCache` (.NET 7+) for cacheable GET
  responses with explicit vary-by; `HybridCache` (.NET 9+) for stampede protection and L1/L2; see `caching-and-concurrency`.
- **Trade-offs:** staleness and invalidation; never cache user-specific or authorised content under a shared key.

## DN-10 Response compression and payload size

- **Look for:** large HTML/JSON responses with no compression at any layer; compression applied to already-compressed
  content; uncompressed static assets served by the app.
- **Why it hurts:** more bytes on the wire; slow on high-latency links. Compression in the app costs CPU.
- **Confirm:** response sizes and transfer times in browser dev tools or APM; check whether a reverse proxy/CDN already
  compresses (then do not compress twice).
- **Fix:** let the reverse proxy/CDN compress where available; otherwise `AddResponseCompression` (Brotli/Gzip) for
  text types. Reduce payload with projection and paging first.
- **Trade-offs:** CPU use; compressing HTTPS responses that reflect secrets can expose BREACH-type attacks; follow the
  documented guidance.

## DN-11 Serialization

- **Look for:** `new JsonSerializerOptions` per call; serialising EF entity graphs (cycles, lazy loading); Newtonsoft
  `JsonConvert` on very large objects; building a huge string then writing it; returning whole tables as JSON.
- **Why it hurts:** `System.Text.Json` caches type metadata per options instance, so per-call options discard the cache;
  large buffered payloads add allocations and LOH pressure.
- **Confirm:** CPU/allocation profile on the serialisation call; payload size.
- **Fix:** reuse a single options instance; use source-generated `JsonSerializerContext` where startup/AOT matter; return
  DTO projections; stream with `IAsyncEnumerable<T>` or `JsonSerializer.SerializeAsync` to the response.
- **Trade-offs:** DTO mapping code; streaming changes error handling mid-response.

## DN-12 Razor and view rendering

- **Look for:** `<partial>`/`Html.PartialAsync`/view components invoked per row of a large list; queries or heavy logic in
  views and view components; very large pages rendering thousands of rows; `AddRazorRuntimeCompilation` enabled in
  production; building HTML with string concatenation in code.
- **Why it hurts:** per-row partial/view-component invocation multiplies overhead and any data access it hides; big HTML is
  slow to render, transfer and parse.
- **Confirm:** server timing for the page; count of view-component queries; HTML size.
- **Fix:** paginate; do data access in the page model/service and pass a view model; render rows inline or with a single
  partial for the collection; disable runtime compilation outside development.
- **Trade-offs:** more view-model code; paging changes UX.

## DN-13 Lock contention

- **Look for:** `lock`/`Monitor`/`SemaphoreSlim` around shared state on a hot path; I/O or `await` inside or while holding
  a lock (an `await` inside `lock` does not compile, but a semaphore wait around I/O does the same harm); a single global lock.
- **Why it hurts:** requests serialise behind the lock; throughput is capped and latency grows with concurrency.
- **Confirm:** `dotnet-counters` `Monitor Lock Contention Count`; `dotnet-trace` contention events; load test at rising
  concurrency showing flat throughput.
- **Fix:** shrink the critical section; use `ConcurrentDictionary` (wrap factories in `Lazy<T>`/`AsyncLazy` because the
  factory can run more than once); per-key locks; immutable snapshots; `ReaderWriterLockSlim` for read-heavy state.
- **Trade-offs:** concurrency bugs are subtle; test under parallel load.

## DN-14 Large object heap (LOH) and big buffers

- **Look for:** `MemoryStream` growing to large sizes, `ToArray()` on large streams, `byte[]`/`string` of 85,000 bytes or
  more allocated per request, `IFormFile.OpenReadStream` copied to memory, reading whole files or blobs into memory.
- **Why it hurts:** objects of 85,000 bytes or more go on the LOH, which is collected only in gen 2 and is not compacted by
  default; frequent LOH allocation causes gen 2 collections, fragmentation and pauses.
- **Confirm:** `dotnet-counters` (`LOH Size`, `Gen 2 GC Count`, `GC Heap Size`), PerfView or `dotnet-gcdump` for LOH objects.
- **Fix:** stream (`Stream.CopyToAsync`, `PipeReader`) rather than buffer; `ArrayPool<byte>.Shared`;
  `RecyclableMemoryStream` (Microsoft.IO) for repeated large streams.
- **Trade-offs:** streaming APIs are less convenient; pooled buffers need discipline.

## DN-15 Logging overhead

- **Look for:** interpolated strings in `logger.LogInformation($"...")`; logging each item inside a loop at Information or
  Debug; serialising objects to build log text unconditionally.
- **Why it hurts:** the string is built even when the level is disabled; log volume and I/O scale with loop size.
- **Confirm:** CPU/allocation profile on log calls; log volume per request.
- **Fix:** message templates (`LogInformation("Order {OrderId}", id)`), `LoggerMessage` source generator on hot paths,
  `IsEnabled` guards, aggregate loop logging.
- **Trade-offs:** less detail by default; keep enough for diagnosis.

## DN-16 Exceptions as control flow

- **Look for:** `try/catch` used to detect not-found, parse failures or validation in a loop (`int.Parse` in `try`).
- **Why it hurts:** throwing and catching is orders of magnitude slower than a normal return and is paid per item.
- **Confirm:** first-chance exception counts (`dotnet-counters` `Exceptions Thrown / sec`).
- **Fix:** `TryParse`, existence checks, result types.
- **Trade-offs:** none material.

## DN-17 Request-body buffering and uploads

- **Look for:** reading `Request.Body` fully into a string/array; `IFormFile` content copied to memory; model binding of very
  large payloads; synchronous body reads.
- **Why it hurts:** memory per request equals payload size; large payloads land on the LOH.
- **Confirm:** memory and GC counters while uploading representative files.
- **Fix:** stream to storage; enforce size limits; async reads.
- **Trade-offs:** streaming code is more involved; validation must happen while streaming.
