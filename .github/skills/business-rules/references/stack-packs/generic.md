# Stack Pack: Generic fallback (unknown or unlisted stack)

Use this pack when no other pack applies, or for parts of the code that the other packs do not cover.
**State plainly in your report that the stack is unknown or unlisted and that extraction used generic
heuristics.** Set `confidence` to `Medium` or `Low` unless the logic is unambiguous in the code you read, and
list what could not be interpreted as open questions.

## Approach

1. Identify the language and structure from file extensions, project files and folder names. Say what you
   found; do not assume a framework.
2. Find the entry points for the journey step (routes, handlers, controllers, screens, commands, jobs).
3. Follow calls downwards to the first place where a decision is made. Rules are conditions that encode
   policy, not plumbing.
4. Search for these generic signals and decide whether each encodes policy:

| Signal | Likely category |
|---|---|
| `if`/`switch`/`match` on status, role, amount, date, count; constants and enums with names like `MAX_`, `MIN_`, `LIMIT`, `THRESHOLD`, `DAYS`, `EXPIRY` | DECISION, VALIDATION, TEMPORAL |
| throw/raise/return-error with a user-facing message | VALIDATION, CONSTRAINT, WORKFLOW |
| arithmetic that produces a stored or displayed value | CALCULATION |
| role/permission/claim/policy names, `can_*`, `is_admin`, access-control lists | AUTHORISATION |
| status/state fields and the code that sets them | WORKFLOW |
| email/SMS/queue/webhook sends on an event | NOTIFICATION |
| schedulers, cron, timers, date arithmetic, retention/purge | TEMPORAL |
| report/export builders (column lists, grouping, sorting, filters, formats) | REPORTING |
| logging/audit writes, history tables, compliance exports | AUDIT |
| foreign-key like checks, "exists/used by" checks before delete | CONSTRAINT |

5. Record enforcement `layer` from where the code sits (UI / business logic / database / config), and
   `strength` conservatively: use `Partial` when you cannot tell whether another layer re-checks, and
   say so in `openQuestions`.

## Hard rules

- Do not translate code you cannot read confidently into a precise statement. If you cannot state the
  condition exactly, record an open question instead of a rule.
- Copy literals exactly; never infer thresholds from names.
- Cite file, symbol and lines for everything. Excerpts are mandatory.
- If the code is generated, minified or obfuscated, say so and cite what exists.
- Do not claim coverage for languages or frameworks you did not recognise; add the unexamined paths to the
  coverage ledger as `Skipped` with the reason "stack not supported by a pack".
