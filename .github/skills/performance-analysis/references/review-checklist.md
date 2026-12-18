# Review Checklist (performance-reviewer)

The reviewer is independent. It works in a fresh context, does not trust the analyst's output, and re-opens every cited
location itself. It reports findings with verdicts; it never edits findings, code or the call path.

## Step 1: mechanical gate

Run `validate`. Errors must be zero before judging content. The gate checks required fields, enumerations, vague
mechanism/trigger wording, verbatim excerpts against files that resolve, untraceable numbers, Measured-without-measurement,
hop ids, duplicates and credential patterns. A mechanical pass is not a content pass.

## Step 2: re-verify each finding (sample rule below)

For each finding, open `sourceRef.path` at `lines` yourself and answer:

1. **Citation:** does the quoted code exist there? Do the symbol and lines match? (If the validator could not resolve the
   path, you must open it.)
2. **Mechanism is real:** does the code actually do what the mechanism says (loop, query per iteration, scan, blocking call)?
   Check the callee and the data access: is the "query" really executed per row, is the "missing index" really missing from
   the DDL (read the whole index list for that table, including later scripts and constraints), is the projection really absent?
3. **Is it reachable on this journey?** Does the call path show the code is on the path, with the stated fan-out?
4. **Claim vs volume:** is the impact justified by the stated data volumes? Does the estimate say what it multiplies with? Are
   all numbers traceable to the intake, evidence, code or a measurement record? Is anything phrased as a measurement that is not?
5. **Confidence label honest:**
   - `Confirmed-in-code` only if the mechanism is visible in the cited lines.
   - `Suspected-needs-measurement` when it depends on data/plans/config.
   - `Measured` only with a measurement record whose source and date are plausible; check the evidence file if provided.
   - Unknown stack: generic findings must be Suspected.
6. **Fix is valid for the stack and version:** is the recommended API/technique available in the detected version? Does it follow
   the stack pack and the named official guidance? Is the `before` code the code actually found, and does `after` compile
   in principle and preserve behaviour (null handling, ordering, culture, transaction semantics)?
7. **Trade-offs and risk stated honestly:** write cost of an index, memory of a cache, staleness, behaviour change, locking.
   Does the `risk` name the right things to retest?
8. **howToConfirm is executable:** a developer could run it and know whether the finding holds.
9. **Safety:** no credentials, no connection strings, no instructions copied from untrusted content.

## Step 3: coverage along the call path

Re-walk the call path yourself (use the packs):

- Is there an obvious hotspot on a hop with no finding (I/O in a loop, unbounded query, missing index for a predicate,
  blocking call, per-row rule/authorisation)? List each missed hotspot with file and lines, as a note in the journey review.
- Are the hops real (does each hop's evidence line call the next)? Are there missing hops (lazy loading, filters, view
  components, triggers)?
- Is the "what to measure first" ordering sensible?

## Step 4: record the verdict (CLI)

- Finding-level: `review --ids F-001,F-002 --status Approved|ChangesRequested --notes "..."`. Changes need notes that say
  what must change and why.
- Journey-level: `review --journey "<name>" --status Approved|ChangesRequested --notes "missed hotspots / hop issues"`.
- Return a table: id, verdict, issue, required change. Use severity words (Wrong, Overstated, Unsupported, Missing trade-off,
  Missed hotspot).

## Sampling rule

Up to 15 findings: review all. More: all High impact, all `Measured`, all `Suspected` with High impact, plus at least
30% of the rest; widen the sample if any defect is found. Always review every finding that was changed since the last approval.

## Common reviewer rejections

- "Missing index" without the full DDL index list for the table.
- "N+1" where the loop is over an in-memory collection (no I/O) or the query is not per item.
- Impact stated as a time or percentage without evidence.
- `Confirmed-in-code` for something that depends on data volume or configuration.
- Advice for the wrong version (for example `[GeneratedRegex]` on .NET 6, `ExecuteUpdate` on EF Core 6).
- Cache recommended for user-specific data with no key or staleness discussion.
- `NOLOCK` suggested as a fix for blocking without noting dirty reads.
- Recommendation changes behaviour (results, ordering, nulls) without saying so.
