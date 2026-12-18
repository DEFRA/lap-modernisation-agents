#!/usr/bin/env python
"""Local quality gate approximating the Defra SonarCloud "new code" gate for .NET changes.

Subcommands: run, scan-patterns, duplication, new-code-coverage. Standard library only
(dotnet and, optionally, gitleaks are invoked when available). Exit code 2 = gate failed.

This is an APPROXIMATION of SonarCloud: it cannot reproduce every Sonar rule. The real SonarCloud
analysis in CI remains authoritative. The gate's purpose is to stop obviously failing changes
before commit and to leave verifiable evidence (gate-result.json) for the commit and PR steps.
"""
import argparse
import hashlib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gitutil import (GateError, added_lines, changed_files, detect_base, git, is_generated,  # noqa: E402
                     is_test_path, match_any, run, sonar_settings)

DEFAULT_CONFIG = {
    "newCodeCoverageMinPercent": 90,
    "newCodeDuplicationMaxPercent": 3,
    "minDuplicateBlockLines": 10,
    "maxNewWarningsInChangedFiles": 0,
    "blockOnVulnerableSeverities": ["Critical", "High"],
    "blockOnPatternSeverities": {
        "security": ["blocker", "critical", "major"],
        "reliability": ["blocker", "critical", "major"],
        "performance": ["blocker", "critical"],
        "maintainability": [],
    },
}

# (id, category, severity, regex, message, file suffixes, multiline)
PATTERNS = [
    ("SEC-SQL-CONCAT", "security", "critical",
     r"(CommandText\s*=|new\s+SqlCommand\s*\(|FromSqlRaw\s*\(|ExecuteSqlRaw\s*\(|SqlQueryRaw\s*\()[^;\n]*(\"\s*\+|\+\s*\"|\$\")",
     "SQL built by concatenation or interpolation. Use parameters (injection risk).", (".cs",), False),
    ("SEC-HARDCODED-SECRET", "security", "blocker",
     r"(?i)\b(password|pwd|secret|apikey|api_key|accesskey|clientsecret|token)\w*\s*=\s*\"(?!\s*\")(?![^\"]*\{)[^\"]{4,}\"",
     "Hard-coded credential-like literal. Read secrets from configuration or the secrets store.", (".cs", ".json", ".cshtml"), False),
    ("SEC-PRIVATE-KEY", "security", "blocker", r"-----BEGIN ([A-Z]+ )?PRIVATE KEY-----", "Private key material in source.", None, False),
    ("SEC-AWS-KEY", "security", "blocker", r"\bAKIA[0-9A-Z]{16}\b", "AWS access key id in source.", None, False),
    ("SEC-CONNSTRING-PASSWORD", "security", "blocker", r"(?i)(password|pwd)\s*=\s*[^;\"'\s{][^;\"'\s]{3,}\s*;",
     "Connection string with an embedded password.", (".cs", ".json", ".config"), False),
    ("SEC-WEAK-HASH", "security", "critical", r"\b(MD5|SHA1)(\.Create\(|CryptoServiceProvider|Managed)",
     "Weak hash algorithm. Use SHA-256 or stronger (and a password hasher for passwords).", (".cs",), False),
    ("SEC-BINARYFORMATTER", "security", "critical", r"\bBinaryFormatter\b", "BinaryFormatter is unsafe and removed in modern .NET.", (".cs",), False),
    ("SEC-CERT-BYPASS", "security", "blocker",
     r"DangerousAcceptAnyServerCertificateValidator|ServerCertificateCustomValidationCallback\s*=\s*[^;]*true",
     "TLS certificate validation disabled.", (".cs",), False),
    ("SEC-CORS-ANY", "security", "major", r"AllowAnyOrigin\s*\(", "CORS allows any origin.", (".cs",), False),
    ("SEC-HTML-RAW", "security", "major", r"Html\.Raw\s*\(", "Html.Raw bypasses output encoding (XSS hotspot). Justify and sanitise.", (".cs", ".cshtml"), False),
    ("SEC-PROCESS-START", "security", "major", r"\bProcess\.Start\s*\(", "Process start (command injection hotspot).", (".cs",), False),
    ("SEC-HTTP-URL", "security", "major", r"\"http://(?!localhost|127\.0\.0\.1|schemas\.|www\.w3\.org|xmlns)", "Cleartext http:// URL.", (".cs", ".json"), False),
    ("REL-EMPTY-CATCH", "reliability", "critical", r"catch\s*(\([^)]*\))?\s*\{\s*\}", "Empty catch block swallows errors.", (".cs",), True),
    ("REL-ASYNC-VOID", "reliability", "major", r"\basync\s+void\s+(?![^\n]*EventArgs)", "async void outside an event handler.", (".cs",), False),
    ("REL-PRAGMA-NO-REASON", "reliability", "major", r"#pragma\s+warning\s+disable(?![^\n]*//\s*\S)",
     "Warning suppression without a justification comment.", (".cs",), False),
    ("REL-THREAD-SLEEP", "reliability", "major", r"\bThread\.Sleep\s*\(", "Thread.Sleep blocks a thread.", (".cs",), False),
    ("REL-GC-COLLECT", "reliability", "major", r"\bGC\.Collect\s*\(", "Explicit GC.Collect.", (".cs",), False),
    ("REL-EVENTLOG", "reliability", "major", r"\bEventLog\.WriteEntry\s*\(", "EventLog is not available in the target hosting; use structured telemetry.", (".cs",), False),
    ("MNT-CATCH-GENERIC", "maintainability", "minor", r"catch\s*\(\s*Exception\b", "Catching the base Exception; catch specific exceptions or rethrow.", (".cs",), False),
    ("MNT-TODO", "maintainability", "minor", r"\b(TODO|FIXME|HACK)\b", "Unresolved TODO/FIXME/HACK in new code.", (".cs",), False),
    ("MNT-CONSOLE", "maintainability", "minor", r"\bConsole\.(Write|WriteLine)\s*\(", "Console output in application code; use logging.", (".cs",), False),
    ("PERF-SYNC-OVER-ASYNC", "performance", "critical", r"\.GetAwaiter\(\)\.GetResult\(\)|\.Wait\(\s*\)|\bTask\.WaitAll\(|\.Result\b(?!\w)",
     "Blocking on async code (thread-pool starvation / deadlock). Await instead. Check .Result is a Task.", (".cs",), False),
    ("PERF-NEW-HTTPCLIENT", "performance", "major", r"new\s+HttpClient\s*\(", "new HttpClient per use exhausts sockets; use IHttpClientFactory.", (".cs",), False),
    ("PERF-TOLIST-COUNT", "performance", "minor", r"\.ToList\(\)\.(Count|Any)\b|\.ToArray\(\)\.Length\b", "Materialising a collection only to count/test it.", (".cs",), False),
    ("PERF-REGEX-NEW", "performance", "minor", r"new\s+Regex\s*\(|Regex\.(IsMatch|Match|Matches|Replace)\s*\(", "Prefer [GeneratedRegex] and a static instance.", (".cs",), False),
    ("PERF-SELECT-STAR", "performance", "major", r"(?i)\bSELECT\s+\*", "SELECT * over-fetches and breaks covering indexes. List columns.", (".cs", ".sql"), False),
    ("PERF-TASK-RUN", "performance", "minor", r"\bTask\.Run\s*\(", "Task.Run in a request path adds thread-pool load without scalability gain.", (".cs",), False),
]

LOOP_RE = re.compile(r"^\s*(foreach|for|while)\s*\(")
LOOP_IO_RE = re.compile(r"(_context\.|DbContext|\bDbSet\b|SaveChanges|ExecuteSql|SqlCommand|\.Include\(|HttpClient|\.GetAsync\(|\.PostAsync\(|\.SendAsync\(|await\s+_?\w*(repo|repository|service|client)\w*\.\w+Async\()", re.IGNORECASE)
SUPPRESS_RE = re.compile(r"agent-gate-ignore:\s*([A-Z]+-[A-Z-]+)\s+(\S.{9,})")


def _code_files(repo, files, suffixes=(".cs",)):
    sonar = sonar_settings(repo)
    excl = sonar.get("sonar.exclusions", [])
    return [f for f in files if f.endswith(suffixes) and not is_generated(f) and not match_any(f, excl)]


def scan_patterns(repo, added):
    """Pattern findings on added lines of non-test, non-generated files."""
    findings, suppressed = [], []
    for path, lines in sorted(added.items()):
        if is_generated(path) or is_test_path(path):
            continue
        full = Path(repo) / path
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        src = text.splitlines()
        for pid, category, severity, regex, message, suffixes, multiline in PATTERNS:
            if suffixes and not path.endswith(suffixes):
                continue
            compiled = re.compile(regex, re.MULTILINE)
            if multiline:
                hits = [(text.count("\n", 0, m.start()) + 1) for m in compiled.finditer(text)]
            else:
                hits = [n for n, line in enumerate(src, start=1) if compiled.search(line)]
            for n in hits:
                if n not in lines:
                    continue
                context = " ".join(src[max(0, n - 2):n])
                ignore = SUPPRESS_RE.search(context)
                record = {"id": pid, "category": category, "severity": severity, "file": path, "line": n,
                          "message": message, "code": src[n - 1].strip()[:140] if n - 1 < len(src) else ""}
                if ignore and ignore.group(1) == pid:
                    record["justification"] = ignore.group(2).strip()
                    suppressed.append(record)
                else:
                    findings.append(record)
        if path.endswith(".cs"):
            for n, line in enumerate(src, start=1):
                if n in lines and LOOP_RE.match(line):
                    window = src[n:n + 12]
                    if any(LOOP_IO_RE.search(w) for w in window):
                        context = " ".join(src[max(0, n - 2):n])
                        ignore = SUPPRESS_RE.search(context)
                        record = {"id": "PERF-IO-IN-LOOP", "category": "performance", "severity": "major", "file": path,
                                  "line": n, "message": "Database/remote call inside a loop (N+1 / chatty). Batch, project or "
                                  "eager-load.", "code": line.strip()[:140]}
                        if ignore and ignore.group(1) == "PERF-IO-IN-LOOP":
                            record["justification"] = ignore.group(2).strip()
                            suppressed.append(record)
                        else:
                            findings.append(record)
    return findings, suppressed


def _norm(line):
    text = re.sub(r"//.*$", "", line).strip()
    if not re.search(r"[A-Za-z0-9_]", text) or text.startswith(("using ", "[", "#region", "#endregion", "namespace ")):
        return None
    return text


def duplication(repo, added, min_block):
    """Approximate CPD: share of added code lines inside blocks of >= min_block identical normalised lines."""
    sonar = sonar_settings(repo)
    excl = sonar.get("sonar.exclusions", []) + sonar.get("sonar.cpd.exclusions", [])
    repo = Path(repo)
    index = {}
    seqs = {}
    for file in repo.rglob("*.cs"):
        rel = file.relative_to(repo).as_posix()
        if is_generated(rel) or "/node_modules/" in "/" + rel or match_any(rel, excl):
            continue
        try:
            raw = file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        seq = [(n, _norm(l)) for n, l in enumerate(raw, start=1)]
        seq = [(n, t) for n, t in seq if t]
        seqs[rel] = seq
        for i in range(0, len(seq) - min_block + 1):
            key = hashlib.md5("\n".join(t for _, t in seq[i:i + min_block]).encode("utf-8", "replace")).hexdigest()
            index.setdefault(key, []).append((rel, i))
    dup_lines = {}
    total = {}
    for path, lines in added.items():
        if not path.endswith(".cs") or is_generated(path) or is_test_path(path) or match_any(path, excl) or path not in seqs:
            continue
        seq = seqs[path]
        total[path] = sum(1 for n, _ in seq if n in lines)
        for i in range(0, len(seq) - min_block + 1):
            key = hashlib.md5("\n".join(t for _, t in seq[i:i + min_block]).encode("utf-8", "replace")).hexdigest()
            if len(index.get(key, [])) < 2:
                continue
            for n, _ in seq[i:i + min_block]:
                if n in lines:
                    dup_lines.setdefault(path, set()).add(n)
    all_total = sum(total.values())
    all_dup = sum(len(v) for v in dup_lines.values())
    percent = round(100.0 * all_dup / all_total, 2) if all_total else 0.0
    return {"percent": percent, "duplicatedLines": all_dup, "newCodeLines": all_total,
            "files": {p: sorted(v) for p, v in dup_lines.items()}}


def parse_cobertura(paths):
    """Return {normalised filename: {line: hits}} merged across files (covered if any report covers it)."""
    merged = {}
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            continue
        sources = [(s.text or "").replace("\\", "/").rstrip("/") for s in root.iter("source")]
        for cls in root.iter("class"):
            filename = (cls.get("filename") or "").replace("\\", "/")
            lines = merged.setdefault(filename, {})
            for line in cls.iter("line"):
                number, hits = int(line.get("number")), int(line.get("hits"))
                lines[number] = max(lines.get(number, 0), hits)
            merged.setdefault("__sources__", set()).update(sources)
    merged.pop("__sources__", None)
    return merged


def _find_report_entry(report, rel_path):
    rel = rel_path.replace("\\", "/")
    for name, lines in report.items():
        normalised = name.replace("\\", "/")
        if rel.endswith(normalised) or normalised.endswith(rel) or rel.endswith("/" + normalised.split("/")[-1]) and normalised.split("/")[-1] == rel.split("/")[-1]:
            return lines
    return None


def _is_code_line(text):
    stripped = re.sub(r"//.*$", "", text).strip()
    return bool(re.search(r"[A-Za-z0-9_]", stripped)) and not stripped.startswith(("using ", "namespace ", "[", "#", "/*", "*"))


def new_code_coverage(repo, added, report):
    sonar = sonar_settings(repo)
    excl = sonar.get("sonar.exclusions", []) + sonar.get("sonar.coverage.exclusions", [])
    covered = coverable = 0
    files, missing = {}, []
    for path, lines in sorted(added.items()):
        if not path.endswith(".cs") or is_generated(path) or is_test_path(path) or match_any(path, excl):
            continue
        entry = _find_report_entry(report, path)
        if entry is None:
            try:
                src = (Path(repo) / path).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            code_lines = [n for n in lines if 0 < n <= len(src) and _is_code_line(src[n - 1])]
            if code_lines:
                missing.append(path)
                coverable += len(code_lines)
                files[path] = {"coverable": len(code_lines), "covered": 0, "note": "not present in any coverage report"}
            continue
        hit = [n for n in lines if n in entry]
        cov = [n for n in hit if entry[n] > 0]
        coverable += len(hit)
        covered += len(cov)
        if hit:
            files[path] = {"coverable": len(hit), "covered": len(cov), "uncoveredLines": sorted(set(hit) - set(cov))}
    percent = round(100.0 * covered / coverable, 2) if coverable else None
    return {"percent": percent, "covered": covered, "coverable": coverable, "files": files, "notInReport": missing}


# ------------------------------------------------------------------ dotnet steps

WARN_RE = re.compile(r"^(?P<file>.+?)\((?P<line>\d+),(?P<col>\d+)\):\s+(?P<kind>warning|error)\s+(?P<code>[A-Za-z]+\d+):\s+(?P<msg>.*?)(\s+\[.*\])?$")


def step(step_id, name, status, detail="", **extra):
    record = {"id": step_id, "name": name, "status": status, "detail": detail}
    record.update(extra)
    return record


def dotnet_available():
    return run(["dotnet", "--version"], ".").returncode == 0


def run_dotnet_steps(repo, solution, changed, skip_tests, state_dir, config):
    steps, cobertura = [], []
    cs_changed = [f for f in changed if f.endswith((".cs", ".cshtml")) and not is_generated(f)]
    if not cs_changed:
        steps.append(step("format", "dotnet format", "skipped", "No C#/Razor files changed."))
    else:
        proc = run(["dotnet", "format", solution, "--verify-no-changes", "--include", *cs_changed], repo)
        steps.append(step("format", "dotnet format --verify-no-changes", "passed" if proc.returncode == 0 else "failed",
                          "" if proc.returncode == 0 else (proc.stdout + proc.stderr).strip()[-600:]))
    started = time.time()
    build = run(["dotnet", "build", solution, "-c", "Release", "--no-incremental", "-nologo", "-clp:NoSummary"], repo)
    seen, errors, warnings = set(), [], []
    for line in (build.stdout + build.stderr).splitlines():
        m = WARN_RE.match(line.strip())
        if m and (m.group("file"), m.group("line"), m.group("code")) not in seen:
            seen.add((m.group("file"), m.group("line"), m.group("code")))
            rel = m.group("file").replace("\\", "/")
            try:
                rel = Path(m.group("file")).resolve().relative_to(Path(repo).resolve()).as_posix()
            except ValueError:
                pass
            entry = {"file": rel, "line": int(m.group("line")), "code": m.group("code"), "message": m.group("msg")[:160]}
            (errors if m.group("kind") == "error" else warnings).append(entry)
    new_warnings = [w for w in warnings if w["file"] in set(changed)]
    build_ok = build.returncode == 0 and not errors
    steps.append(step("build", "dotnet build (Release, analyzers)", "passed" if build_ok and len(new_warnings) <= config["maxNewWarningsInChangedFiles"] else "failed",
                      "%d error(s); %d warning(s) in changed files; %d elsewhere (not blocking)" % (len(errors), len(new_warnings), len(warnings) - len(new_warnings)),
                      findings=(errors + new_warnings)[:40], seconds=round(time.time() - started, 1)))
    if not build_ok:
        steps.append(step("test", "dotnet test + coverage", "skipped", "Build failed."))
        return steps, cobertura
    if skip_tests:
        steps.append(step("test", "dotnet test + coverage", "skipped", "Skipped by request."))
        return steps, cobertura
    results_dir = Path(state_dir) / "coverage"
    results_dir.mkdir(parents=True, exist_ok=True)
    mark = time.time()
    test = run(["dotnet", "test", solution, "-c", "Release", "--no-build", "-nologo", "--collect:XPlat Code Coverage",
                "--results-directory", str(results_dir)], repo)
    cobertura = [str(p) for p in list(results_dir.rglob("coverage.cobertura.xml")) +
                 [q for q in Path(repo).rglob("coverage.cobertura.xml") if q.stat().st_mtime >= mark - 2]]
    tail = (test.stdout + test.stderr).strip()[-500:]
    steps.append(step("test", "dotnet test", "passed" if test.returncode == 0 else "failed", "" if test.returncode == 0 else tail))
    vuln = run(["dotnet", "list", solution, "package", "--vulnerable", "--include-transitive"], repo)
    bad = []
    for line in vuln.stdout.splitlines():
        if line.strip().startswith(">"):
            for sev in config["blockOnVulnerableSeverities"]:
                if re.search(r"\b%s\b" % sev, line, re.IGNORECASE):
                    bad.append(line.strip()[:160])
    steps.append(step("vulnerable-packages", "dotnet list package --vulnerable", "failed" if bad else "passed",
                      "%d blocking vulnerable package reference(s)" % len(bad), findings=bad[:20]))
    return steps, cobertura


def cmd_run(args):
    repo = Path(args.repo).resolve()
    config = dict(DEFAULT_CONFIG)
    config_path = Path(args.config) if args.config else repo / ".github" / "quality-gate.json"
    if config_path.exists():
        config.update(json.loads(config_path.read_text(encoding="utf-8-sig")))
    base = args.base or detect_base(repo)
    changed = changed_files(repo, base)
    added = added_lines(repo, base)
    steps = []
    state = Path(args.state_dir) if args.state_dir else None
    if state is None:
        git_dir = git(repo, "rev-parse", "--git-dir").strip()
        state = (Path(git_dir) if Path(git_dir).is_absolute() else repo / git_dir) / "agent-delivery"
    state.mkdir(parents=True, exist_ok=True)

    cobertura = []
    if args.skip_dotnet or not dotnet_available():
        steps.append(step("dotnet", "dotnet steps (format, build, test, coverage, vulnerabilities)", "unavailable" if not args.skip_dotnet else "skipped",
                          "dotnet SDK not found." if not args.skip_dotnet else "Skipped by request; the gate cannot pass without them unless --skip-dotnet is a documented exception."))
    else:
        solution = args.solution
        if not solution:
            candidates = [p.name for p in repo.iterdir() if p.suffix in (".sln", ".slnx")]
            if len(candidates) != 1:
                raise GateError("Pass --solution (found: %s)." % (", ".join(candidates) or "none"))
            solution = candidates[0]
        dn_steps, cobertura = run_dotnet_steps(repo, solution, changed, args.skip_tests, state, config)
        steps.extend(dn_steps)

    findings, suppressed = scan_patterns(repo, added)
    blocking = [f for f in findings if f["severity"] in config["blockOnPatternSeverities"].get(f["category"], [])]
    steps.append(step("patterns", "Static pattern checks on new code (security, reliability, performance)", "failed" if blocking else "passed",
                      "%d blocking, %d advisory, %d justified suppressions" % (len(blocking), len(findings) - len(blocking), len(suppressed)),
                      findings=findings[:80], suppressed=suppressed[:20]))

    dup = duplication(repo, added, config["minDuplicateBlockLines"])
    steps.append(step("duplication", "Duplication on new code (approximation of Sonar CPD)", "passed" if dup["percent"] <= config["newCodeDuplicationMaxPercent"] else "failed",
                      "%s%% duplicated (%d of %d new lines); limit %s%%" % (dup["percent"], dup["duplicatedLines"], dup["newCodeLines"], config["newCodeDuplicationMaxPercent"]),
                      files=dup["files"]))

    if cobertura:
        cov = new_code_coverage(repo, added, parse_cobertura(cobertura))
        if cov["percent"] is None:
            steps.append(step("coverage", "Coverage on new code", "passed", "No coverable new production lines."))
        else:
            steps.append(step("coverage", "Coverage on new code (changed lines vs cobertura)",
                              "passed" if cov["percent"] >= config["newCodeCoverageMinPercent"] else "failed",
                              "%s%% of %d coverable new lines covered; minimum %s%%" % (cov["percent"], cov["coverable"], config["newCodeCoverageMinPercent"]),
                              files=cov["files"], notInReport=cov["notInReport"]))
    elif any(f.endswith(".cs") and not is_test_path(f) and not is_generated(f) for f in changed):
        steps.append(step("coverage", "Coverage on new code", "unavailable",
                          "No coverage report was produced; new-code coverage could not be verified. Fix the coverage setup; do not waive silently."))

    gitleaks = run(["gitleaks", "version"], repo) if run(["where" if sys.platform == "win32" else "which", "gitleaks"], repo).returncode == 0 else None
    if gitleaks is not None and gitleaks.returncode == 0:
        leak = run(["gitleaks", "protect", "--staged", "--no-banner", "--redact"], repo)
        steps.append(step("gitleaks", "gitleaks (staged)", "passed" if leak.returncode == 0 else "failed",
                          "" if leak.returncode == 0 else (leak.stdout + leak.stderr).strip()[-400:]))
    else:
        steps.append(step("gitleaks", "gitleaks (staged)", "skipped", "gitleaks not installed; the pattern scan is the only secrets check."))

    hard = [s for s in steps if s["status"] in ("failed", "unavailable")]
    partial = any(s["id"] == "dotnet" and s["status"] == "skipped" for s in steps)
    staged = hashlib.sha256(git(repo, "diff", "--cached", "--binary", check=False).encode("utf-8", "replace")).hexdigest()
    summary = ["| Check | Result | Detail |", "|---|---|---|"]
    for s in steps:
        summary.append("| %s | %s | %s |" % (s["name"], s["status"], s["detail"].replace("|", "/").replace("\n", " ")[:140]))
    status = "failed" if hard else ("partial" if partial else "passed")
    result = {"status": status, "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "base": base,
              "stagedHash": staged, "commit": None, "filesChanged": len(changed), "config": config, "steps": steps,
              "summaryMarkdown": "\n".join(summary)}
    (state / "gate-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result["summaryMarkdown"])
    for f in findings[:40]:
        print("  %-9s %-22s %s:%d  %s" % (f["severity"].upper(), f["id"], f["file"], f["line"], f["message"]))
    print("\nGATE %s (%d changed file(s)). Evidence: %s" % (status.upper(), len(changed), state / "gate-result.json"))
    return 0 if status == "passed" else 2


def cmd_scan(args):
    repo = Path(args.repo).resolve()
    findings, suppressed = scan_patterns(repo, added_lines(repo, args.base or detect_base(repo)))
    print(json.dumps({"findings": findings, "suppressed": suppressed}, indent=2))
    return 2 if any(f["severity"] in ("blocker", "critical") for f in findings) else 0


def cmd_dup(args):
    repo = Path(args.repo).resolve()
    result = duplication(repo, added_lines(repo, args.base or detect_base(repo)), args.min_block)
    print(json.dumps(result, indent=2))
    return 0


def cmd_cov(args):
    repo = Path(args.repo).resolve()
    result = new_code_coverage(repo, added_lines(repo, args.base or detect_base(repo)), parse_cobertura(args.cobertura))
    print(json.dumps(result, indent=2))
    return 0 if result["percent"] is None or result["percent"] >= args.min else 2


def build_parser():
    parser = argparse.ArgumentParser(description="Local quality gate")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (("run", cmd_run, "Run the full gate and write gate-result.json"),
                                  ("scan-patterns", cmd_scan, "Pattern scan on new code only"),
                                  ("duplication", cmd_dup, "Duplication on new code only"),
                                  ("new-code-coverage", cmd_cov, "Changed-line coverage from cobertura files")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--repo", default=".")
        p.add_argument("--base")
        p.set_defaults(func=func)
        if name == "run":
            p.add_argument("--solution")
            p.add_argument("--config")
            p.add_argument("--state-dir")
            p.add_argument("--skip-dotnet", action="store_true")
            p.add_argument("--skip-tests", action="store_true")
        if name == "duplication":
            p.add_argument("--min-block", type=int, default=10)
        if name == "new-code-coverage":
            p.add_argument("--cobertura", nargs="+", required=True)
            p.add_argument("--min", type=float, default=90.0)
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except GateError as exc:
        print("ERROR: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
