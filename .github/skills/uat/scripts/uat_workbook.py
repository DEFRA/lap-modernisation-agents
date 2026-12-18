#!/usr/bin/env python
"""UAT toolkit command line. Canonical state is JSON per project; Excel and HTML are generated.

Usage: python uat_workbook.py <command> --project <name> [options]
Run with -h for the command list. Environment variable UAT_PROJECTS_ROOT overrides the
default <repo>/uat-projects location.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from uat_core import (OUTCOMES, XM_CODE, XM_MODULE, Project, UatError, active_scenarios, copy_evidence,  # noqa: E402
                      effective_results, find_run, latest_run_no, now_iso, order_scope, outcome_of,
                      read_json_file, scenario_accounts, summarise, pass_rate, write_json_file)
from uat_validate import format_issues, has_errors, validate_plan, validate_project, validate_scenario  # noqa: E402

DEFINITION_FIELDS = ["module", "title", "type", "priority", "severity", "smoke", "regression", "roles", "accounts",
                     "modulesInvolved", "dependsOn", "sourceRef", "covers", "preconditions", "dataStrategy",
                     "testData", "gherkin", "steps", "expected", "requiresHumanConfirmation"]
URL_SECRET_RE = re.compile(r"(//[^/\s:@]+:[^/\s@]+@)|([?&](password|pwd|token|key|secret|sig)=)", re.IGNORECASE)


def out(text=""):
    print(text)


def load_input(path):
    if not path or not Path(path).is_file():
        raise UatError("Input file not found: %s" % path)
    return read_json_file(path)


def split_csv(value):
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def select_scenarios(project, args):
    scenarios = active_scenarios(project.scenarios())
    ids = set(split_csv(getattr(args, "ids", None)))
    module = getattr(args, "module", None)
    if getattr(args, "all", False):
        return scenarios
    return [s for s in scenarios if (not ids or s["id"] in ids) and (not module or s["module"] == module)
            and (ids or module)]


# ---------------------------------------------------------------- project / plan

def cmd_init(args):
    project = Project(args.project)
    extra = {}
    if args.target_path:
        extra["targetCodebasePath"] = args.target_path
    if args.legacy_path:
        extra["legacyCodebasePath"] = args.legacy_path
    project.create(args.by, extra)
    out("Created project '%s' at %s" % (project.name, project.dir))


def cmd_set_context(args):
    project = Project(args.project)
    project.require()
    context = project.context()
    if args.phase:
        context["phase"] = args.phase
    if args.target_path:
        context["targetCodebasePath"] = args.target_path
    if args.legacy_path:
        context["legacyCodebasePath"] = args.legacy_path
    for doc in args.add_document or []:
        context.setdefault("documents", []).append(doc)
    if args.note:
        context.setdefault("notes", []).append({"at": now_iso(), "note": args.note})
    write_json_file(project.context_path, context)
    out("Context updated. Phase: %s" % context.get("phase"))


def cmd_save_plan(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    new_plan = load_input(args.file)
    old_plan = project.plan()
    new_plan.setdefault("approval", None)
    issues = validate_plan(new_plan)
    out(format_issues(issues))
    if has_errors(issues):
        raise UatError("Plan not saved: fix the errors above.")
    comparable = lambda p: {k: v for k, v in p.items() if k != "approval"}  # noqa: E731
    if comparable(new_plan) != comparable(old_plan):
        new_plan["approval"] = None
        project.log_change(by, "plan-saved", "plan", "Plan updated; approval reset.")
    else:
        new_plan["approval"] = old_plan.get("approval")
    write_json_file(project.plan_path, new_plan)
    out("Plan saved. Approved: %s" % bool(new_plan["approval"]))


def cmd_approve_plan(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    plan = project.plan()
    if not plan.get("modules"):
        raise UatError("Plan has no modules.")
    issues = validate_plan(plan)
    if has_errors(issues):
        raise UatError(format_issues(issues))
    plan["approval"] = {"by": by, "at": now_iso()}
    write_json_file(project.plan_path, plan)
    project.log_change(by, "plan-approved", "plan", "")
    out("Plan approved by %s." % by)


# ---------------------------------------------------------------- scenarios

def _next_number(existing, code):
    pattern = re.compile(r"^%s-(\d+)$" % re.escape(code))
    numbers = [int(m.group(1)) for s in existing for m in [pattern.match(s["id"])] if m]
    return max(numbers, default=0) + 1


def cmd_add_scenarios(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    plan = project.plan()
    data = load_input(args.file)
    batch = data["scenarios"] if isinstance(data, dict) else data
    existing = project.scenarios()
    by_id = {s["id"]: s for s in existing}
    codes = {m["name"]: m["code"] for m in plan.get("modules", [])}
    codes[XM_MODULE] = XM_CODE
    module_roles = {m["name"]: set(m.get("roles", [])) for m in plan.get("modules", [])}
    all_roles = set().union(*module_roles.values()) if module_roles else set()

    prepared, errors = [], []
    working = list(existing)
    for item in batch:
        item = dict(item)
        if item.get("type") == "CrossModule" and not item.get("module"):
            item["module"] = XM_MODULE
        if item.get("module") not in codes:
            errors.append({"level": "error", "id": item.get("id") or "(new)",
                           "message": "Module '%s' is not in the plan." % item.get("module")})
            continue
        if not item.get("id"):
            item["id"] = "%s-%03d" % (codes[item["module"]], _next_number(working, codes[item["module"]]))
        elif item["id"] in by_id and not args.update:
            errors.append({"level": "error", "id": item["id"], "message": "Already exists. Use --update to change it."})
            continue
        previous = by_id.get(item["id"])
        scenario = dict(previous) if previous else {"status": "Active", "revision": 1, "smoke": False,
                                                       "regression": False, "review": {"status": "Pending"},
                                                       "approval": None}
        changed = [k for k in DEFINITION_FIELDS if k in item and item[k] != scenario.get(k)]
        scenario.update({k: item[k] for k in DEFINITION_FIELDS if k in item})
        scenario["id"] = item["id"]
        if previous and changed:
            scenario["revision"] = previous.get("revision", 1) + 1
            scenario["review"] = {"status": "Pending"}
            scenario["approval"] = None
        scenario["_changed"] = changed
        prepared.append(scenario)
        working = [s for s in working if s["id"] != scenario["id"]] + [scenario]

    known = {s["id"] for s in working}
    issues = list(errors)
    for scenario in prepared:
        roles_ok = all_roles if scenario["module"] == XM_MODULE else module_roles.get(scenario["module"], set())
        issues.extend(validate_scenario(scenario, plan, known, roles_ok))
    out(format_issues(issues))
    if has_errors(issues):
        raise UatError("No scenarios saved (all-or-nothing): fix the errors above and resubmit.")

    for scenario in prepared:
        changed = scenario.pop("_changed")
        existed = scenario["id"] in by_id
        if existed:
            existing = [scenario if s["id"] == scenario["id"] else s for s in existing]
        else:
            existing.append(scenario)
        project.log_change(by, "scenario-updated" if existed else "scenario-added", scenario["id"],
                           ("Changed: %s. Review and approval reset." % ", ".join(changed)) if existed else scenario.get("title", ""))
    project.save_scenarios(existing)
    out("Saved %d scenario(s): %s" % (len(prepared), ", ".join(s["id"] for s in prepared)))


def cmd_retire(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    scenarios = project.scenarios()
    ids = set(split_csv(args.ids))
    hit = 0
    for scenario in scenarios:
        if scenario["id"] in ids:
            scenario["status"], scenario["retiredReason"] = "Retired", args.reason
            project.log_change(by, "scenario-retired", scenario["id"], args.reason)
            hit += 1
    if hit != len(ids):
        raise UatError("Some ids were not found.")
    project.save_scenarios(scenarios)
    out("Retired %d scenario(s). History is kept." % hit)


def cmd_review(args):
    project = Project(args.project)
    project.require()
    by = args.by or "uat-reviewer"
    plan, scenarios = project.plan(), project.scenarios()
    chosen = {s["id"] for s in select_scenarios(project, args)}
    if not chosen:
        raise UatError("No scenarios selected (use --ids, --module or --all).")
    known = {s["id"] for s in scenarios}
    module_roles = {m["name"]: set(m.get("roles", [])) for m in plan.get("modules", [])}
    all_roles = set().union(*module_roles.values()) if module_roles else set()
    for scenario in scenarios:
        if scenario["id"] not in chosen:
            continue
        if args.status == "Approved":
            roles = all_roles if scenario["module"] == XM_MODULE else module_roles.get(scenario["module"], set())
            issues = validate_scenario(scenario, plan, known, roles)
            if has_errors(issues):
                raise UatError("Cannot approve %s:\n%s" % (scenario["id"], format_issues(issues)))
        scenario["review"] = {"status": args.status, "by": by, "at": now_iso(), "notes": args.notes or ""}
        project.log_change(by, "review-" + args.status.lower(), scenario["id"], args.notes or "")
    project.save_scenarios(scenarios)
    out("Review status '%s' recorded for %d scenario(s)." % (args.status, len(chosen)))


def cmd_approve_scenarios(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    scenarios = project.scenarios()
    chosen = {s["id"] for s in select_scenarios(project, args)}
    if not chosen:
        raise UatError("No scenarios selected (use --ids, --module or --all).")
    for scenario in scenarios:
        if scenario["id"] in chosen:
            if (scenario.get("review") or {}).get("status") != "Approved":
                raise UatError("%s has not been approved by the reviewer yet." % scenario["id"])
            scenario["approval"] = {"by": by, "at": now_iso()}
            project.log_change(by, "scenario-approved", scenario["id"], "")
    project.save_scenarios(scenarios)
    out("Human approval recorded by %s for %d scenario(s)." % (by, len(chosen)))


def cmd_validate(args):
    project = Project(args.project)
    project.require()
    ids = set(split_csv(args.ids)) or None
    issues = validate_project(project, args.module, ids, args.for_execution)
    out(format_issues(issues))
    return 2 if has_errors(issues) else 0


# ---------------------------------------------------------------- workbook

def _exit_lines(project):
    from uat_report import exit_check
    runs = project.runs()
    if not runs:
        return []
    return exit_check(project.plan(), project.scenarios(), effective_results(runs), project.defects())


def cmd_build_excel(args):
    from uat_excel import build_workbook
    project = Project(args.project)
    project.require()
    path = build_workbook(project, _exit_lines(project))
    out("Workbook written: %s" % path)


def cmd_import_excel(args):
    from uat_excel import build_workbook, import_workbook
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    changes = import_workbook(project, by)
    if not changes:
        out("No changes found in the workbook.")
        return 0
    for sid, fields in changes:
        out("%s: %s" % (sid, ", ".join(fields)))
    issues = validate_project(project, None, {sid for sid, _ in changes})
    out(format_issues([i for i in issues if i["id"] in {sid for sid, _ in changes}]))
    build_workbook(project, _exit_lines(project))
    out("Imported %d changed scenario(s); review and approval were reset for them. Workbook regenerated." % len(changes))
    return 0


# ---------------------------------------------------------------- runs

def _snapshot(project, next_run):
    project.history_dir.mkdir(parents=True, exist_ok=True)
    stamp = now_iso().replace(":", "").replace("-", "")[:15]
    import shutil
    for source in (project.workbook_path, project.scenarios_path, project.runs_path, project.plan_path, project.defects_path):
        if source.exists():
            shutil.copy2(source, project.history_dir / ("before-run-%03d-%s-%s" % (next_run, stamp, source.name)))


def cmd_start_run(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    plan, runs = project.plan(), project.runs()
    if not plan.get("approval"):
        raise UatError("Plan is not approved. Run approve-plan first.")
    if any(r["status"] == "Open" for r in runs):
        raise UatError("Run %d is still open. Continue it or close-run first." % [r for r in runs if r["status"] == "Open"][0]["runNo"])
    if not re.match(r"^https?://", args.env_url or "", re.IGNORECASE):
        raise UatError("--env-url must be an http(s) URL.")
    if URL_SECRET_RE.search(args.env_url):
        raise UatError("Environment URL appears to contain credentials or a token. Remove them: never store secrets.")
    if plan.get("entryCriteria") and not args.entry_confirmed:
        raise UatError("Entry criteria not confirmed. Ask the human to confirm each item, then pass --entry-confirmed:\n- "
                       + "\n- ".join(plan["entryCriteria"]))

    scenarios = active_scenarios(project.scenarios())
    by_id = {s["id"]: s for s in scenarios}
    effective = effective_results(runs)
    modules = set(split_csv(args.modules))
    chosen = set()
    if args.all:
        chosen = set(by_id)
    if args.ids:
        chosen |= set(split_csv(args.ids))
    if modules:
        chosen |= {s["id"] for s in scenarios if s["module"] in modules and (not args.smoke)}
    if args.smoke:
        chosen |= {s["id"] for s in scenarios if s.get("smoke") and (not modules or s["module"] in modules)}
    if args.include_cross_module:
        chosen |= {s["id"] for s in scenarios if s["module"] == XM_MODULE and
                   (not modules or set(s.get("modulesInvolved", [])) <= modules)}
    if args.rerun_failed:
        failed = {i for i, r in effective.items() if r["outcome"] in ("Issue", "Blocked", "Pending human confirmation") and i in by_id}
        stale = {i for i, r in effective.items() if i in by_id and r.get("scenarioRevision") != by_id[i].get("revision", 1)}
        chosen |= failed | stale
        if args.with_regression:
            touched = {by_id[i]["module"] for i in failed | stale}
            chosen |= {s["id"] for s in scenarios if s.get("regression") and s["module"] in touched}
    unknown = chosen - set(by_id)
    if unknown:
        raise UatError("Unknown or retired scenario ids: %s" % ", ".join(sorted(unknown)))
    if not chosen:
        raise UatError("Run scope is empty. Use --modules, --ids, --smoke, --all or --rerun-failed.")

    issues = validate_project(project, None, chosen, for_execution=True)
    blocking = [i for i in issues if i["level"] == "error"]
    if blocking:
        out(format_issues(blocking))
        raise UatError("Scope contains scenarios that are not ready for execution.")

    run_no = latest_run_no(runs) + 1
    _snapshot(project, run_no)
    ordered = order_scope(plan, by_id, chosen)
    runs.append({"runNo": run_no, "status": "Open", "startedAt": now_iso(), "completedAt": None,
                 "environmentUrl": args.env_url, "buildVersion": args.build or "", "executedBy": by,
                 "scope": ordered, "entryChecklist": plan.get("entryCriteria", []), "results": []})
    project.save_runs(runs)
    project.log_change(by, "run-started", "run-%03d" % run_no, "%d scenarios at %s" % (len(ordered), args.env_url))
    out("Run %d started: %d scenario(s) in scope." % (run_no, len(ordered)))
    out("Order: " + ", ".join(ordered))


def cmd_next(args):
    project = Project(args.project)
    project.require()
    runs, plan = project.runs(), project.plan()
    run = find_run(runs, args.run)
    by_id = {s["id"]: s for s in project.scenarios()}
    done = {r["scenarioId"] for r in run["results"]}
    effective = effective_results(runs)
    rows = []
    for sid in run["scope"]:
        if sid in done:
            continue
        s = by_id[sid]
        if args.role and args.role not in s.get("roles", []):
            continue
        unmet = [d for d in s.get("dependsOn", []) if outcome_of(d, effective) != "As Expected"]
        rows.append({"id": sid, "module": s["module"], "title": s["title"], "type": s["type"],
                     "roles": s.get("roles", []), "accounts": scenario_accounts(plan, s),
                     "smoke": bool(s.get("smoke")), "unmetDependencies": unmet})
    rows = rows[: args.limit] if args.limit else rows
    if args.json:
        out(json.dumps(rows, indent=2))
        return
    out("Remaining in run %d: %d" % (args.run, len(rows)))
    for r in rows:
        dep = "  !! depends on not-passed: %s" % ", ".join(r["unmetDependencies"]) if r["unmetDependencies"] else ""
        accounts = "; ".join("%s=%s" % kv for kv in r["accounts"].items())
        out("%-10s %-16s %-11s %s [%s]%s" % (r["id"], r["module"][:16], r["type"], r["title"], accounts, dep))


def _update_defects(project, scenario, run_no, result):
    defects = project.defects()
    open_defect = next((d for d in defects if d["scenarioId"] == scenario["id"] and d["status"] == "Open"), None)
    if result["outcome"] == "Issue":
        if not open_defect:
            number = max((int(d["id"].split("-")[1]) for d in defects), default=0) + 1
            open_defect = {"id": "DEF-%03d" % number, "scenarioId": scenario["id"], "module": scenario["module"],
                           "severity": result.get("observedSeverity") or scenario["severity"], "status": "Open",
                           "openedRun": run_no, "summary": (result.get("actual") or "")[:200], "occurrences": []}
            defects.append(open_defect)
        open_defect["occurrences"].append({"runNo": run_no, "at": now_iso(), "actual": result.get("actual", "")})
        result["defectRef"] = open_defect["id"]
    elif result["outcome"] == "As Expected" and open_defect:
        open_defect["status"], open_defect["closedRun"] = "Verified Fixed", run_no
        result["defectRef"] = open_defect["id"]
    project.save_defects(defects)


def _check_result_rules(scenario, result):
    outcome = result.get("outcome")
    if outcome not in OUTCOMES or outcome == "Not Run":
        raise UatError("outcome must be one of: As Expected, Issue, Blocked, Pending human confirmation.")
    need = []
    if outcome in ("As Expected", "Issue"):
        need += ["actual", "evidenceExcerpt", "actionLog", "rolesVerified"]
    if outcome == "Issue":
        need += ["reproSteps", "testDataUsed"]
    if outcome == "Blocked":
        need += ["blockedReason"]
    if outcome == "Pending human confirmation":
        need += ["pendingReason", "actionLog"]
    missing = [k for k in need if not result.get(k)]
    if missing:
        raise UatError("Result for %s is missing: %s. No result without evidence." % (scenario["id"], ", ".join(missing)))
    if outcome in ("As Expected", "Issue"):
        verified = {v.get("role") for v in result["rolesVerified"] if v.get("observedIdentity") and v.get("humanConfirmed")}
        absent = [r for r in scenario.get("roles", []) if r not in verified]
        if absent:
            raise UatError("Role(s) not verified from the page and confirmed by the human: %s." % ", ".join(absent))
        has_human_step = any(s.get("kind") == "human-confirm" for s in scenario.get("steps", []))
        if (has_human_step or scenario.get("requiresHumanConfirmation")) and not result.get("humanConfirmations"):
            raise UatError("%s has human-confirm steps: record 'humanConfirmations' (or use Pending human "
                           "confirmation until the human answers)." % scenario["id"])


def cmd_record_result(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    runs = project.runs()
    run = find_run(runs, args.run)
    if run["status"] != "Open":
        raise UatError("Run %d is closed." % args.run)
    result = load_input(args.file)
    scenarios = {s["id"]: s for s in project.scenarios()}
    sid = result.get("scenarioId")
    if sid not in run["scope"]:
        raise UatError("Scenario %s is not in the scope of run %d." % (sid, args.run))
    scenario = scenarios[sid]
    _check_result_rules(scenario, result)
    existing = next((r for r in run["results"] if r["scenarioId"] == sid), None)
    record = {k: result[k] for k in ("scenarioId", "outcome", "actual", "evidenceExcerpt", "actionLog", "reproSteps",
                                     "testDataUsed", "observedSeverity", "blockedReason", "pendingReason",
                                     "rolesVerified", "humanConfirmations") if k in result}
    record["evidence"] = copy_evidence(project, args.run, sid, result.get("evidence"))
    record["completedAt"] = now_iso()
    record["scenarioRevision"] = scenario.get("revision", 1)
    record["attempt"] = (existing or {}).get("attempt", 0) + 1
    _update_defects(project, scenario, args.run, record)
    run["results"] = [r for r in run["results"] if r["scenarioId"] != sid] + [record]
    project.save_runs(runs)
    project.log_change(by, "result-recorded", sid, "%s (run %d, attempt %d)" % (record["outcome"], args.run, record["attempt"]))
    out("%s recorded: %s%s" % (sid, record["outcome"], (" -> " + record["defectRef"]) if record.get("defectRef") else ""))
    if record["attempt"] > 1:
        out("WARNING: attempt %d recorded for %s. Retrying until pass is not allowed; this is logged." % (record["attempt"], sid))


def cmd_confirm_pending(args):
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    runs = project.runs()
    data = load_input(args.file)
    sid = data.get("scenarioId")
    run = next((r for r in sorted(runs, key=lambda r: -r["runNo"])
                if any(x["scenarioId"] == sid and x["outcome"] == "Pending human confirmation" for x in r["results"])), None)
    if not run:
        raise UatError("No pending-confirmation result found for %s." % sid)
    record = next(x for x in run["results"] if x["scenarioId"] == sid)
    scenario = next(s for s in project.scenarios() if s["id"] == sid)
    if data.get("outcome") not in ("As Expected", "Issue"):
        raise UatError("outcome must be 'As Expected' or 'Issue'.")
    if not data.get("note") or not data.get("confirmedBy"):
        raise UatError("'note' (what the human reported) and 'confirmedBy' are required.")
    updated = dict(record)
    updated["outcome"] = data["outcome"]
    updated["confirmation"] = {"by": data["confirmedBy"], "at": now_iso(), "note": data["note"]}
    updated["humanConfirmations"] = (record.get("humanConfirmations") or []) + [updated["confirmation"]]
    for key in ("actual", "reproSteps", "testDataUsed", "observedSeverity", "evidenceExcerpt", "rolesVerified", "actionLog"):
        if data.get(key):
            updated[key] = data[key]
    updated.pop("pendingReason", None)
    _check_result_rules(scenario, updated)
    _update_defects(project, scenario, run["runNo"], updated)
    run["results"] = [updated if x["scenarioId"] == sid else x for x in run["results"]]
    project.save_runs(runs)
    project.log_change(by, "pending-confirmed", sid, "%s by %s: %s" % (data["outcome"], data["confirmedBy"], data["note"]))
    out("%s confirmed as '%s' (run %d). Rebuild reports with close-run or build-report." % (sid, data["outcome"], run["runNo"]))


def cmd_close_run(args):
    from uat_excel import build_workbook
    from uat_report import build_reports
    project = Project(args.project)
    project.require()
    by = project.resolve_operator(args.by)
    runs = project.runs()
    run = find_run(runs, args.run)
    if run["status"] != "Open":
        raise UatError("Run %d is already closed." % args.run)
    done = {r["scenarioId"] for r in run["results"]}
    remaining = [s for s in run["scope"] if s not in done]
    run["status"] = "Completed" if not remaining else "Partial"
    run["completedAt"] = now_iso()
    project.save_runs(runs)
    project.log_change(by, "run-closed", "run-%03d" % args.run, "%s; %d scenario(s) not recorded" % (run["status"], len(remaining)))
    build_workbook(project, _exit_lines(project))
    files = build_reports(project, args.run)
    out("Run %d %s. Not recorded: %s" % (args.run, run["status"], ", ".join(remaining) or "none"))
    out("Workbook: %s" % project.workbook_path)
    out("Dashboard: %s" % files[0])
    for line in _exit_lines(project):
        out("Exit: %-40s %-8s %s" % tuple(line))


def cmd_build_report(args):
    from uat_excel import build_workbook
    from uat_report import build_reports
    project = Project(args.project)
    project.require()
    files = build_reports(project, args.run)
    build_workbook(project, _exit_lines(project))
    out("Reports written (%d files). Dashboard: %s" % (len(files), files[0]))


def cmd_status(args):
    project = Project(args.project)
    project.require()
    context, plan, scenarios, runs = project.context(), project.plan(), project.scenarios(), project.runs()
    effective = effective_results(runs)
    summary = summarise(scenarios, effective)
    out("Project: %s | Phase: %s | Operator: %s" % (project.name, context.get("phase"), context.get("operator")))
    out("Target: %s | Legacy: %s" % (context.get("targetCodebasePath"), context.get("legacyCodebasePath")))
    out("Plan approved: %s" % ((plan.get("approval") or {}).get("by") or "NO"))
    out("Modules / authored / reviewed / human-approved / pass%:")
    for module in plan.get("modules", []):
        mine = [s for s in active_scenarios(scenarios) if s["module"] == module["name"]]
        counts = summary["byModule"].get(module["name"])
        out("  %-24s %3d  %3d  %3d  %s" % (module["name"], len(mine),
                                           sum(1 for s in mine if (s.get("review") or {}).get("status") == "Approved"),
                                           sum(1 for s in mine if (s.get("approval") or {}).get("by")),
                                           ("%s%%" % pass_rate(counts)) if counts else "-"))
    xm = [s for s in active_scenarios(scenarios) if s["module"] == XM_MODULE]
    if xm:
        out("  %-24s %3d" % (XM_MODULE, len(xm)))
    open_run = next((r for r in runs if r["status"] == "Open"), None)
    out("Open run: %s" % ("Run %d (%d/%d recorded) at %s" % (open_run["runNo"], len(open_run["results"]), len(open_run["scope"]),
                                                              open_run["environmentUrl"]) if open_run else "none"))
    pending = [i for i, r in effective.items() if r["outcome"] == "Pending human confirmation"]
    out("Pending human confirmation: %s" % (", ".join(pending) or "none"))
    open_defects = [d for d in project.defects() if d["status"] == "Open"]
    out("Open defects: %s" % (", ".join("%s(%s)" % (d["id"], d["scenarioId"]) for d in open_defects) or "none"))
    out("Open questions: %d" % sum(1 for q in plan.get("openQuestions", []) if q.get("status", "Open") == "Open"))


def build_parser():
    parser = argparse.ArgumentParser(description="UAT toolkit")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--project", required=True)
        p.add_argument("--by", help="Operator name (defaults to the project operator)")
        p.set_defaults(func=func)
        return p

    p = add("init", cmd_init, "Create a project folder")
    p.add_argument("--target-path")
    p.add_argument("--legacy-path")
    p = add("set-context", cmd_set_context, "Update intake context")
    p.add_argument("--phase")
    p.add_argument("--target-path")
    p.add_argument("--legacy-path")
    p.add_argument("--add-document", action="append")
    p.add_argument("--note")
    p = add("save-plan", cmd_save_plan, "Save plan JSON (resets approval if changed)")
    p.add_argument("--file", required=True)
    add("approve-plan", cmd_approve_plan, "Record human approval of the plan")
    p = add("add-scenarios", cmd_add_scenarios, "Add or update scenarios from JSON (all-or-nothing)")
    p.add_argument("--file", required=True)
    p.add_argument("--update", action="store_true")
    p = add("retire", cmd_retire, "Retire scenarios (kept in history)")
    p.add_argument("--ids", required=True)
    p.add_argument("--reason", required=True)
    for name, func, help_text in (("review", cmd_review, "Record reviewer verdict"),
                                  ("approve-scenarios", cmd_approve_scenarios, "Record human approval of scenarios")):
        p = add(name, func, help_text)
        p.add_argument("--ids")
        p.add_argument("--module")
        p.add_argument("--all", action="store_true")
        if name == "review":
            p.add_argument("--status", required=True, choices=["Approved", "ChangesRequested"])
            p.add_argument("--notes")
    p = add("validate", cmd_validate, "Deterministic quality gate")
    p.add_argument("--module")
    p.add_argument("--ids")
    p.add_argument("--for-execution", action="store_true")
    add("build-excel", cmd_build_excel, "Generate the workbook")
    add("import-excel", cmd_import_excel, "Import human edits of definition columns")
    p = add("start-run", cmd_start_run, "Open a new run")
    p.add_argument("--env-url", required=True)
    p.add_argument("--build")
    p.add_argument("--modules")
    p.add_argument("--ids")
    p.add_argument("--all", action="store_true")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--rerun-failed", action="store_true")
    p.add_argument("--with-regression", action="store_true")
    p.add_argument("--include-cross-module", action="store_true")
    p.add_argument("--entry-confirmed", action="store_true")
    p = add("next", cmd_next, "List remaining scenarios of a run")
    p.add_argument("--run", type=int, required=True)
    p.add_argument("--role")
    p.add_argument("--limit", type=int)
    p.add_argument("--json", action="store_true")
    p = add("record-result", cmd_record_result, "Record one scenario result (JSON file)")
    p.add_argument("--run", type=int, required=True)
    p.add_argument("--file", required=True)
    p = add("confirm-pending", cmd_confirm_pending, "Resolve a pending human confirmation (JSON file)")
    p.add_argument("--file", required=True)
    p = add("close-run", cmd_close_run, "Close a run, build workbook and dashboards")
    p.add_argument("--run", type=int, required=True)
    p = add("build-report", cmd_build_report, "Rebuild dashboards and workbook")
    p.add_argument("--run", type=int)
    add("status", cmd_status, "Project status")
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except UatError as exc:
        print("ERROR: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
