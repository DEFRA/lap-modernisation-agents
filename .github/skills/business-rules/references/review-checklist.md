# Review Checklist (business-rules-reviewer)

The reviewer is independent: fresh context, does not trust the extractor's output, re-opens the cited
source itself. It reports findings and records verdicts; it never edits rules.

## Step 1: mechanical gate

Run `validate --module <m>` (or `--ids`, `--journey`). Errors must be zero before judging content. The gate checks
required fields, categories, enforcement sources and excerpts, vague wording, category-specific fields,
secrets, unknown references, literals missing from excerpts and possible conflicts. A mechanical pass is
not a content pass.

## Step 2: choose the sample

| Rules in the module | Review |
|---|---|
| Up to 20 | All of them |
| More than 20 | All High-impact rules, every category present, and at least 30% of the remaining rules |

Widen the sample (up to a full review) whenever a defect is found. Record what was sampled in
`review-coverage --sample "..."`. Rules you did not open stay `Unreviewed` and are shown as such.

## Step 3: independent source check (per rule in the sample)

Open each `enforcement[].sourceRef` yourself and check:

- The file, symbol and line range exist and contain the quoted excerpt verbatim.
- **Statement accuracy:** the statement says what the code does, no more and no less. Conditions, operators,
  boundary (`>` vs `>=`), AND/OR, negations and else-branches are right.
- **No invented values:** every number, threshold, formula term, state name, role, message and constant is
  present in the source (or in the cited config/resource). Flag anything paraphrased or guessed.
- **Category correctness:** is it really this category? (A role check is AUTHORISATION, not VALIDATION.)
- **Layer and strength correctness:** is the layer right, and is `Authoritative`/`UiOnly`/`DbOnly`/`Partial`
  justified? Search for a business-layer or database counterpart of any UiOnly rule, and for a UI or
  business-layer counterpart of any DbOnly rule. A wrongly "hidden" or "UI-only" rule is a defect.
- **Conflicts:** where several layers enforce the same rule, do the numbers/messages match? If not, is it in `conflicts`?
- **Plain summary** matches the statement and contains no extra claims.
- **Category fields:** formula exact, transition states/by correct, triggers and recipients real, schedule/period exact.
- **Legacy parity:** the legacy `sourceRef` exists and the status (Same/Differs/MissingInNew/NewOnly) is justified.
- **Safety:** no secrets, connection strings, personal data in any field or excerpt.

## Step 4: coverage ledger and journey completeness

- Compare the ledger with what exists on disk: list the business-layer classes, pages, procedures,
  triggers, tables and report definitions yourself and check each is in the ledger. Missing items are findings.
- Every `Skipped` or `NotApplicable` entry has a believable reason. Spot-check a few skipped files for rules.
- Every journey step has rules or a `noRulesNote`; spot-check a few "no rules" steps by reading the code.
- Category absences ("none found - confirm") are plausible for the module; search for at least the obvious
  signals (authorisation attributes, audit calls, notification senders, scheduled jobs).
- Journeys match the evidence cited (menu/pages/docs); steps are not invented.
- Cross-cutting rules are linked to every journey they affect.

## Step 5: verdicts

- Per rule: `review --ids ... --status Approved --source-verified` (only after re-opening the source) or
  `--status ChangesRequested --notes "<specific change>"`. Approval is refused by the tool if mechanical
  errors remain or `--source-verified` is missing.
- Coverage: `review-coverage --scope <module|ALL> --status Approved|ChangesRequested --sample "..." --notes "..."`.
  Approval is refused while ledger items are Pending or journey steps have neither rules nor a note.
- Return findings to the orchestrator as a table: id, finding, severity (Blocker/Major/Minor), required change.

## Final-report review

Before the orchestrator presents the report: numbers in the report match `status`; unreviewed, disputed and
changes-requested rules are visible; hidden/UI-only/conflict panels match the rules; the honest-limits
text is present; no secrets in the HTML/Excel/Markdown.
