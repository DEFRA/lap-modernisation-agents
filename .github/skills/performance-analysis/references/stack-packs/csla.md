# Stack pack: csla (CSLA .NET business objects and data portal)

Load when the code references `Csla` (`BusinessBase<T>`, `BusinessListBase<T,C>`, `ReadOnlyBase<T>`, `ReadOnlyListBase<T,C>`,
`NameValueListBase<K,V>`, `DataPortal`, `DataPortal_Fetch`, `[Fetch]`, `Child_Fetch`, `BusinessRules`). Check the CSLA package version
in the `.csproj`: attribute-based data portal operations (`[Fetch]`, `[FetchChild]`, injected `IDataPortal<T>`) differ from the
older method-name convention (`DataPortal_Fetch`) and older versions use `AuthorizationRules`/`AddAuthorizationRules`.
Primary guidance: the CSLA .NET documentation and the CSLA .NET books by Rockford Lhotka (data portal, business rules,
authorization rules, object stereotypes). Do not invent API names for a version you have not confirmed in the code.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: csla`; pair with `efcore-and-adonet.md` / `sql-server.md` for what the data portal methods execute.

---

## CSLA-01 Data portal round trips

- **Look for:** `DataPortal.Fetch`/`GetXxx(id)` factory calls inside a loop (one per row or per child id); `Create`/`Fetch` of a child
  root per list item; `IDataPortal<T>.FetchAsync` in `foreach`; a screen that calls several `GetXxx` factories in sequence to build one
  view; criteria objects serialised for each call.
- **Why it hurts:** every root operation passes through the data portal. With a remote proxy (HTTP/gRPC) each call is a network hop
  plus serialisation of criteria and result; even with the local proxy each call builds an object graph and opens a data access scope.
  Loops multiply that fixed cost (1 + N pattern, see GEN-02).
- **Confirm:** which proxy is configured (search `DataPortalClient`, `UseProxy`, `AddCsla` options, `appsettings`); count data portal
  calls and SQL statements per request (trace/APM/SQL profiler) at two data sizes.
- **Fix:** fetch the aggregate in one `DataPortal_Fetch`/`[Fetch]` (loading children inside it); use a single read-only list or
  `NameValueList` to get many rows; add a list-level criteria that takes a set of ids; avoid fetching full editable roots for display.
- **Trade-offs:** larger fetch result; the data access method gets more complex; must keep the object's encapsulation.

## CSLA-02 Eager child collection loading and child N+1

- **Look for:** a parent `DataPortal_Fetch` that loads child collections by calling `Child_Fetch`/`DataPortal.FetchChild` per item with
  a query per child; nested loops over parent and child lists in fetch code; children that are loaded although the screen never
  reads them.
- **Why it hurts:** one query per child (or per grandchild) per parent row; wasted queries when the children are not displayed.
- **Confirm:** SQL statement count for one parent fetch; whether the journey reads the child property at all (cite the
  UI/view code).
- **Fix:** one reader with several result sets (`NextResult`) or one query per child *level* (not per row) and distribute rows in
  memory; load children lazily (a property getter that fetches on first access, using `LoadProperty`) when most journeys do not need them.
- **Trade-offs:** lazy loading in a getter can hide round trips behind data binding (check the UI); multi-result-set code is more
  complex; ensure lazy loading works across the data portal boundary for your configuration.

## CSLA-03 Editable root or editable list fetched for read-only display

- **Look for:** `BusinessListBase`/`BusinessBase` objects fetched to fill a grid, dropdown or report, with no edit afterwards; lists
  built from full editable roots for each row.
- **Why it hurts:** editable objects carry business rules, validation state, n-level undo state, change tracking and a heavier
  serialised state (MobileFormatter/graph); building them per row costs CPU and memory.
- **Confirm:** allocation profile and fetch duration for the editable list versus a read-only list for the same rows (benchmark).
- **Fix:** use `ReadOnlyListBase<T,C>`/`ReadOnlyBase<T>` ("info" objects) or `NameValueListBase<K,V>` for display and lookup data;
  keep editable roots for the edit screen only; select only the columns the info object needs.
- **Trade-offs:** another class per read model; duplicated mapping code.

## CSLA-04 Rule execution cost on property set and during fetch

- **Look for:** fetch code that assigns with property setters (`Name = reader.GetString(...)`) or `SetProperty` instead of
  `LoadProperty`; `BusinessRules.CheckRules()` called after every field set or inside loops; rules (`AddBusinessRules`/
  `BusinessRuleBase` subclasses) that query the database (uniqueness, lookup) or call services synchronously; async rules triggered for
  every row; many rules with `CascadeOnDirtyProperties` set on wide objects; `PropertyChanged` handlers doing work.
- **Why it hurts:** a property set raises `OnPropertyChanged`, runs the dependent rules and marks the object dirty. Doing this for every
  column of every fetched row runs the rule set N x columns times, and a rule that hits the database turns a fetch into N queries.
- **Confirm:** CPU profile of the fetch showing rule execution; SQL statements issued by rules (profiler) during a fetch; compare duration
  after switching to `LoadProperty`.
- **Fix:** use `LoadProperty` (no rules, no events) in fetch code; call `BusinessRules.CheckRules()` once when really needed; keep rules
  in-memory and cheap; move database-backed uniqueness checks to save time or to an async rule that runs on explicit edit only;
  use `using (BypassPropertyChecks)` for bulk assignment inside the object.
- **Trade-offs:** skipping rules on fetch means invalid persisted data will not show broken-rule state until checked; cheap
  synchronous rules are best, but moving rules to save time changes when the user learns of an error.

## CSLA-05 Authorization rule cost

- **Look for:** per-property or per-type authorization rules (`AddAuthorizationRules`, `BusinessRules.AddRule(new IsInRole(...))`, custom
  `AuthorizationRule` classes) that call a service or database; `CanReadProperty`/`CanWriteProperty` evaluated by data-bound UI for
  every property of every row; role lookups from storage on each check.
- **Why it hurts:** the check runs per property get/set (and per property per row when bound to a grid). A rule that queries storage
  multiplies into rows x columns queries.
- **Confirm:** SQL/dependency count attributable to authorization during a list render; profiler showing `CanReadProperty` in the stack.
- **Fix:** resolve roles/permissions once per request/principal and keep them in memory (claims on the principal, a scoped cache);
  keep authorization rules free of I/O; use read-only info objects for lists so per-row authorization is not evaluated.
- **Trade-offs:** cached permissions can be stale until the next sign-in or refresh; keep expiry short for sensitive changes.

## CSLA-06 Large object graphs across the data portal

- **Look for:** returning a full editable aggregate (with children) through a remote proxy when the client needs a summary; criteria
  carrying large collections; objects holding `byte[]`/documents in properties that travel on every fetch.
- **Why it hurts:** the graph is serialised on the server, transferred and deserialised on the client; size and CPU scale with the graph.
- **Confirm:** serialised payload size per data portal call (proxy logs, network trace); time spent in serialisation.
- **Fix:** return read-only summary objects; keep large binaries out of the aggregate and fetch them on demand by id; trim criteria.
- **Trade-offs:** more operations/objects; the client may make a second call when the detail is needed.

## CSLA-07 Row-by-row save of lists

- **Look for:** `BusinessListBase.Save()` where each child's `Child_Insert`/`Child_Update` issues its own command; saving a list inside a
  loop of roots; one transaction per child.
- **Why it hurts:** N commands and round trips for N changed children (see GEN-05).
- **Confirm:** SQL statement count for one save of N changed children.
- **Fix:** in the list's `DataPortal_Update`/`Child_Update`, batch the changed children into one set-based command (table-valued
  parameter, bulk copy) or a single `ExecuteBatch`-style call; save only dirty items (the framework already skips clean children;
  do not mark everything dirty).
- **Trade-offs:** per-row error reporting is harder; keep concurrency/timestamp checks.

## CSLA-08 List change events and per-item notifications

- **Look for:** custom code that adds many items to a `BusinessListBase`/`BindingList` in a loop while `RaiseListChangedEvents` is true;
  collection-changed handlers doing work per added item.
- **Why it hurts:** each add raises notifications (data binding refreshes, handlers) per item; cost scales as items x handlers.
- **Confirm:** profile the loop; count handler invocations.
- **Fix:** set `RaiseListChangedEvents = false` while loading and raise a reset once afterwards (the framework's own `Fetch` pattern); in newer
  versions use the provided suppression helpers.
- **Trade-offs:** forgetting to restore the flag leaves the list silent; use try/finally.

## CSLA-09 Version and configuration checks (do before reporting)

- Confirm the CSLA version and the proxy in the code before quoting costs of a "remote" round trip; in-process local portal calls are
  cheaper than HTTP/gRPC proxy calls. If the configuration is in a file or environment you cannot see, say so under missing inputs.
- Confirm whether the UI binds to editable objects (rules and authorisation per property) or to read-only objects.
- Name the exact API used in the cited code; do not suggest an API that does not exist in that CSLA version.
