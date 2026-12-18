# Finding Schema and Scoring

Template: `assets/finding.template.json`; batch template: `assets/findings-batch.template.json`.
Ids (`F-001`...) are assigned by the toolkit. Unknown fields are rejected (typos are caught).

## Fields

| Field | Rule |
|---|---|
| `id` | Assigned by `add-findings`. Include it only with `--update`. |
| `title` | Specific: names the mechanism and the place. |
| `journey` | The saved call-path journey name, or `General scan`. |
| `callPathHopIds` | Hop ids from the saved call path. Unknown ids are rejected; hops must belong to the finding's journey. Empty is a warning (acceptable in a general scan). |
| `category` | `DataAccess`, `Query`, `Index`, `Algorithm`, `Concurrency`, `Caching`, `Memory`, `IO`, `Network`, `Frontend`, `Configuration`, `Architecture`. |
| `antiPattern` | The named pattern (for example "N+1 queries", "Non-sargable predicate (function on column)"). Use the pack's wording. |
| `sourceRef` | `{path, symbol, lines}` all required. `lines` like `42` or `42-60`. If the path resolves under a recorded codebase path (or the project evidence folder), lines must exist in the file. |
| `excerpt` | Code or SQL quoted **verbatim** from the cited lines, non-empty. `...` on its own line marks an elision. Verified against the file when resolvable. Max about 40 lines. |
| `mechanism` | What executes, how often and why it costs time or memory. At least 12 words. Rejected: "may be slow", "could be inefficient", "optimise", "etc.", "performance issue" and similar vague phrasing. |
| `trigger` | Data volume or condition where it hurts, tied to the intake. A vague trigger ("large data") is rejected. "volume unknown - needs input" is acceptable. |
| `estimatedImpact` | `{level: High\|Medium\|Low, basis, magnitudeNote}`; the toolkit adds `label: "Estimated"`. See below. |
| `confidence` | `Confirmed-in-code`, `Suspected-needs-measurement`, `Measured` (only with a measurement record). |
| `howToConfirm` | The exact measurement: plan, IO statistics, trace, counter, benchmark or log, on what data. |
| `recommendation` | `{summary, steps[], before, after, docsRef}`. `steps` non-empty; `before` and `after` (code or SQL) required when effort is S or M; `docsRef` = named official guidance and section, never an invented URL (a URL triggers a warning to verify). |
| `tradeoffs` | Required. What the fix costs: memory, complexity, behaviour change, write cost. |
| `risk` | Required. Regression risk and what to retest. |
| `effort` | `S` (hours to a day), `M` (a few days), `L` (a sprint or more). |
| `stackPack` | A pack name (see `references/stack-packs/`), or `other:<name>`. |
| `status` | `Active` (default), `Retired`, `Fixed` (set with `retire`; needs `statusReason`). |
| `review` | Set only by `review`: `{status, by, at, notes, revision}`. |

## Estimated impact

- `level`: your estimate of how much of the journey's cost this issue represents if the trigger occurs.
  High = likely a dominant cost at the stated volume; Medium = noticeable; Low = minor or only at extreme volume.
- `basis`: must reference the trigger or volume from the intake (a number, or the name of a data volume), or state
  `volume unknown - needs input`.
- `magnitudeNote`: counts or complexity ("1 + N queries per request, N = orders of the customer", "full scan per call").
  Do not write timings, sizes or percentages unless they appear in the intake, evidence, cited code or a measurement record;
  the validator rejects untraceable numbers that carry a unit and warns on other untraceable numbers.
- Never write "measured" in an estimate. Measured values live in measurement records.

## Confidence labels

| Label | Meaning | How it is set |
|---|---|---|
| `Confirmed-in-code` | The mechanism is visible in the cited lines. Impact is still an estimate. | Analyst. |
| `Suspected-needs-measurement` | Plausible but depends on data, plans, configuration or runtime you cannot see. | Analyst. Default for generic findings when the stack is unknown. |
| `Measured` | A developer-provided measurement (before, optionally after) is recorded with source and date. | **Only** `record-measurement`. Resets the finding's review so the reviewer checks the source. |

## Priority score

```
priority = impactWeight x (1 / effortWeight) x confidenceWeight
```

| Impact | Weight | | Effort | Weight (1/w) | | Confidence | Weight |
|---|---|---|---|---|---|---|---|
| High | 3 | | S | 1 (1.0) | | Measured | 1.0 |
| Medium | 2 | | M | 2 (0.5) | | Confirmed-in-code | 0.8 |
| Low | 1 | | L | 4 (0.25) | | Suspected-needs-measurement | 0.5 |

Computed by the toolkit on read (it changes when confidence changes); it is not stored in the finding. Range 0.125 to 3.0.
Ties are broken by confidence (Measured first), then impact, then id.
Examples: High/S/Confirmed = 2.4; High/M/Confirmed = 1.2; Medium/S/Confirmed = 1.6; High/L/Suspected = 0.375.

The score orders work; it is not a measurement. A "quick win" is High or Medium estimated impact with effort S.

## Validation gate (what `add-findings` and `validate` enforce)

Required fields; valid enumerations; `sourceRef` complete; non-empty excerpt that is verbatim in the file when resolvable; mechanism
not vague and at least 12 words; trigger not vague; `estimatedImpact.basis` anchored to a volume/trigger or "volume unknown";
no estimate phrased as measured; no untraceable timings/percentages; `Measured` only with a measurement record; recommendation
needs steps, docsRef, and before/after for effort S/M; tradeoffs and risk present; unknown hop ids rejected; hop journey matches;
no duplicate (same file, symbol and anti-pattern); no credential-like content or connection strings; generic findings cannot be
`Confirmed-in-code` while the stack is unknown. Errors block saving; warnings are listed.

## Revisions

`add-findings --update` with `id` merges the supplied fields into the stored finding. A content change bumps `revision`, appends to
`revisionLog` and **resets the review**. An identical resubmission is reported as unchanged. `history/` keeps snapshots.
