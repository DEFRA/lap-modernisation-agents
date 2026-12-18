# Stack Pack: EF Core / Dapper (data access)

Applies to `DbContext`, `IEntityTypeConfiguration<T>`, migrations, and Dapper/ADO.NET calls. Data access is
normally **not** where business rules should live, but constraints and some rules are expressed here. Record
only what encodes policy; ignore plumbing.

## Where to look

| Construct | What it holds | Category |
|---|---|---|
| `OnModelCreating` / `IEntityTypeConfiguration`: `.IsRequired()`, `.HasMaxLength(n)`, `.HasPrecision`, `.HasIndex(...).IsUnique()`, `.HasCheckConstraint(...)`, `.HasDefaultValue(...)` | Integrity rules that become database constraints | VALIDATION, CONSTRAINT |
| `.HasOne/.HasMany/.WithMany ... .OnDelete(DeleteBehavior.Restrict/Cascade/...)` | Referential rules | CONSTRAINT |
| `.HasComputedColumnSql`, `.HasValueGenerator`, value converters | Derived values | CALCULATION |
| Global query filters `HasQueryFilter(e => !e.IsDeleted)` | Soft delete, tenant or status filtering | DECISION, AUDIT |
| `SaveChanges`/`SaveChangesAsync` overrides, interceptors, `ChangeTracker.Entries()` loops | Audit stamps (who/when), automatic state changes, guards | AUDIT, WORKFLOW |
| Migrations (`migrationBuilder.CreateIndex`, `Sql("...")`) | Constraints, procedures and triggers created in raw SQL; open the SQL | various (see `sql-server-database.md`) |
| Repository/service methods with `Where(...)` predicates on status/date/role | Eligibility and filtering decisions | DECISION, TEMPORAL, REPORTING |
| Dapper `Query<T>("EXEC usp_...")`, `CommandType.StoredProcedure`, inline SQL strings | Link to database procedures: follow into the SQL | various |
| Concurrency tokens `IsRowVersion`, `[ConcurrencyCheck]`, `[Timestamp]` | Optimistic concurrency rule | CONSTRAINT |

## Procedure tips

- Treat `[Required]`/`HasMaxLength` as `Database` or `BusinessLayer` per where the check runs: model
  configuration affects the schema (database), data annotations on the model are validated by the framework
  (see `aspnet-razor-mvc.md`).
- A `Where` predicate repeated across repositories is a decision rule only if it encodes policy (for example
  "only active, approved items are listed"); record it once, cite the clearest occurrence, mention others in `statement` only if read.
- Raw SQL strings in code are SQL: apply the SQL Server pack to them.
- EF configuration that merely maps names or types is plumbing, not a rule.

## Layer and strength

Constraint configuration: `Database` (`DbOnly` if nothing in business or UI layer re-checks, otherwise `Partial`).
Interceptor/`SaveChanges` logic: `BusinessLayer` or `Other` per project convention; state your choice in the
excerpt context. Never mark `Authoritative` for something only mapped, not executed, by the application.

## Pitfalls

- Provider-specific behaviour (default delete behaviour, collation) can change a rule; open a question if the
  behaviour depends on the database you cannot see.
- Seed data (`HasData`) holds rule values (statuses, thresholds): cite it.
