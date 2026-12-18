# Stack Detection

Detect first, then load packs. Never apply a framework-specific pattern to code you have not shown to use that framework.

## Procedure

1. List the codebase roots recorded in the context. Search each (read-only) for the signals below.
2. For each component record: name, version (from the file that proves it), packs to load, and confidence:
   - **Detected**: proven by a project/config file or a code reference you can cite.
   - **Assumed**: inferred (for example SQL Server because scripts use T-SQL) but not proven. Say what the assumption rests on.
   - **Unknown**: could not determine.
3. Save with `set-context --stack "name|version|pack1,pack2|Detected"` (repeat per component) or in the intake JSON.
4. Present the detected stack to the human in the scope gate. They correct it.

## Signals

| Look for | Indicates | Packs |
|---|---|---|
| `*.csproj` with `<TargetFramework>net6.0` to `net10.0`, `Microsoft.NET.Sdk.Web`, `Program.cs` with `WebApplication` | ASP.NET Core (version from the TFM) | `dotnet-aspnetcore` |
| `Microsoft.EntityFrameworkCore*` package, `DbContext` subclasses, `Migrations/` | EF Core (version from the package) | `efcore-and-adonet` |
| `EntityFramework` package (6.x) or `.edmx` | EF6 on .NET Framework | `efcore-and-adonet` (EF6 notes) |
| `System.Data.SqlClient` / `Microsoft.Data.SqlClient`, `SqlCommand`, `SqlDataAdapter`, Dapper | ADO.NET / micro-ORM | `efcore-and-adonet` |
| `Csla` package, `BusinessBase<`, `DataPortal_Fetch`, `[Fetch]` | CSLA .NET | `csla` (+ `efcore-and-adonet`, `sql-server`) |
| `.sql` files with `CREATE PROCEDURE`, `T-SQL` keywords (`NOCOUNT`, `@@ROWCOUNT`, `dbo.`), SSDT `.sqlproj` | SQL Server / T-SQL | `sql-server` |
| `*.aspx`, `*.ascx`, `*.master`, `Global.asax`, `<system.web>`, `System.Web`, TFM `net4x`/`v4.x` | Classic ASP.NET Web Forms | `aspnet-webforms-legacy` (+ `efcore-and-adonet`, `sql-server`) |
| `.cshtml` / Razor Pages, `wwwroot/`, `package.json`, bundler config, `*.js`/`*.css` that the journey serves | Frontend delivery | `frontend-web` |
| `HttpClient`, `IHttpClientFactory`, SOAP/WCF clients, cloud SDKs (AWS/Azure storage, queues, SES/SMTP), PDF/Excel libraries | External calls, files, reports, email | `integration-and-io` |
| `IMemoryCache`, `IDistributedCache`, `lock`, `SemaphoreSlim`, background services, queues, hosted services | Caching and concurrency | `caching-and-concurrency` |
| none of the above, or another language/framework | Unknown or unsupported | `generic` only |

`generic` is always loaded alongside the others.

## Unknown or unsupported stack

If nothing matches (for example a Java, Node or Python codebase, or a framework without a pack):

1. Record the stack as `Unknown` with the languages you can see, and pack `generic`.
2. Tell the human plainly, in chat and in the report: "The stack was not identified, so I used generic patterns only;
   findings are labelled lower confidence and recommendations are techniques to map to your framework."
3. Label every finding `stackPack: generic` and `confidence: Suspected-needs-measurement`. The validator rejects
   `Confirmed-in-code` for generic findings while the stack is unknown.
4. Ask whether a pack should be added later (see `.github/docs/performance-analyst-agent-guide.md`, "How to add a stack pack").

## Version care

Quote the version when it changes the advice: `[GeneratedRegex]` needs .NET 7+, `ExecuteUpdate/ExecuteDelete` EF Core 7+,
`AsSplitQuery` EF Core 5+, `HybridCache` .NET 9+, scalar UDF inlining SQL Server 2019+ (compat 150), PSP optimisation
SQL Server 2022 (compat 160). If the version cannot be confirmed, say the advice is version-dependent and list it as a missing input.
