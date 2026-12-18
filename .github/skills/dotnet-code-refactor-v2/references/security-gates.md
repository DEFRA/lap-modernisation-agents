# Security Gates (after the code is written)

Security is designed in while coding and verified after. Map to OWASP Top 10 (2021) and the Defra
SDS security standards.

## Design-time rules

| Area | Rule |
|---|---|
| Access control (A01) | Authorisation enforced server-side on every action/handler (policies, `[Authorize]`); deny by default; never rely on UI hiding; check ownership for record-level access (IDOR) |
| Cryptography (A02) | No MD5/SHA1/DES; use framework primitives; no custom crypto; TLS only (`http://` flagged) |
| Injection (A03) | Parameterised SQL/stored procedure parameters only; encode output; `Html.Raw` only with sanitised content and a justification; validate and canonicalise paths and URLs; no `Process.Start` with user input |
| Insecure design (A04) | Validate on the server (type, length, range, allow-list); fail closed; rate/size limits on uploads and lists |
| Misconfiguration (A05) | No `AllowAnyOrigin`, no disabled certificate validation, no debug/verbose errors to users, security headers per repo convention |
| Vulnerable components (A06) | No new package without approval; `dotnet list package --vulnerable --include-transitive` clean for Critical/High |
| Authentication (A07) | Use the repo's identity integration; never roll your own session/token handling; no secrets in code |
| Integrity (A08) | No `BinaryFormatter`/unsafe deserialisation; verify package sources |
| Logging (A09) | Log security-relevant events (auth failures, access denied) without personal data, secrets or full payloads; no log forging (structured templates) |
| SSRF (A10) | Allow-list outbound hosts; never fetch arbitrary user URLs |

Data handling: no personal data in logs, URLs, exceptions shown to users or telemetry properties;
never echo exception details or SQL errors in responses; secrets only from configuration/secret
stores (never in source, appsettings committed values, tests or PR text).

## Verification steps (in order)

1. **Gate patterns and secrets:** `quality_gate.py run` (SEC-* rules, gitleaks if installed). Any
   blocker/critical/major security finding must be fixed, or (false positive only) suppressed with
   a justification and listed in the PR.
2. **Dependency check:** vulnerable-packages step in the gate. Critical/High blocks.
3. **Security review of the diff:** walk the table above against the changed files and write the
   result (what was checked, what is not applicable) into `securitySummary` for the PR.
4. **Deep scan (optional, proportionate):** invoke the `security-code` agent with
   `scan_mode: fast-check`, `project_path` = repo, `exclude_paths` = everything but the changed
   files (or the touched projects), `output_format: markdown`, writing the report **outside the
   repo** (for example `<git-dir>/agent-delivery/security-report.md`). Do not run `full` per
   change (disproportionate); recommend `full` before release. Findings of High/Critical stop the
   delivery and go to the human (the security-code agent itself requires a second reviewer for
   security-critical changes).
5. **Record:** summarise the outcome honestly, including anything the checks cannot cover.

## Stop conditions

Stop and ask the human if: a credential appears anywhere; a change weakens authorisation or
validation; a High/Critical finding remains; a new package or outbound integration is needed; the
task would expose personal data. Never proceed on "probably fine".
