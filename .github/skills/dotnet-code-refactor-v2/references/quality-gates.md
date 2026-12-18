# Quality Gates (Sonar-aligned, local)

## What the real gate is

Defra repos analyse with SonarCloud (organisation `defra`). In the PTLIMS repo the CI job is
`sonarcloud`, enabled by the repo variable `SONAR_ENABLED`, using the pinned SonarScanner for .NET
and the settings in `SonarQube.Analysis.xml`. **CI/SonarCloud is authoritative.** The local gate
exists to stop failing changes before commit and to leave evidence; it does not replace CI.

**Verified against SonarCloud on 2026-12-18** (read-only, by a logged-in human session). Both
`DEFRA_apha-cdc-apps` (D2R2) and `DEFRA_apha-ptl-apps` (PTLIMS, last analysed 2026-12-17) resolve to the org default gate
**DEFRA Default**, with these conditions on New Code (apply to all branches and pull requests):

| Condition | Fails when |
|---|---|
| Coverage | < 90.0% |
| Duplicated Lines (%) | > 3.0% |
| Maintainability Rating | worse than A |
| Reliability Rating | worse than A |
| Security Rating | worse than A |
| Security Hotspots Reviewed | < 100% |
| Blocker Issues (deprecated condition) | > 0 |
| Critical Issues (deprecated condition) | > 0 |
| Major Issues (deprecated condition) | > 0 |

The C# quality profile is **Sonar way comprehensive** (built-in, org default, 384 active rules at
the time of reading). Other org gates exist (`DEFRA Default + no issues >= minor`, `DEFRA CITES -
Excluding Test Coverage`, plus two marked "[DO NOT USE]"); a project may be moved to one of them,
so re-check with `api/qualitygates/get_by_project` if a repo's CI result disagrees with this table.
If the live gate changes, a human updates `.github/quality-gate.json` (never the agent).

Consequences for the local gate: any new Blocker/Critical/Major issue fails Sonar, so security and
reliability pattern findings at those severities block locally; every new security hotspot
(for example `Html.Raw`, `Process.Start`, cleartext `http://`) must be reviewed in SonarCloud, so
list each one in the PR for the human to review; Minor issues do not fail this gate but should
not be added without reason.

## What the local gate checks

| Check | Source of truth it mirrors | Blocks when |
|---|---|---|
| `dotnet format --verify-no-changes` on changed files | Husky pre-commit task | any diff |
| `dotnet build -c Release` with the repo analyzers (`AnalysisMode Recommended`, `latest`) | repo `Directory.Build.props` | any error; any warning in changed files |
| `dotnet test` | Husky pre-commit task | any failure |
| New-code line coverage (changed lines vs cobertura) | Sonar "coverage on new code" | < 90% of coverable new lines; new production files absent from any report count as uncovered |
| New-code duplication (approximate CPD, blocks of >= 10 lines) | Sonar "duplication on new code" | > 3% of new lines |
| Vulnerable packages (`dotnet list package --vulnerable --include-transitive`) | NuGet audit | Critical/High |
| Pattern checks on new lines (security, reliability, performance) | Sonar rules by analogy (SQLi, hard-coded secrets, weak crypto, empty catch, async void, sync-over-async, `new HttpClient`, N+1 in loops, `SELECT *`, ...) | security/reliability >= major; performance >= critical |
| gitleaks on staged changes (if installed) | secret scanning | any leak |

Exclusions come from the repo: `sonar.exclusions`, `sonar.coverage.exclusions`,
`sonar.cpd.exclusions` in `SonarQube.Analysis.xml` are honoured. Tests and generated files are not
measured for new-code coverage. Do not add exclusions to make the gate pass.

## Sonar ratings (what "A" means, and how to stay there)

New code must introduce no new bugs, vulnerabilities, or security hotspots left unreviewed, and
keep the maintainability rating at A (technical debt ratio <= 5%). Practically: no new
blocker/critical/major reliability or security issues, hotspots justified in the PR, no
copy-paste, small methods, low cognitive complexity (< 15 per method is the Sonar default).

## Running

```
python .github/skills/dotnet-code-refactor-v2/scripts/quality_gate.py run --repo <repo> --solution <sln> [--base origin/main]
```

Stage exactly what will be committed first (`git add <paths>`): the gate records a hash of the
staged diff and `delivery.py commit` refuses if the staged diff differs.
`--skip-dotnet` yields status `partial`, which can never be committed; use only to preview patterns.

## Fix loop

1. Read the failing step; fix the cause (not the symptom).
2. Re-stage; rerun the gate.
3. After three failed loops, stop and report the remaining failures to the human with options.

## Allowed suppressions

A single finding may be suppressed with a comment on the line or the line above:
`// agent-gate-ignore: <RULE-ID> <justification of at least 10 characters>`.
Suppressions are listed in the gate result and the PR. Use only when the pattern is a false
positive (for example `.Result` on a non-Task property). Never for security blockers.

## Never

Lower thresholds, edit `quality-gate.json` or `SonarQube.Analysis.xml`, skip hooks without having
run the gate, report a partial or failed gate as passed, or commit with a stale gate result.

## Limits of the approximation

No cognitive-complexity, taint-analysis or full Sonar rule set; duplication is line-block based;
changed-line coverage depends on cobertura line data; rules marked "by analogy" are heuristics
that can give false positives (justify) and false negatives (CI may still fail). State this in the
PR quality-gate section.
