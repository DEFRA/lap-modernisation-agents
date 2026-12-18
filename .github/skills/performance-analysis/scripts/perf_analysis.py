#!/usr/bin/env python
"""Performance-analysis toolkit command line. Canonical state is JSON per project; reports are generated.

Usage: python perf_analysis.py <command> --project <name> [options]
Run with -h for the command list. Environment variable ANALYSIS_PROJECTS_ROOT overrides the default
<repo>/analysis-projects location. State lives in <root>/<project>/performance/.
Exit code 2 means a rule or validation failed; read the message, fix and resubmit.
"""
import argparse
import copy
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from perf_core import (PHASES, REVIEW_STATUSES, PerfError, Project, active_findings,  # noqa: E402
                       find_secret, improvement_pct, measurements_for, missing_inputs, next_finding_number, now_iso,
                       ranked, read_json_file, stack_status, summarise)
from perf_validate import (available_packs, format_issues, has_errors, validate_callpath, validate_context,  # noqa: E402
                           validate_findings, validate_project)

ALLOWED_FINDING_KEYS = {"id", "title", "journey", "callPathHopIds", "category", "antiPattern", "sourceRef", "excerpt",
                        "mechanism", "trigger", "estimatedImpact", "confidence", "howToConfirm", "recommendation",
                        "tradeoffs", "risk", "effort", "stackPack", "status", "statusReason"}
CONTENT_KEYS = ALLOWED_FINDING_KEYS - {"id", "status", "statusReason"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def out(text=""):
    print(text)


def load_input(path):
    if not path or not Path(path).is_file():
        raise PerfError("Input file not found: %s" % path)
    try:
        return read_json_file(path)
    except json.JSONDecodeError as exc:
        raise PerfError("Invalid JSON in %s: %s" % (path, exc))


def split_csv(value):
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def load_project(args):
    project = Project(args.project)
    project.require()
    return project


def number(value, label):
    try:
        return float(value)
    except (TypeError, ValueError):
        raise PerfError("%s must be a number (got '%s')." % (label, value))


def fmt_number(value):
    return ("%g" % value) if isinstance(value, (int, float)) else str(value)


# ---------------------------------------------------------------- init / context

def cmd_init(args):
    project = Project(args.project)
    extra = {}
    if args.codebase_path:
        extra["codebasePaths"] = list(args.codebase_path)
    if args.legacy_path:
        extra["legacyCodebasePath"] = args.legacy_path
    project.create(args.by, extra)
    out("Created project '%s' at %s" % (project.name, project.dir))


def _merge_evidence(project, entries):
    stored = []
    for entry in entries:
        entry = dict(entry)
        raw = entry.get("path")
        if raw:
            candidate = Path(raw)
            inside = False
            try:
                inside = candidate.resolve().is_relative_to(project.dir.resolve())
            except (OSError, ValueError, AttributeError):
                inside = False
            if candidate.is_file() and not inside:
                entry["path"] = project.store_evidence(raw)
            elif not candidate.is_file() and not (project.dir / raw).is_file():
                raise PerfError("Evidence path not found: %s" % raw)
        stored.append(entry)
    return stored


def cmd_set_context(args):
    project = load_project(args)
    project.resolve_operator(args.by)
    context = project.context()
    before = copy.deepcopy(context)
    scope = context.setdefault("scope", {"generalScan": False, "journeys": [], "description": ""})

    if args.file:
        data = load_input(args.file)
        for key in ("codebasePaths", "legacyCodebasePath", "symptoms", "dataVolumes", "environment",
                    "stackDetected", "notes"):
            if key in data:
                context[key] = data[key]
        if "scope" in data:
            scope.update(data["scope"])
        if "evidence" in data:
            context["evidence"] = _merge_evidence(project, data["evidence"])
    if args.phase:
        context["phase"] = args.phase
    for path in args.codebase_path or []:
        if path not in context.setdefault("codebasePaths", []):
            context["codebasePaths"].append(path)
    if args.legacy_path:
        context["legacyCodebasePath"] = args.legacy_path
    if args.scope_description:
        scope["description"] = args.scope_description
    for journey in args.journey or []:
        if journey not in scope.setdefault("journeys", []):
            scope["journeys"].append(journey)
    if args.general_scan:
        scope["generalScan"] = True
    for symptom in args.symptom or []:
        context.setdefault("symptoms", []).append(symptom)
    for item in args.data_volume or []:
        head, _, note = item.partition("|")
        name, sep, value = head.partition("=")
        if not sep:
            raise PerfError("--data-volume must look like 'name=value|optional note' (got '%s')." % item)
        context.setdefault("dataVolumes", []).append({"name": name.strip(), "value": value.strip(),
                                                      "note": note.strip()})
    if args.environment:
        context["environment"] = args.environment
    for item in args.stack or []:
        parts = (item.split("|") + ["", "", "", ""])[:4]
        context.setdefault("stackDetected", []).append({
            "name": parts[0].strip(), "version": parts[1].strip(), "packs": split_csv(parts[2]),
            "confidence": parts[3].strip() or "Detected"})
    new_evidence = []
    for item in args.add_evidence or []:
        parts = (item.split("|") + ["", "", "", ""])[:4]
        entry = {"type": parts[0].strip(), "name": parts[1].strip(), "note": parts[3].strip()}
        if parts[2].strip():
            entry["path"] = parts[2].strip()
        new_evidence.append(entry)
    if new_evidence:
        context.setdefault("evidence", []).extend(_merge_evidence(project, new_evidence))
    if args.note:
        context.setdefault("notes", []).append({"at": now_iso(), "note": args.note})

    issues = [i for i in validate_context(context)]
    packs = set(available_packs())
    for item in context.get("stackDetected", []) or []:
        for pack in item.get("packs", []) or []:
            if pack not in packs:
                issues.append({"level": "error", "id": "context", "message": "Unknown stack pack '%s'. Available: %s."
                               % (pack, ", ".join(sorted(packs)))})
    out(format_issues([i for i in issues if i["level"] == "error"]) if has_errors(issues) else
        format_issues([i for i in issues if i["level"] == "warning"]))
    if has_errors(issues):
        raise PerfError("Context not saved: fix the errors above.")
    if context != before:
        project.save_context(context)
        project.log_change(args.by or context.get("operator"), "context-updated", "context", "")
    out("Context updated. Phase: %s. Stack: %s." % (context.get("phase"), stack_status(context)))


# ---------------------------------------------------------------- call paths

def cmd_save_callpath(args):
    project = load_project(args)
    by = project.resolve_operator(args.by)
    context = project.runtime_context()
    callpath = load_input(args.file)
    callpaths = project.callpaths()
    journey = callpath.get("journey")
    others = [c for c in callpaths if c["journey"] != journey]
    other_ids = {h["id"] for c in others for h in c.get("hops", [])}
    issues = validate_callpath(callpath, context, other_ids)
    out(format_issues(issues))
    if has_errors(issues):
        raise PerfError("Call path not saved: fix the errors above.")
    new_ids = {h["id"] for h in callpath["hops"]}
    orphaned = sorted({f["id"] for f in project.findings() if f.get("journey") == journey
                       and f.get("status", "Active") == "Active"
                       for hop_id in f.get("callPathHopIds", []) if hop_id not in new_ids})
    if orphaned:
        raise PerfError("Call path not saved: findings %s reference hop ids that are no longer in this journey. "
                        "Keep the hop ids or update those findings first." % ", ".join(orphaned))
    record = {"journey": journey, "summary": callpath.get("summary", ""), "hops": callpath["hops"],
              "savedAt": now_iso(), "savedBy": by}
    replaced = False
    for index, existing in enumerate(callpaths):
        if existing["journey"] == journey:
            callpaths[index] = record
            replaced = True
    if not replaced:
        callpaths.append(record)
    project.save_callpaths(callpaths)
    project.log_change(by, "callpath-saved", journey, "%d hops%s" % (len(record["hops"]),
                                                                    " (replaced)" if replaced else ""))
    out("Call path '%s' saved with %d hops." % (journey, len(record["hops"])))


# ---------------------------------------------------------------- findings

def _prepare_incoming(item):
    unknown = sorted(k for k in item if k not in ALLOWED_FINDING_KEYS and not k.startswith("_"))
    if unknown:
        raise PerfError("Finding '%s' has unknown field(s): %s. Allowed: %s." % (
            item.get("title") or item.get("id") or "(untitled)", ", ".join(unknown),
            ", ".join(sorted(ALLOWED_FINDING_KEYS))))
    clean = {k: copy.deepcopy(v) for k, v in item.items() if not k.startswith("_")}
    if isinstance(clean.get("estimatedImpact"), dict):
        clean["estimatedImpact"].setdefault("label", "Estimated")
    return clean


def cmd_add_findings(args):
    project = load_project(args)
    by = project.resolve_operator(args.by)
    data = load_input(args.file)
    batch = data["findings"] if isinstance(data, dict) else data
    if not isinstance(batch, list) or not batch:
        raise PerfError("Batch must be a non-empty list or {\"findings\": [...]}.")
    existing = project.findings()
    by_id = {f["id"]: f for f in existing}
    measurements = project.measurements()
    working = copy.deepcopy(existing)
    working_by_id = {f["id"]: f for f in working}
    touched, results = [], []
    counter = next_finding_number(existing)
    for item in batch:
        incoming = _prepare_incoming(item)
        fid = incoming.get("id")
        if fid:
            if not args.update:
                raise PerfError("Finding '%s' has an id. Ids are assigned by the toolkit; pass --update to revise an "
                                "existing finding." % fid)
            if fid not in by_id:
                raise PerfError("Finding id '%s' not found; omit the id to add a new finding." % fid)
            current = working_by_id[fid]
            changed = sorted(k for k in CONTENT_KEYS | {"status", "statusReason"}
                             if k in incoming and incoming[k] != current.get(k))
            if not changed:
                results.append((fid, "unchanged"))
                continue
            merged = dict(current)
            merged.update(incoming)
            if measurements_for(measurements, fid):
                merged["confidence"] = "Measured"
            merged["revision"] = current.get("revision", 1) + 1
            merged["revisionLog"] = list(current.get("revisionLog", [])) + [
                {"rev": merged["revision"], "at": now_iso(), "by": by, "changedFields": changed}]
            if set(changed) & CONTENT_KEYS:
                merged["review"] = None
            working_by_id[fid].clear()
            working_by_id[fid].update(merged)
            touched.append(fid)
            results.append((fid, "updated (%s)" % ", ".join(changed)))
        else:
            fid = "F-%03d" % counter
            counter += 1
            record = dict(incoming)
            record.update({"id": fid, "status": incoming.get("status", "Active"), "review": None, "revision": 1,
                           "revisionLog": [{"rev": 1, "at": now_iso(), "by": by, "changedFields": ["created"]}],
                           "createdAt": now_iso(), "createdBy": by})
            working.append(record)
            working_by_id[fid] = record
            touched.append(fid)
            results.append((fid, "added"))
    issues = validate_findings(working, project.runtime_context(), project.callpaths(), measurements, set(touched))
    out(format_issues(issues))
    if has_errors(issues):
        raise PerfError("No findings were saved (all-or-nothing): fix the errors above and resubmit the whole batch.")
    if touched:
        project.snapshot("add-findings")
        project.save_findings(working)
        for fid, what in results:
            if what != "unchanged":
                project.log_change(by, "finding-" + what.split(" ")[0], fid, what)
    for fid, what in results:
        out("%s %s" % (fid, what))
    out("%d finding(s) saved. Next: independent review by performance-reviewer." % len(touched))


def _select(findings, args):
    if getattr(args, "all", False):
        return [f for f in findings if f.get("status", "Active") == "Active"]
    ids = set(split_csv(getattr(args, "ids", None)))
    if not ids:
        raise PerfError("Select findings with --ids F-001,F-002 or --all.")
    missing = sorted(ids - {f["id"] for f in findings})
    if missing:
        raise PerfError("Unknown finding id(s): %s" % ", ".join(missing))
    return [f for f in findings if f["id"] in ids]


def cmd_review(args):
    project = load_project(args)
    by = args.by or "performance-reviewer"
    if args.status == "ChangesRequested" and not (args.notes or "").strip():
        raise PerfError("--notes is required with ChangesRequested: say what must change.")
    if args.notes and find_secret(args.notes):
        raise PerfError("Review notes contain credential-like content; remove it.")
    if args.journey:
        callpaths = project.callpaths()
        target = [c for c in callpaths if c["journey"] == args.journey]
        if not target:
            raise PerfError("Journey '%s' has no saved call path." % args.journey)
        target[0]["journeyReview"] = {"status": args.status, "by": by, "at": now_iso(), "notes": args.notes or ""}
        project.save_callpaths(callpaths)
        project.log_change(by, "journey-review-" + args.status.lower(), args.journey, args.notes or "")
        out("Call path '%s' review recorded: %s." % (args.journey, args.status))
        return
    findings = project.findings()
    selected = _select(findings, args)
    if not selected:
        raise PerfError("No active findings selected.")
    if args.status == "Approved":
        issues = validate_findings(findings, project.runtime_context(), project.callpaths(), project.measurements(),
                                   {f["id"] for f in selected})
        blocking = [i for i in issues if i["level"] == "error"]
        if blocking:
            out(format_issues(blocking))
            raise PerfError("Cannot approve findings that fail validation. Request changes instead.")
        same_author = [f["id"] for f in selected if str(f.get("createdBy", "")).strip().lower() == by.strip().lower()]
        if same_author:
            raise PerfError("Reviewer '%s' authored %s; review must be independent." % (by, ", ".join(same_author)))
    for finding in selected:
        finding["review"] = {"status": args.status, "by": by, "at": now_iso(), "notes": args.notes or "",
                             "revision": finding.get("revision", 1)}
    project.snapshot("review")
    project.save_findings(findings)
    for finding in selected:
        project.log_change(by, "review-" + args.status.lower(), finding["id"], args.notes or "")
    out("Review recorded for %d finding(s): %s." % (len(selected), args.status))


def cmd_record_measurement(args):
    project = load_project(args)
    by = project.resolve_operator(args.by)
    findings = project.findings()
    finding = next((f for f in findings if f["id"] == args.finding), None)
    if finding is None:
        raise PerfError("Finding '%s' not found." % args.finding)
    if finding.get("status", "Active") != "Active":
        raise PerfError("Finding %s is %s; measurements attach to Active findings." % (finding["id"],
                                                                                        finding.get("status")))
    for label, value in (("--metric", args.metric), ("--unit", args.unit), ("--source", args.source)):
        if not (value or "").strip():
            raise PerfError("%s is required." % label)
    if not DATE_RE.match(args.measured_on or ""):
        raise PerfError("--measured-on must be a date like 2026-12-15.")
    try:
        measured_on = datetime.date.fromisoformat(args.measured_on)
    except ValueError:
        raise PerfError("--measured-on is not a valid date.")
    if measured_on > datetime.date.today():
        raise PerfError("--measured-on is in the future.")
    before = number(args.before, "--before")
    after = number(args.after, "--after") if args.after is not None else None
    if before < 0 or (after is not None and after < 0):
        raise PerfError("Measured values cannot be negative.")
    text = " ".join([args.metric, args.unit, args.source, args.environment or "", args.notes or ""])
    secret = find_secret(text)
    if secret:
        raise PerfError("Measurement text contains a %s; redact it and resubmit." % secret)
    measurements = project.measurements()
    number_next = max([int(m["id"].split("-")[1]) for m in measurements] or [0]) + 1
    record = {"id": "M-%03d" % number_next, "findingId": finding["id"], "metric": args.metric.strip(),
              "unit": args.unit.strip(), "before": before, "after": after, "source": args.source.strip(),
              "measuredOn": args.measured_on, "environment": (args.environment or "").strip(),
              "notes": (args.notes or "").strip(), "recordedBy": by, "recordedAt": now_iso()}
    project.snapshot("record-measurement")
    measurements.append(record)
    project.save_measurements(measurements)
    finding["confidence"] = "Measured"
    finding["review"] = None
    finding["revision"] = finding.get("revision", 1) + 1
    finding.setdefault("revisionLog", []).append({"rev": finding["revision"], "at": now_iso(), "by": by,
                                                  "changedFields": ["confidence", "measurement " + record["id"]]})
    project.save_findings(findings)
    project.log_change(by, "measurement-recorded", finding["id"], "%s %s before=%s after=%s" % (
        record["id"], record["metric"], fmt_number(before), fmt_number(after) if after is not None else "-"))
    pct = improvement_pct(record)
    out("Recorded %s for %s: %s before %s %s%s." % (record["id"], finding["id"], record["metric"],
                                                    fmt_number(before), record["unit"],
                                                    (", after %s (%.1f%% lower)" % (fmt_number(after), pct))
                                                    if pct is not None and pct >= 0 else
                                                    (", after %s" % fmt_number(after) if after is not None else "")))
    out("Confidence is now Measured; the finding's review was reset so the reviewer can check the source.")


def cmd_retire(args):
    project = load_project(args)
    by = project.resolve_operator(args.by)
    findings = project.findings()
    selected = _select(findings, args)
    status = "Fixed" if args.fixed else "Retired"
    project.snapshot("retire")
    for finding in selected:
        finding["status"] = status
        finding["statusReason"] = args.reason
        finding["revision"] = finding.get("revision", 1) + 1
        finding.setdefault("revisionLog", []).append({"rev": finding["revision"], "at": now_iso(), "by": by,
                                                      "changedFields": ["status"]})
    project.save_findings(findings)
    for finding in selected:
        project.log_change(by, "finding-" + status.lower(), finding["id"], args.reason)
    out("%d finding(s) marked %s." % (len(selected), status))


# ---------------------------------------------------------------- validate / report / status

def cmd_validate(args):
    project = load_project(args)
    ids = set(split_csv(args.ids))
    issues = validate_project(project, ids or None)
    if args.json:
        out(json.dumps(issues, indent=2))
    else:
        out(format_issues(issues))
    if has_errors(issues):
        return 2
    return 0


def cmd_build_report(args):
    from perf_excel import build_excel
    from perf_report import build_html, build_markdown
    project = load_project(args)
    issues = validate_project(project)
    errors = [i for i in issues if i["level"] == "error"]
    if errors:
        out(format_issues(errors))
        raise PerfError("Report not built: fix the validation errors above.")
    context = project.context()
    if context.get("phase") in ("Intake", "StackDetection", "CallPath", "Analysis", "Review"):
        context["phase"] = "Report"
        project.save_context(context)
    project.log_change(project.resolve_operator(args.by), "report-built", "reports", "")
    files = build_html(project, project.reports_dir)
    files.append(build_markdown(project, project.reports_dir / "performance-report.md"))
    if not args.no_excel:
        files.append(build_excel(project))
    unreviewed = summarise(project.findings())["review"]
    out("Report built:")
    for path in files:
        out("  %s" % path)
    if unreviewed["NotReviewed"] or unreviewed["ChangesRequested"]:
        out("NOTE: %d finding(s) not reviewed and %d with changes requested; the report shows their state." % (
            unreviewed["NotReviewed"], unreviewed["ChangesRequested"]))


def _report_state(project):
    index = project.reports_dir / "index.html"
    if not index.exists():
        return "not built"
    newest = max(p.stat().st_mtime for p in (project.findings_path, project.measurements_path,
                                             project.callpaths_path, project.context_path))
    return "up to date" if index.stat().st_mtime >= newest else "stale (data changed since last build)"


def project_status(project):
    context, findings = project.context(), project.findings()
    callpaths, measurements = project.callpaths(), project.measurements()
    counts = summarise(findings)
    issues = validate_project(project)
    return {
        "project": project.name, "phase": context.get("phase"), "operator": context.get("operator"),
        "scope": context.get("scope"), "stack": stack_status(context),
        "callPaths": [{"journey": c["journey"], "hops": len(c["hops"]),
                       "review": (c.get("journeyReview") or {}).get("status", "NotReviewed")} for c in callpaths],
        "findings": counts, "measurements": len(measurements),
        "validation": {"errors": sum(1 for i in issues if i["level"] == "error"),
                       "warnings": sum(1 for i in issues if i["level"] == "warning")},
        "missingInputs": [m["item"] for m in missing_inputs(context, callpaths, findings)],
        "report": _report_state(project), "path": str(project.dir),
    }


def cmd_status(args):
    project = load_project(args)
    status = project_status(project)
    if args.json:
        out(json.dumps(status, indent=2))
        return
    counts = status["findings"]
    out("Project: %s (phase %s, operator %s)" % (status["project"], status["phase"], status["operator"]))
    out("Folder: %s" % status["path"])
    out("Stack: %s" % status["stack"])
    out("Call paths: %s" % (", ".join("%s (%d hops, review %s)" % (c["journey"], c["hops"], c["review"])
                                       for c in status["callPaths"]) or "none"))
    out("Active findings: %d  (High %d / Medium %d / Low %d; quick wins %d; retired %d; fixed %d)" % (
        counts["total"], counts["byImpact"]["High"], counts["byImpact"]["Medium"], counts["byImpact"]["Low"],
        counts["quickWins"], counts["retired"], counts["fixed"]))
    out("Confidence: Measured %d / Confirmed-in-code %d / Suspected %d" % (
        counts["byConfidence"]["Measured"], counts["byConfidence"]["Confirmed-in-code"],
        counts["byConfidence"]["Suspected-needs-measurement"]))
    out("Review: %d approved, %d changes requested, %d not reviewed (%s%% reviewed)" % (
        counts["review"]["Approved"], counts["review"]["ChangesRequested"], counts["review"]["NotReviewed"],
        counts["reviewedPct"]))
    out("Measurements recorded: %d" % status["measurements"])
    out("Validation: %d error(s), %d warning(s)" % (status["validation"]["errors"], status["validation"]["warnings"]))
    out("Report: %s" % status["report"])
    if status["missingInputs"]:
        out("Missing inputs:")
        for item in status["missingInputs"]:
            out("  - %s" % item)


def next_step(project):
    context, callpaths, findings = project.context(), project.callpaths(), project.findings()
    scope = context.get("scope") or {}
    active = active_findings(findings)
    py = "python .github/skills/performance-analysis/scripts/perf_analysis.py"
    if not context.get("codebasePaths") or not (scope.get("journeys") or scope.get("generalScan")):
        return {"step": "intake", "agent": "performance-analyst",
                "message": "Record the codebase path(s) and the journey scope (or a general scan).",
                "command": "%s set-context --project %s --codebase-path <path> --journey \"<journey>\"" % (
                    py, project.name)}
    if not context.get("stackDetected"):
        return {"step": "stack-detection", "agent": "performance-analyst",
                "message": "Detect the stack from project files and record it with the packs to load "
                           "(use confidence Unknown and pack generic if it cannot be identified).",
                "command": "%s set-context --project %s --stack \"name|version|pack1,pack2|Detected\"" % (
                    py, project.name)}
    journeys = scope.get("journeys") or []
    unsaved = [j for j in journeys if j not in {c["journey"] for c in callpaths}]
    if unsaved:
        return {"step": "call-path", "agent": "performance-analyst",
                "message": "Trace and save the call path for: %s." % "; ".join(unsaved),
                "command": "%s save-callpath --project %s --file <callpath.json>" % (py, project.name)}
    if not active:
        return {"step": "analysis", "agent": "performance-analyst",
                "message": "Analyse each hop against the stack packs and record findings.",
                "command": "%s add-findings --project %s --file <findings.json>" % (py, project.name)}
    issues = validate_project(project)
    errors = [i for i in issues if i["level"] == "error"]
    if errors:
        return {"step": "fix-validation", "agent": "performance-analyst",
                "message": "%d validation error(s); first: [%s] %s" % (len(errors), errors[0]["id"],
                                                                         errors[0]["message"]),
                "command": "%s validate --project %s" % (py, project.name)}
    changes = [f["id"] for f in active if (f.get("review") or {}).get("status") == "ChangesRequested"]
    if changes:
        return {"step": "revise", "agent": "performance-analyst",
                "message": "Reviewer requested changes on: %s. Revise with add-findings --update." % ", ".join(changes),
                "command": "%s add-findings --project %s --file <revised.json> --update" % (py, project.name)}
    unreviewed = [f["id"] for f in active if not f.get("review")]
    if unreviewed:
        return {"step": "independent-review", "agent": "performance-reviewer",
                "message": "Delegate independent review of: %s." % ", ".join(unreviewed),
                "command": "%s review --project %s --ids %s --status Approved|ChangesRequested" % (
                    py, project.name, ",".join(unreviewed))}
    pending_journeys = [c["journey"] for c in callpaths if not c.get("journeyReview")]
    if pending_journeys:
        return {"step": "journey-review", "agent": "performance-reviewer",
                "message": "Review call-path coverage for: %s (missed hotspots along the path)." %
                           "; ".join(pending_journeys),
                "command": "%s review --project %s --journey \"<journey>\" --status Approved|ChangesRequested" % (
                    py, project.name)}
    state = _report_state(project)
    if state != "up to date":
        return {"step": "build-report", "agent": "performance-analyst",
                "message": "All findings approved; report is %s." % state,
                "command": "%s build-report --project %s" % (py, project.name)}
    top = [f for f in ranked(active) if f["confidence"] != "Measured"][:3]
    if top:
        return {"step": "measure", "agent": "developer",
                "message": "Report is built. Ask the developer to measure the top items and provide the output: %s" %
                           " | ".join("%s: %s" % (f["id"], f["howToConfirm"]) for f in top),
                "command": "%s record-measurement --project %s --finding %s --metric <m> --unit <u> --before <n> "
                           "--source \"<where the output came from>\" --measured-on YYYY-MM-DD" % (
                               py, project.name, top[0]["id"])}
    return {"step": "done", "agent": "performance-analyst",
            "message": "Everything is reviewed, reported and measured. After fixes are applied, record 'after' "
                       "measurements and mark findings fixed with retire --fixed.", "command": ""}


def cmd_next_step(args):
    project = load_project(args)
    step = next_step(project)
    if args.json:
        out(json.dumps(step, indent=2))
    else:
        out("Next step: %s (%s)" % (step["step"], step["agent"]))
        out(step["message"])
        if step["command"]:
            out("Command: %s" % step["command"])


# ---------------------------------------------------------------- parser

def build_parser():
    parser = argparse.ArgumentParser(description="Performance-analysis toolkit (JSON canonical; reports generated).")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--project", required=True)
        p.add_argument("--by", help="Operator name (defaults to the project operator)")
        p.set_defaults(func=func)
        return p

    p = add("init", cmd_init, "Create the project folder")
    p.add_argument("--codebase-path", action="append")
    p.add_argument("--legacy-path")
    p = add("set-context", cmd_set_context, "Record or update intake context (scope, symptoms, volumes, stack, evidence)")
    p.add_argument("--file", help="Intake JSON (see assets/intake.template.json); lists in it replace stored lists")
    p.add_argument("--phase", choices=PHASES)
    p.add_argument("--codebase-path", action="append")
    p.add_argument("--legacy-path")
    p.add_argument("--scope-description")
    p.add_argument("--journey", action="append")
    p.add_argument("--general-scan", action="store_true")
    p.add_argument("--symptom", action="append")
    p.add_argument("--data-volume", action="append", help="'name=value|optional note'")
    p.add_argument("--environment")
    p.add_argument("--stack", action="append", help="'name|version|pack1,pack2|Detected|Assumed|Unknown'")
    p.add_argument("--add-evidence", action="append", help="'Type|name|path-to-file|note'")
    p.add_argument("--note")
    p = add("save-callpath", cmd_save_callpath, "Save the call path for one journey (replaces the same journey)")
    p.add_argument("--file", required=True)
    p = add("add-findings", cmd_add_findings, "Add or update findings from JSON (all-or-nothing validation)")
    p.add_argument("--file", required=True)
    p.add_argument("--update", action="store_true", help="Allow revising existing findings that carry an id")
    p = add("review", cmd_review, "Record the independent reviewer's verdict")
    p.add_argument("--ids")
    p.add_argument("--all", action="store_true")
    p.add_argument("--journey", help="Review the call path / hotspot coverage of a journey instead of findings")
    p.add_argument("--status", required=True, choices=REVIEW_STATUSES)
    p.add_argument("--notes")
    p = add("record-measurement", cmd_record_measurement,
            "Attach developer-provided measured values to a finding (the only way to label it Measured)")
    p.add_argument("--finding", required=True)
    p.add_argument("--metric", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--before", required=True)
    p.add_argument("--after")
    p.add_argument("--source", required=True, help="Where the values came from (tool, file, who ran it)")
    p.add_argument("--measured-on", required=True, help="YYYY-MM-DD")
    p.add_argument("--environment")
    p.add_argument("--notes")
    p = add("retire", cmd_retire, "Retire findings, or mark them Fixed with --fixed (kept in history)")
    p.add_argument("--ids")
    p.add_argument("--all", action="store_true")
    p.add_argument("--reason", required=True)
    p.add_argument("--fixed", action="store_true")
    p = add("validate", cmd_validate, "Deterministic quality gate")
    p.add_argument("--ids")
    p.add_argument("--json", action="store_true")
    p = add("build-report", cmd_build_report, "Build HTML, Markdown and Excel reports (fails on validation errors)")
    p.add_argument("--no-excel", action="store_true")
    p = add("status", cmd_status, "Project summary")
    p.add_argument("--json", action="store_true")
    p = add("next-step", cmd_next_step, "What to do next")
    p.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except PerfError as exc:
        print("ERROR: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
