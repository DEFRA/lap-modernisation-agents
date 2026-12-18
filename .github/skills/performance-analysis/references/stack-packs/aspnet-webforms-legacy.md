# Stack pack: aspnet-webforms-legacy (ASP.NET Web Forms and classic ASP.NET on .NET Framework)

Load when the project contains `.aspx`/`.ascx`/`.master`, `Global.asax`, `System.Web`, `web.config` with `<system.web>`, or targets
.NET Framework 4.x. Also use it for legacy code kept for comparison during a migration. Many patterns in `efcore-and-adonet.md`
(EF6/ADO.NET), `sql-server.md` and `generic.md` apply as well.
Primary guidance: Microsoft Learn / docs for ASP.NET Web Forms (ViewState, page life cycle, session state, UpdatePanel/ScriptManager).

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: aspnet-webforms-legacy`.

---

## WF-01 ViewState size

- **Look for:** `EnableViewState` left true on pages/controls with large `GridView`/`Repeater`/`DataList`/`ListView`; whole datasets bound
  on every request including postbacks; `ViewState["x"] = largeObject`; `ViewStateMode` not set; a page rebinding grids in `Page_Load` without `IsPostBack`.
- **Why it hurts:** ViewState is serialised into a hidden field, sent to the browser and posted back with every postback, so every
  interaction pays for it in both directions; large values also cost serialisation CPU.
- **Confirm:** view the `__VIEWSTATE` field size in the rendered HTML/network trace; Trace.axd (`Trace="true"`) view state per control.
- **Fix:** `EnableViewState="false"` on controls that are rebound every request; `ViewStateMode="Disabled"` at page level and enable only
  where needed; bind inside `if (!IsPostBack)` only when needed; keep large data server-side (cache) not in view state; paging.
- **Trade-offs:** disabled view state means controls must be rebound on postback; events on dynamic data must be tested.

## WF-02 Unnecessary postbacks and page life-cycle work

- **Look for:** `AutoPostBack="true"` on many controls; `Page_Load` executing data access on every request, including postbacks; handlers
  such as `SelectedIndexChanged` that reload the whole page's data; heavy work in `Page_Init`/`OnPreRender`.
- **Why it hurts:** each postback re-runs the page life cycle, rebuilds the control tree and re-queries data.
- **Confirm:** request counts per user action in the network trace; time per phase with Trace.axd; SQL statements per postback.
- **Fix:** guard `Page_Load` with `IsPostBack`; cache lookup data; move interactions to client-side script or targeted
  asynchronous calls; avoid re-binding unchanged data.
- **Trade-offs:** client-side validation/logic must remain consistent with server rules.

## WF-03 UpdatePanel chatty partial postbacks

- **Look for:** `UpdatePanel` with `UpdateMode="Always"` (default) and several panels; `Timer` controls with short intervals inside panels;
  `ChildrenAsTriggers="true"` on large panels; nested update panels containing grids.
- **Why it hurts:** an asynchronous postback still runs the full page life cycle and posts the entire ViewState/form; every panel with
  `Always` is re-rendered on any partial postback; a short `Timer` creates constant traffic.
- **Confirm:** network trace of partial postbacks (payload size, frequency); server CPU per tick.
- **Fix:** `UpdateMode="Conditional"` and explicit `Triggers`; reduce panel contents; lengthen/remove timers; replace with a lightweight
  `WebMethod`/Web API call returning JSON for small interactions.
- **Trade-offs:** more explicit trigger wiring; the client-side rewrite is real work.

## WF-04 Session state

- **Look for:** large objects in `Session[...]` (datasets, lists, entire result sets); `InProc` mode on multi-instance deployments
  forcing sticky sessions; `EnableSessionState="True"` (read/write) on pages that only read, or on handlers/pages that do not use session; long session timeouts.
- **Why it hurts:** read/write session access takes an exclusive per-session lock, serialising concurrent requests (for example
  parallel AJAX calls) from the same user; out-of-process session serialises the whole object per request; large session objects consume memory.
- **Confirm:** requests from one user queue in the trace; session size per user (developer-provided from the state server or a
  memory dump); `Session` lock waits.
- **Fix:** `EnableSessionState="ReadOnly"` or `"False"` where possible; store ids not objects; cache shared data in the application cache
  or a distributed cache; keep session small.
- **Trade-offs:** moving state changes behaviour on scale-out; sensitive data must not move to a shared cache without protection.

## WF-05 Data binding and control-tree cost

- **Look for:** `GridView` with thousands of rows and no paging; `Repeater` templates calling `Eval` with heavy methods or `FindControl` per row;
  data access inside `RowDataBound`/`ItemDataBound` (N+1); building tables with server controls in loops.
- **Why it hurts:** the control tree and per-row events scale with rows; per-row data access multiplies round trips.
- **Confirm:** Trace.axd control tree size and render time; SQL statements per page load.
- **Fix:** paging at the data source; join the extra data into the bound query; use lighter controls or raw HTML for large read-only lists.
- **Trade-offs:** custom paging code; template changes.

## WF-06 Page and application configuration

- **Look for:** `<compilation debug="true">` in production configuration; `Trace` enabled; `ViewStateEncryptionMode`/`EnableEventValidation`
  are fine, but `maxRequestLength` very large with in-memory buffering; no output caching or `Cache` use on read-mostly pages;
  `ScriptManager ScriptMode="Debug"`; no bundling.
- **Why it hurts:** debug builds disable optimisations, batch compilation and caching of web resources; tracing adds overhead.
- **Confirm:** inspect the deployed `web.config` (transform output), not only the source one; `Release` build in production.
- **Fix:** `debug="false"`, `Trace` off, output caching with `VaryByParam`, bundling/minification (System.Web.Optimization), enable compression at IIS.
- **Trade-offs:** caching staleness; verify per-user content is not cached.

## WF-07 Legacy synchronous I/O and thread usage

- **Look for:** long synchronous calls in handlers on the IIS thread pool; `async void`; `.Result` on tasks in code with a `SynchronizationContext` (deadlock-prone);
  `Page.RegisterAsyncTask`/`async` pages absent for slow external calls.
- **Why it hurts:** classic ASP.NET has a limited thread pool; blocking calls reduce capacity and cause queueing (`ASP.NET Requests Queued`).
- **Confirm:** performance counters `ASP.NET\Requests Queued`, `Requests Current`, thread counts.
- **Fix:** use `async="true"` pages with `RegisterAsyncTask` for slow I/O; do not block on tasks; add timeouts. Here `ConfigureAwait(false)`
  in shared library code is appropriate because a `SynchronizationContext` exists.
- **Trade-offs:** async Web Forms is more complex and has life-cycle limits.
