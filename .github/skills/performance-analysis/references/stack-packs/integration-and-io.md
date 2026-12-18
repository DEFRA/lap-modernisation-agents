# Stack pack: integration-and-io (remote calls, files, reports, email, messaging)

Load when the journey calls other services (HTTP/SOAP/WCF/gRPC), cloud APIs (storage, queues, email), generates documents (PDF,
Excel, exports), reads or writes files, or sends email/notifications. Pair with `dotnet-aspnetcore.md` for async rules and
`caching-and-concurrency.md` for caching and concurrency.
Primary guidance: Microsoft Learn (HttpClient guidelines, resilience, streaming), the vendor SDK documentation for the service named in the code.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: integration-and-io`; categories `Network` or `IO`.

---

## IO-01 Chatty remote calls

- **Look for:** a loop calling a remote API per item; several sequential calls to one service to assemble one response; a call to fetch a
  list followed by a call per detail; independent calls awaited one after the other.
- **Why it hurts:** each call pays network latency, TLS/connection reuse limits and the service's own overhead; sequential calls add up.
- **Confirm:** distributed trace or HTTP client logging for one journey: call count and the sum of span durations versus total time.
- **Fix:** use a batch/bulk endpoint; request only needed fields; run independent calls concurrently (`Task.WhenAll`) with a concurrency limit;
  cache stable responses.
- **Trade-offs:** concurrency raises load on the dependency and may hit rate limits; a larger payload per call.

## IO-02 Missing timeouts and unbounded waits

- **Look for:** `HttpClient.Timeout` left at default (100 s) or `InfiniteTimeSpan`; `SqlCommand.CommandTimeout = 0`; no cancellation tokens;
  external calls with no circuit breaker; `WebRequest` without `Timeout`.
- **Why it hurts:** a slow dependency holds request threads/connections for the whole timeout; failures cascade into the app.
- **Confirm:** request duration percentiles during dependency slowness; count of in-flight requests; thread/connection counters.
- **Fix:** explicit per-call timeouts matched to the user journey; pass `CancellationToken`; resilience handlers (timeout, circuit breaker)
  through `Microsoft.Extensions.Http.Resilience` or Polly as documented for your version.
- **Trade-offs:** premature timeouts cause false failures; tune from measured dependency latency.

## IO-03 Retry storms

- **Look for:** retry loops with no backoff or jitter; nested retries at several layers (client, service, gateway) multiplying attempts;
  retrying non-idempotent operations; retries on every exception type.
- **Why it hurts:** when a dependency is struggling, retries multiply its load (3 layers x 3 attempts = 9 calls per request), extending the outage.
- **Confirm:** call counts to the dependency versus user requests during an incident; logs showing repeated attempts.
- **Fix:** one retry layer, exponential backoff with jitter, retry only transient errors (HTTP 408/429/5xx), a circuit breaker, honour `Retry-After`.
- **Trade-offs:** slower recovery for the individual user; idempotency keys are needed for safe retries.

## IO-04 Synchronous file and network I/O on request threads

- **Look for:** `File.ReadAllBytes`, `Stream.Read`, `WebClient.DownloadString`, blocking SDK calls where an async version exists, in handlers.
- **Why it hurts:** blocks pool threads (see DN-01/DN-02); with large files also loads everything into memory.
- **Confirm:** thread pool counters under load; memory per request for large files.
- **Fix:** async APIs and streaming copy (`CopyToAsync`) with a modest buffer; return `FileStreamResult` instead of building a byte array.
- **Trade-offs:** streaming limits post-processing of the whole content.

## IO-05 File and PDF/report generation in the request path

- **Look for:** PDF/Excel/Word generation, image processing or large exports executed inside the HTTP request; per-request
  launch of a headless browser or an external process; reports querying the full table; generating the same report repeatedly.
- **Why it hurts:** CPU- and memory-heavy work on the request path occupies workers for seconds to minutes; process start-up cost per
  request; repeated generation of identical output.
- **Confirm:** request duration for the report route; process/memory counters; number of requests for identical reports.
- **Fix:** generate asynchronously (queue plus status/download link) for large reports; reuse a long-lived browser/process pool; cache
  generated output keyed by inputs; stream results to the response; restrict data with paging/filters before generating.
- **Trade-offs:** asynchronous delivery changes the UX; cached output must be invalidated when data changes and must respect access control.

## IO-06 Email and notification batching

- **Look for:** sending one email per recipient inside the request with a new SMTP/API connection each time; synchronous sends in a loop;
  bulk notifications triggered inline by a user action.
- **Why it hurts:** per-message connection and latency; the user waits for all sends; provider rate limits trigger failures.
- **Confirm:** time spent in the send calls (trace); number of connections opened.
- **Fix:** enqueue messages and send from a background worker; reuse the connection or use the provider's batch API; throttle to the provider limit.
- **Trade-offs:** delivery becomes asynchronous; failures need a retry/dead-letter path and monitoring.

## IO-07 Large payload handling

- **Look for:** reading an entire blob/response into memory (`ReadAsStringAsync` on large responses, `GetByteArrayAsync`); base64 encoding large files in JSON;
  loading a whole file before validating it.
- **Why it hurts:** memory per request equals payload; LOH pressure (DN-14); double buffering.
- **Confirm:** memory and GC counters while handling a representative large payload.
- **Fix:** `HttpCompletionOption.ResponseHeadersRead` with stream processing; store files in object storage and pass references; stream uploads.
- **Trade-offs:** more complex error handling mid-stream.

## IO-08 Connection and socket reuse

- **Look for:** SDK clients (storage, queue, HTTP) created per call; creating `SmtpClient` per message; closing connections after every message.
- **Why it hurts:** repeated connection and handshake cost; socket exhaustion.
- **Confirm:** connection counts and handshake time in traces.
- **Fix:** register clients as singletons per the SDK guidance; use `IHttpClientFactory` (DN-08).
- **Trade-offs:** lifetime and thread-safety rules differ by SDK; follow its documentation.
