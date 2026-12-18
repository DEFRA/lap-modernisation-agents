# Report Guide

`build-report` runs `validate` first and refuses to build if there are errors. It writes, under
`<ANALYSIS_ROOT>/<project>/performance/`:

| File | Content |
|---|---|
| `reports/index.html` | Dashboard |
| `reports/findings.html` | Every finding as an expandable card with filters |
| `reports/performance-report.md` | Markdown copy of the whole report (shareable in a ticket or wiki) |
| `Performance-<project>.xlsx` | Workbook (generated view): Summary, Findings, Call Paths, Measurements, Missing Inputs, Change Log |

The HTML is self-contained: inline CSS, JavaScript and SVG, no external resources, works offline, includes a print
stylesheet. All text from code, evidence and agents is HTML-escaped; Excel cells never store formulas from finding text.

## Dashboard sections (index.html)

1. **Header:** project, scope, stack detected (with Detected/Assumed/Unknown), date, operator. A read-this-first banner repeats that
   estimates are not measurements.
2. **KPI cards:** active findings; High/Medium/Low estimated impact; quick wins; counts by confidence (Measured, Confirmed in code,
   Suspected); percentage independently reviewed; measurements recorded.
3. **Quick-wins matrix (SVG):** estimated impact (rows) against effort (columns); chips are finding ids linking to the cards; green
   cells are quick wins.
4. **Top findings:** the ten highest priority scores with impact, confidence, effort, score.
5. **Call paths (SVG per journey):** hop boxes in order with arrows; each hop has a badge with the number of active findings and the
   worst estimated impact (letter plus colour); a table below repeats the hops, sources, evidence and linked findings (text alternative).
6. **By category:** counts and bars.
7. **What to measure first:** the `howToConfirm` items ordered by priority, de-duplicated, with the findings each would confirm.
8. **Assumptions and missing inputs:** stack, environment, symptoms, data volumes, evidence supplied, and what is missing and why it matters.
9. **Measurements recorded:** developer-provided values with source, date, environment; the change column is derived arithmetic.
10. **Honest limits.**

findings.html cards show: journey, category, anti-pattern, stack pack, hops, source, quoted code, mechanism, trigger, estimated impact
(labelled as an estimate), measured values if any, how to confirm, recommendation steps, side-by-side before and after, guidance,
trade-offs, risk and retest, review status, revision log. Closed (Retired/Fixed) findings follow the active ones.

## Colour and accessibility

Every colour has a text label (impact letters/words, confidence names). Focus outlines are visible; SVGs have title/description; the
call-path diagram has a table equivalent. The print stylesheet expands all cards.

## Presenting the report

1. State the scope, stack and what evidence was used.
2. Lead with the quick wins and the "what to measure first" list.
3. State the limits: static analysis; estimates; the live database may differ from the DDL.
4. List the missing inputs and who could supply them.
5. Do not claim outcomes. Say "measure before and after".

## After fixes

The developer applies fixes (not this toolkit), measures again, and gives the output. Record it with `record-measurement` (a finding
with a before and after shows the derived change), then `retire --ids ... --fixed --reason "..."`, and rebuild. Earlier states are in `history/`.
