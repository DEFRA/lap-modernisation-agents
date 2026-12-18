# Call Path Tracing

The call path is the spine of the analysis: findings attach to hops, and the reviewer checks that no obvious hotspot
on the path was missed. Build it from the code, hop by hop, with proof for each hop.

## Layers

`UI` (page/screen/component), `Route` (URL/route/event binding), `Controller` (controller/page handler/endpoint),
`Service` (business/application layer, domain objects, CSLA objects), `DataAccess` (repository, ORM, ADO.NET),
`Database` (stored procedure, view, function, inline SQL, table), `External` (HTTP/SOAP/queue/file/email/PDF),
`Frontend` (client script, asset pipeline), `Configuration` (middleware, DI, pool/cache settings), `Other`.

## Procedure

1. **Start at the trigger.** UI event (button, link, grid action), page load, route (`[HttpGet("...")]`,
   `@page`, minimal API map), scheduled job or message handler. Cite the markup/route line.
2. **Follow the call forward.** Read the handler; for each call that matters, open the callee. Follow interfaces to
   the registered implementation (search DI registration). Follow CSLA factory methods to `DataPortal_Fetch`/`[Fetch]`.
3. **Follow to the data.** Find the SQL: stored procedure name, inline SQL, EF LINQ query, view. Open the `.sql` script
   and any DDL for the tables touched (indexes live in the DDL).
4. **Include fan-out.** A loop calling a service is one hop with a note ("called per row"). Shared steps on every
   request (authentication, authorisation lookups, middleware, logging) are hops when they touch I/O.
5. **Include the response side.** View rendering of large lists, serialisation, file/PDF generation, client script that renders the result.
6. **Stop** when the journey ends (response rendered or job complete) or at a boundary you cannot read; record the boundary as an
   `External` hop and list the unreadable part under missing inputs.

## Hop record

```json
{"id": "J1-H3", "layer": "DataAccess", "name": "OrderRepository.GetLines",
 "sourceRef": {"path": "src/Data/OrderRepository.cs", "symbol": "OrderRepository.GetLines", "lines": "30-52"},
 "evidence": "line 41 executes the stored procedure dbo.GetOrderLines once per call"}
```

- `id`: unique across the whole project (use a journey prefix: `J1-H1`, `J2-H1`).
- `sourceRef.path`: relative to a recorded codebase path (preferred) or absolute. `symbol`: class.method, procedure, page.
  `lines`: `42` or `42-60`.
- `evidence`: what in the code proves this hop calls the next (quote or paraphrase the specific line). Not "calls the service".

Save one journey per file with `save-callpath --file`. Saving the same journey again replaces it (hop ids used by
active findings must stay).

## Gate (Human Gate 2)

Show the path as a numbered list (hop, layer, name, source, what it does per call, fan-out). The human confirms it is the
journey they meant. Corrections are saved by re-running `save-callpath`.

## Common mistakes

- Tracing only the happy path; check the not-found, empty and paging branches too when volumes are high.
- Missing the "hidden" hops: lazy loading, property getters, view components, middleware, filters, event handlers, triggers.
- Stopping at the repository and not opening the stored procedure, or opening the procedure but not the DDL.
- Claiming a hop calls the next without a line number.
