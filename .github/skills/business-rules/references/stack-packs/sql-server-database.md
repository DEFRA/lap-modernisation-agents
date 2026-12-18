# Stack Pack: SQL Server database

Applies to `*.sql`, SSDT/`.sqlproj` projects, migration scripts, and database-first schemas. In legacy
systems like D2R2 the database holds common **hidden rules**: logic that no one sees in the application code.
Rules found only here are `Database` + `DbOnly` (a hidden-rule finding); rules that duplicate a business-layer
rule are an additional `Database` entry with `Partial`.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| `NOT NULL`, `CHECK (...)`, `DEFAULT`, column types and lengths (`VARCHAR(50)`, `DECIMAL(9,2)`) | Data integrity | VALIDATION |
| `UNIQUE` constraints and unique indexes (filtered indexes carry conditions) | Uniqueness | VALIDATION, CONSTRAINT |
| `PRIMARY KEY`, `FOREIGN KEY ... ON DELETE/UPDATE CASCADE/SET NULL/NO ACTION` | Referential rules, "cannot delete if referenced", cascades | CONSTRAINT |
| Computed columns (`AS (...)`, `PERSISTED`), scalar/table functions | Derived values and formulas | CALCULATION |
| Stored procedures: `IF`, `CASE`, `WHERE` filters, `RAISERROR`, `THROW`, `RETURN <code>`, `@@ROWCOUNT` checks, `TRY...CATCH` | Decision logic, guards with error messages, workflow status updates, business thresholds | DECISION, WORKFLOW, VALIDATION, CONSTRAINT |
| `UPDATE ... SET Status = '...' WHERE Status = '...'` | State transitions (the `WHERE` holds the allowed "from" state) | WORKFLOW |
| Triggers (`AFTER/INSTEAD OF INSERT/UPDATE/DELETE`): reads `inserted`/`deleted` | Automatic reactions, audit rows, cascading status, blocking changes with `ROLLBACK` | AUDIT, CONSTRAINT, WORKFLOW, NOTIFICATION |
| Audit/history tables, temporal tables (`SYSTEM_VERSIONING`), `OUTPUT` clauses, change tracking | What is logged and retained | AUDIT, TEMPORAL |
| `msdb` jobs / SQL Agent scripts, `sp_add_job`, scheduled procedures; `GETDATE()`/`DATEADD` thresholds, purge/archive procedures | Scheduling, retention, expiry | TEMPORAL |
| `sp_send_dbmail`, Service Broker, queues | Notifications | NOTIFICATION |
| Views with filters/joins/grouping/`ORDER BY`, report procedures | Report contents, grouping, filters | REPORTING |
| `GRANT`, `DENY`, roles, row-level security (`CREATE SECURITY POLICY`), `EXECUTE AS` | Access rules at database level | AUTHORISATION |
| Lookup/reference tables and `INSERT` seed data | Rule values held as data (statuses, thresholds, type lists); cite the seed script | DECISION, VALIDATION |

## Procedure tips

- Inventory every procedure/trigger/function/table in scope and put it in the ledger (`kind: procedure` or
  `table`); a long procedure with no rule is still recorded as `Examined`.
- Quote the guard line and its `THROW`/`RAISERROR` message together; copy the message and error number exactly.
- Line numbers: use the lines of the file as read; for a procedure created in a script with several objects,
  cite the lines of the relevant statement, and put the procedure name in `symbol`.
- Dynamic SQL (`EXEC(@sql)`, `sp_executesql`) builds rules at run time: record what is visible and open a question.
- For each hidden rule, search the application code (business layer, UI) for a counterpart before classifying
  it as `DbOnly`. Say what you searched in `openQuestions` if unsure.
- Magic status values (`'S'`, `3`): copy the literal; if the meaning is in a lookup table, cite it.

## Pitfalls

- Procedures called only from jobs or other databases may be unreachable from any journey; link them to the
  journey that triggers them if evidenced, otherwise leave `journeyIds` empty (shown as "not linked").
- Do not copy connection strings, linked-server credentials or `CREATE LOGIN ... PASSWORD` lines; redact.
