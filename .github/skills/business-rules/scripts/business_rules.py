#!/usr/bin/env python
"""Business Rules toolkit command line. Canonical state is JSON per project; HTML, Excel and Markdown are generated.

Usage: python business_rules.py <command> --project <name> [options]
Run with -h for the command list. Environment variable ANALYSIS_PROJECTS_ROOT overrides the default
<repo>/analysis-projects location. Exit code 2 means a rule or validation failed.
"""
import argparse
import copy
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from br_core import (LEDGER_KINDS, LEDGER_STATUSES, PHASES, BrError,  # noqa: E402
                     Project, active_journeys, active_rules, compute_stats, confirmation_status, ensure_module,
                     next_rule_id, norm_lines, norm_path, now_iso, read_json_file, ref_text, review_status,
                     select_rules, split_csv, step_gaps, write_json_file)
from br_validate import (format_issues, has_errors, substantive, validate_journey, validate_ledger_entry,  # noqa: E402
                         validate_project, validate_rule)

AGENT_NAMES = ("business-rules-orchestrator", "business-rules-extractor", "business-rules-reviewer")
TRANSIENT_KEYS = {"journeySteps", "ref", "moduleCode"}


def out(text=""):
    print(text)


def load_input(path):
    if not path or not Path(path).is_file():
        raise BrError("Input file not found: %s" % path)
    try:
        return read_json_file(path)
    except json.JSONDecodeError as exc:
        raise BrError("Input file is not valid JSON: %s" % exc)


def open_project(args):
    project = Project(args.project)
    project.require()
    return project


def selection(args):
    return split_csv(getattr(args, "ids", None)), getattr(args, "module", None), getattr(args, "journey", None), getattr(args, "all", False)


# ---------------------------------------------------------------- init / context

def cmd_init(args):
    project = Project(args.project)
    extra = {}
    if args.target_path:
        extra["targetCodebasePaths"] = args.target_path
    if args.legacy_path:
        extra["legacyCodebasePath"] = args.legacy_path
    if args.stack:
        extra["stack"] = split_csv(args.stack)
    if not args.by:
        raise BrError("--by <operator name> is required for init.")
    project.create(args.by, extra)
    out("Created project '%s' at %s" % (project.name, project.dir))


def cmd_set_context(args):
    project = open_project(args)
    context = project.context()
    if args.phase:
        if args.phase not in PHASES:
            raise BrError("Phase must be one of: %s." % ", ".join(PHASES))
        context["phase"] = args.phase
    if args.target_path:
        context["targetCodebasePaths"] = args.target_path
    if args.legacy_path:
        context["legacyCodebasePath"] = args.legacy_path
    if args.stack:
        context["stack"] = split_csv(args.stack)
    if args.journeys_of_interest:
        context["journeysOfInterest"] = args.journeys_of_interest
    for doc in args.add_document or []:
        context.setdefault("documents", []).append(doc)
    for item in args.add_module or []:
        name, _, code = item.partition("=")
        ensure_module(context, name.strip(), code.strip() or None)
    if args.note:
        context.setdefault("notes", []).append({"at": now_iso(), "note": args.note})
    project.save_context(context)
    out("Context updated. Phase: %s. Modules: %s" % (context.get("phase"), ", ".join("%s=%s" % kv for kv in context["modules"].items()) or "-"))


# ---------------------------------------------------------------- journeys

def cmd_save_journeys(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    batch = load_input(args.file)
    incoming = batch.get("journeys") if isinstance(batch, dict) else batch
    if not isinstance(incoming, list) or not incoming:
        raise BrError("Input must be a non-empty list of journeys (or {\"journeys\": [...]}).")
    context, rules = project.context(), project.rules()
    journeys = copy.deepcopy(project.journeys())
    rule_ids = {r["id"] for r in rules}
    by_id = {j["id"]: j for j in journeys}
    by_name = {j["name"].strip().lower(): j for j in journeys}
    numbers = [int(m.group(1)) for j in journeys for m in [re.match(r"^J-(\d+)$", j["id"])] if m] or [0]
    issues, saved = [], []
    for raw in incoming:
        journey = copy.deepcopy(raw)
        existing = by_id.get(journey.get("id")) or (by_name.get(str(journey.get("name", "")).strip().lower()) if not journey.get("id") else None)
        if not journey.get("id"):
            if existing:
                journey["id"] = existing["id"]
            else:
                numbers.append(max(numbers) + 1)
                journey["id"] = "J-%02d" % numbers[-1]
        old_steps = {s["id"]: s for s in (existing or {}).get("steps", [])}
        for index, step in enumerate(journey.get("steps") or [], start=1):
            step.setdefault("id", "S%d" % index)
            if "ruleIds" not in step:
                step["ruleIds"] = list(old_steps.get(step["id"], {}).get("ruleIds", []))
            if step.get("module"):
                ensure_module(context, step["module"])
        journey.setdefault("status", "Active")
        journey.setdefault("description", "")
        if existing:
            dropped = [rid for sid, s in old_steps.items() if sid not in {x.get("id") for x in journey.get("steps", [])} for rid in s.get("ruleIds", [])]
            if dropped:
                issues.append({"level": "warning", "id": journey["id"], "message": "Dropped step(s) had rules (%s); they are now not tied to a step." % ", ".join(dropped), "code": "STEP_DROPPED"})
        issues.extend(validate_journey(journey, rule_ids))
        saved.append(journey)
    out(format_issues(issues))
    if has_errors(issues):
        raise BrError("Journeys not saved: fix the errors above.")
    if args.replace:
        keep_ids = {j["id"] for j in saved}
        lost = [r["id"] for r in active_rules(rules) if set(r.get("journeyIds") or []) and not (set(r["journeyIds"]) & keep_ids)]
        if lost:
            raise BrError("--replace would orphan rules (%s). Retire or move them first." % ", ".join(lost[:10]))
        journeys = saved
    else:
        for journey in saved:
            if journey["id"] in by_id:
                journeys[journeys.index(by_id[journey["id"]])] = journey
            else:
                journeys.append(journey)
    project.save_journeys(journeys)
    project.save_context(context)
    project.log_change(by, "journeys-saved", ",".join(j["id"] for j in saved), "%d journey(s)" % len(saved))
    out("Saved %d journey(s): %s" % (len(saved), ", ".join("%s %s" % (j["id"], j["name"]) for j in saved)))


# ---------------------------------------------------------------- rules

def normalise_incoming(raw):
    rule = copy.deepcopy(raw)
    for key in ("title", "statement", "plainSummary", "module", "formula"):
        if isinstance(rule.get(key), str):
            rule[key] = rule[key].strip()
    for entry in rule.get("enforcement") or []:
        if not isinstance(entry, dict):
            continue
        ref = entry.get("sourceRef")
        if isinstance(ref, dict):
            normalised = norm_lines(ref.get("lines"))
            if normalised:
                ref["lines"] = normalised
        if isinstance(entry.get("excerpt"), str):
            entry["excerpt"] = entry["excerpt"].strip("\r\n")
    legacy = rule.get("legacy")
    if isinstance(legacy, dict) and isinstance(legacy.get("sourceRef"), dict):
        normalised = norm_lines(legacy["sourceRef"].get("lines"))
        if normalised:
            legacy["sourceRef"]["lines"] = normalised
    return rule


def parse_step_links(rule):
    links = []
    for item in rule.get("journeySteps") or []:
        if isinstance(item, str) and ":" in item:
            journey_id, _, step_id = item.partition(":")
            links.append((journey_id.strip(), step_id.strip()))
        elif isinstance(item, dict):
            links.append((str(item.get("journeyId", "")), str(item.get("stepId", ""))))
        else:
            links.append((str(item), ""))
    return links


def cmd_add_rules(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    batch = load_input(args.file)
    incoming = batch.get("rules") if isinstance(batch, dict) else batch
    if not isinstance(incoming, list) or not incoming:
        raise BrError("Input must be a non-empty list of rules (or {\"rules\": [...]}).")
    context = project.context()
    existing_rules = copy.deepcopy(project.rules())
    journeys = copy.deepcopy(project.journeys())
    by_id = {r["id"]: r for r in existing_rules}
    journeys_by_id = {j["id"]: j for j in journeys}
    has_legacy = bool(context.get("legacyCodebasePath"))
    issues, plan, assigned, refs = [], [], [], {}

    for index, raw in enumerate(incoming, start=1):
        if not isinstance(raw, dict):
            issues.append({"level": "error", "id": "item %d" % index, "message": "Rule must be an object.", "code": "BAD_ITEM"})
            continue
        incoming_rule = normalise_incoming(raw)
        rid = incoming_rule.get("id")
        is_update = bool(rid and rid in by_id)
        if is_update and not args.update:
            issues.append({"level": "error", "id": rid, "message": "Rule exists. Use --update to change it.", "code": "EXISTS"})
            continue
        if not rid:
            module = incoming_rule.get("module")
            if not module:
                issues.append({"level": "error", "id": "item %d" % index, "message": "Missing required field 'module'.", "code": "MISSING_FIELD"})
                continue
            code = ensure_module(context, module, incoming_rule.get("moduleCode"))
            rid = next_rule_id(existing_rules, code, assigned)
            incoming_rule["id"] = rid
        elif not is_update and incoming_rule.get("module"):
            ensure_module(context, incoming_rule["module"], incoming_rule.get("moduleCode"))
        if rid in assigned:
            issues.append({"level": "error", "id": rid, "message": "Duplicate id in batch.", "code": "DUP_ID"})
            continue
        assigned.append(rid)
        if incoming_rule.get("ref"):
            refs[str(incoming_rule["ref"])] = rid
        plan.append((rid, incoming_rule, is_update))

    all_ids = set(by_id) | set(assigned)
    journey_ids = set(journeys_by_id)
    results, changed_rules = [], []
    for rid, incoming_rule, is_update in plan:
        links = parse_step_links(incoming_rule)
        related = [refs.get(str(r)[4:], r) if str(r).startswith("ref:") else r for r in incoming_rule.get("relatedRuleIds") or []]
        if "relatedRuleIds" in incoming_rule:
            incoming_rule["relatedRuleIds"] = related
        stamp = now_iso()
        if is_update:
            old = by_id[rid]
            merged = {**old, **{k: v for k, v in incoming_rule.items() if k not in TRANSIENT_KEYS}}
        else:
            merged = {k: v for k, v in incoming_rule.items() if k not in TRANSIENT_KEYS}
            merged.setdefault("status", "Active")
            merged.setdefault("legacy", {"status": "NotApplicable"})
            merged.setdefault("relatedRuleIds", [])
            merged.setdefault("review", {"status": "Unreviewed", "by": None, "at": None, "notes": None})
            merged.setdefault("humanConfirmation", None)
            merged["revision"] = 1
            merged["createdAt"], merged["createdBy"] = stamp, by
        merged["journeyIds"] = list(dict.fromkeys(list(merged.get("journeyIds") or []) + [j for j, _ in links if j]))
        for journey_id, step_id in links:
            journey = journeys_by_id.get(journey_id)
            if not journey:
                issues.append({"level": "error", "id": rid, "message": "journeySteps: unknown journey '%s'." % journey_id, "code": "UNKNOWN_JOURNEY"})
            elif step_id and step_id not in [s["id"] for s in journey.get("steps", [])]:
                issues.append({"level": "error", "id": rid, "message": "journeySteps: journey %s has no step '%s'." % (journey_id, step_id), "code": "UNKNOWN_STEP"})
        rule_issues = validate_rule(merged, journey_ids, all_ids, has_legacy)
        issues.extend(rule_issues)
        results.append((rid, merged, is_update, links, rule_issues))

    errors = [i for i in issues if i["level"] == "error"]
    shown = [i for i in issues if i["level"] != "info"]
    out(format_issues(shown))
    if errors:
        raise BrError("Batch rejected (all-or-nothing): nothing was saved. Fix the errors above and resubmit.")

    created = updated = unchanged = 0
    for rid, merged, is_update, links, _ in results:
        if is_update:
            old = by_id[rid]
            changed = [k for k in set(substantive(merged)) | set(substantive(old)) if merged.get(k) != old.get(k)]
            if not changed:
                unchanged += 1
                link_steps(journeys_by_id, rid, links)
                continue
            history = list(old.get("revisionHistory") or [])
            history.append({"revision": old.get("revision", 1), "at": stamp_now(), "by": by, "changedFields": sorted(changed),
                            "previousStatement": old.get("statement")})
            merged["revisionHistory"] = history
            merged["revision"] = old.get("revision", 1) + 1
            merged["updatedAt"], merged["updatedBy"] = stamp_now(), by
            merged["review"] = {"status": "Unreviewed", "by": None, "at": None, "notes": "Reset: rule changed in revision %d." % merged["revision"]}
            merged["humanConfirmation"] = None
            existing_rules[existing_rules.index(old)] = merged
            updated += 1
            project_log = ("rule-updated", rid, "Revision %d; changed: %s" % (merged["revision"], ", ".join(sorted(changed))))
        else:
            existing_rules.append(merged)
            created += 1
            project_log = ("rule-added", rid, "%s / %s" % (merged["module"], merged["category"]))
        changed_rules.append(project_log)
        link_steps(journeys_by_id, rid, links)
    project.save_rules(existing_rules)
    project.save_journeys(journeys)
    project.save_context(context)
    for action, target, detail in changed_rules:
        project.log_change(by, action, target, detail)
    out("Saved: %d created, %d updated, %d unchanged. IDs: %s" % (created, updated, unchanged, ", ".join(r[0] for r in results)))


def stamp_now():
    return now_iso()


def link_steps(journeys_by_id, rule_id, links):
    for journey_id, step_id in links:
        for step in journeys_by_id[journey_id].get("steps", []):
            if step["id"] == step_id and rule_id not in step.setdefault("ruleIds", []):
                step["ruleIds"].append(rule_id)


# ---------------------------------------------------------------- ledger / questions

def cmd_record_ledger(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    entries = []
    if args.file:
        batch = load_input(args.file)
        entries = batch.get("entries") if isinstance(batch, dict) else batch
        if not isinstance(entries, list):
            raise BrError("Ledger input must be a list or {\"entries\": [...]}.")
    elif args.path:
        entries = [{"area": args.area, "kind": args.kind, "path": args.path, "status": args.status, "reason": args.reason}]
    else:
        raise BrError("Provide --file or --area/--kind/--path/--status.")
    ledger = project.ledger()
    issues = []
    clean = []
    for entry in entries:
        entry = {k: (v.strip() if isinstance(v, str) else v) for k, v in dict(entry).items()}
        issues.extend(validate_ledger_entry(entry))
        clean.append(entry)
    if has_errors(issues):
        out(format_issues(issues))
        raise BrError("Ledger not saved: fix the errors above.")
    stamp = now_iso()
    for entry in clean:
        entry.update({"by": by, "at": stamp})
        key = (entry["area"].lower(), entry["kind"], norm_path(entry["path"]))
        for index, current in enumerate(ledger):
            if (current["area"].lower(), current["kind"], norm_path(current["path"])) == key:
                ledger[index] = entry
                break
        else:
            ledger.append(entry)
    project.save_ledger(ledger)
    project.log_change(by, "ledger-recorded", "ledger", "%d entr%s" % (len(clean), "y" if len(clean) == 1 else "ies"))
    out("Recorded %d ledger entr%s (ledger now %d)." % (len(clean), "y" if len(clean) == 1 else "ies", len(ledger)))


def cmd_add_question(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    questions = project.questions()
    qid = "Q-%03d" % (max([int(q["id"][2:]) for q in questions] or [0]) + 1)
    questions.append({"id": qid, "text": args.text, "module": args.module, "ruleId": args.rule, "status": "Open", "askedBy": by, "at": now_iso()})
    project.save_questions(questions)
    out("Added %s." % qid)


def cmd_resolve_question(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    questions = project.questions()
    for question in questions:
        if question["id"] == args.id:
            question.update({"status": "Answered", "answer": args.answer, "answeredBy": by, "answeredAt": now_iso()})
            project.save_questions(questions)
            project.log_change(by, "question-answered", args.id, args.answer)
            out("Resolved %s." % args.id)
            return
    raise BrError("Question %s not found." % args.id)


# ---------------------------------------------------------------- review / confirm / retire

def _chosen(project, args):
    ids, module, journey, select_all = selection(args)
    chosen = select_rules(project.rules(), ids, module, journey, select_all)
    if not chosen:
        raise BrError("No active rules matched. Use --ids, --module, --journey or --all.")
    unknown = [i for i in ids if i not in {r["id"] for r in project.rules()}]
    if unknown:
        raise BrError("Unknown rule id(s): %s." % ", ".join(unknown))
    return chosen


def cmd_review(args):
    project = open_project(args)
    by = args.by or "business-rules-reviewer"
    chosen = _chosen(project, args)
    if args.status == "ChangesRequested" and not args.notes:
        raise BrError("ChangesRequested needs --notes saying what must change.")
    data = project.load_all()
    if args.status == "Approved":
        if not args.source_verified:
            raise BrError("Approved needs --source-verified: confirm you re-opened the cited source for every selected rule.")
        problems = validate_project(data, {r["id"] for r in chosen})
        if has_errors(problems):
            out(format_issues([p for p in problems if p["level"] == "error"]))
            raise BrError("Approval refused: mechanical errors remain.")
    rules = project.rules()
    wanted = {r["id"] for r in chosen}
    stamp = now_iso()
    for rule in rules:
        if rule["id"] in wanted:
            rule["review"] = {"status": args.status, "by": by, "at": stamp, "notes": args.notes, "reviewedRevision": rule.get("revision", 1),
                              "sourceVerified": bool(args.source_verified and args.status == "Approved")}
    project.save_rules(rules)
    project.log_change(by, "review-" + args.status, ",".join(sorted(wanted))[:300], args.notes or "")
    out("%s: %d rule(s) marked %s." % (by, len(wanted), args.status))


def cmd_review_coverage(args):
    project = open_project(args)
    by = args.by or "business-rules-reviewer"
    if args.status == "ChangesRequested" and not args.notes:
        raise BrError("ChangesRequested needs --notes.")
    data = project.load_all()
    if args.status == "Approved":
        problems = []
        scope = args.scope
        pending = [e for e in data["ledger"] if e.get("status") == "Pending" and (scope.upper() == "ALL" or e.get("area") == scope)]
        if pending:
            problems.append("%d ledger item(s) still Pending." % len(pending))
        rules_by_id = {r["id"]: r for r in data["rules"]}
        for journey in active_journeys(data["journeys"]):
            for step in step_gaps(journey, rules_by_id):
                if scope.upper() == "ALL" or step.get("module") == scope:
                    problems.append("Journey %s step %s has no rules and no noRulesNote." % (journey["id"], step["id"]))
        if not data["ledger"]:
            problems.append("The coverage ledger is empty.")
        if problems:
            raise BrError("Coverage approval refused:\n  - " + "\n  - ".join(problems))
    context = data["context"]
    context.setdefault("coverageReviews", []).append({"scope": args.scope, "status": args.status, "by": by, "at": now_iso(),
                                                      "sample": args.sample, "notes": args.notes})
    project.save_context(context)
    project.log_change(by, "coverage-review-" + args.status, args.scope, args.notes or args.sample or "")
    out("Coverage review recorded for %s: %s." % (args.scope, args.status))


def cmd_confirm(args):
    project = open_project(args)
    if not args.by:
        raise BrError("--by <the human SME's name> is required.")
    if args.by in AGENT_NAMES or args.by.startswith("business-rules-"):
        raise BrError("Confirmation must come from a human; agents cannot confirm rules.")
    if not (args.note or "").strip():
        raise BrError("--note is required (what was confirmed, or why it is disputed).")
    chosen = _chosen(project, args)
    blocked = [r["id"] for r in chosen if review_status(r) == "ChangesRequested"]
    if blocked:
        raise BrError("Cannot confirm rules with reviewer ChangesRequested: %s." % ", ".join(blocked))
    rules = project.rules()
    wanted = {r["id"] for r in chosen}
    stamp = now_iso()
    for rule in rules:
        if rule["id"] in wanted:
            rule["humanConfirmation"] = {"status": args.status, "by": args.by, "at": stamp, "note": args.note.strip(),
                                         "confirmedRevision": rule.get("revision", 1)}
    project.save_rules(rules)
    project.log_change(args.by, "sme-" + args.status.lower(), ",".join(sorted(wanted))[:300], args.note.strip())
    out("%d rule(s) marked %s by %s." % (len(wanted), args.status, args.by))


def cmd_retire(args):
    project = open_project(args)
    by = project.resolve_operator(args.by)
    ids = split_csv(args.ids)
    if not ids or not (args.reason or "").strip():
        raise BrError("--ids and --reason are required.")
    rules = project.rules()
    known = {r["id"] for r in rules}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise BrError("Unknown rule id(s): %s." % ", ".join(unknown))
    for rule in rules:
        if rule["id"] in ids:
            rule.update({"status": "Retired", "retiredReason": args.reason.strip(), "retiredBy": by, "retiredAt": now_iso()})
    project.save_rules(rules)
    project.log_change(by, "rules-retired", ",".join(ids), args.reason.strip())
    out("Retired %d rule(s). They are kept in the JSON and change log." % len(ids))


# ---------------------------------------------------------------- validate / report / export

def cmd_validate(args):
    project = open_project(args)
    data = project.load_all()
    ids, module, journey, _ = selection(args)
    rule_filter = None
    if ids or module or journey:
        unknown = [i for i in ids if i not in {r["id"] for r in data["rules"]}]
        if unknown:
            raise BrError("Unknown rule id(s): %s." % ", ".join(unknown))
        rule_filter = {r["id"] for r in select_rules(data["rules"], ids, module, journey)}
    issues = validate_project(data, rule_filter)
    if args.json:
        out(json.dumps(issues, indent=2))
    else:
        out(format_issues(issues))
    if has_errors(issues):
        raise BrError("Validation failed.")


def cmd_build_report(args):
    project = open_project(args)
    from br_excel import build_workbook
    from br_report import build_all
    by = project.resolve_operator(args.by)
    data = project.load_all()
    issues = validate_project(data)
    if has_errors(issues):
        out(format_issues([i for i in issues if i["level"] == "error"]))
        raise BrError("Report not built: fix the validation errors above.")
    files, version = build_all(project, data, by)
    project.save_context(data["context"])
    workbook = build_workbook(project, data, by, version)
    project.log_change(by, "report-built", "v%d" % version, "%d rules, %d journeys" % (len(active_rules(data["rules"])), len(active_journeys(data["journeys"]))))
    out("Report v%d built." % version)
    out("  HTML:     %s" % (project.reports_dir / "index.html"))
    out("  Excel:    %s" % workbook)
    out("  Markdown: %s" % (project.reports_dir / [f for f in files if f.endswith(".md")][0]))
    out("  Pages:    %d" % len(files))
    out("Validation: %d warning(s). Unreviewed or unconfirmed rules are marked as such in every output." % sum(1 for i in issues if i["level"] == "warning"))


def cmd_export_uat(args):
    project = open_project(args)
    rules = [r for r in active_rules(project.rules()) if review_status(r) == "Approved" and confirmation_status(r) != "Disputed"]
    total = len(active_rules(project.rules()))
    if args.module:
        rules = [r for r in rules if r["module"] == args.module]
    if args.journey:
        rules = [r for r in rules if args.journey in (r.get("journeyIds") or [])]
    items = []
    for rule in rules:
        enforcement = sorted(rule["enforcement"], key=lambda e: 0 if e.get("strength") == "Authoritative" else 1)[0]
        items.append({"id": rule["id"], "category": "BusinessRule", "module": rule["module"], "text": rule["statement"],
                      "sourceRef": ref_text(enforcement["sourceRef"]), "ruleCategory": rule["category"], "impact": rule.get("impact")})
    target = Path(args.out) if args.out else project.tmp_dir / "uat-requirements.json"
    write_json_file(target, items)
    out("Exported %d rule(s) of %d active to %s (only reviewer-Approved rules; unreviewed, changes-requested and SME-disputed rules are excluded)." % (len(items), total, target))
    out("Hand this file to uat-analyst to merge into the UAT plan 'requirements'. Map module names to UAT module names.")


# ---------------------------------------------------------------- status / next-unit

def sample_size(rules_in_module):
    count = len(rules_in_module)
    if count <= 20:
        return count, "full review"
    high = [r for r in rules_in_module if r.get("impact") == "High"]
    rest = count - len(high)
    return len(high) + int(math.ceil(0.3 * rest)), "all High impact + at least 30%% of the rest (%d), widen if defects found" % rest


def compute_units(data):
    journeys = active_journeys(data["journeys"])
    rules = active_rules(data["rules"])
    rules_by_id = {r["id"]: r for r in data["rules"]}
    units = []
    if not journeys:
        units.append({"type": "define-journeys", "agent": "business-rules-orchestrator",
                      "detail": "No journeys saved. Discover or ask for journeys, confirm with the human, then save-journeys."})
    for journey in journeys:
        gaps = step_gaps(journey, rules_by_id)
        if gaps:
            units.append({"type": "extract", "agent": "business-rules-extractor", "journey": journey["id"], "journeyName": journey["name"],
                          "steps": [{"id": s["id"], "name": s.get("name"), "actor": s.get("actor"), "module": s.get("module"), "page": s.get("page")} for s in gaps],
                          "detail": "%d step(s) have no rules and no noRulesNote." % len(gaps)})
    pending = {}
    for entry in data["ledger"]:
        if entry.get("status") == "Pending":
            pending.setdefault(entry.get("area"), []).append(entry.get("path"))
    for area, paths in pending.items():
        units.append({"type": "ledger-pending", "agent": "business-rules-extractor", "area": area, "items": paths,
                      "detail": "%d discovered item(s) not yet examined." % len(paths)})
    by_module = {}
    for rule in rules:
        by_module.setdefault(rule["module"], []).append(rule)
    for module, module_rules in by_module.items():
        rework = [r["id"] for r in module_rules if review_status(r) == "ChangesRequested"]
        if rework:
            units.append({"type": "rework", "agent": "business-rules-extractor", "module": module, "ruleIds": rework,
                          "detail": "Reviewer requested changes; update with add-rules --update."})
    for module, module_rules in by_module.items():
        todo = [r["id"] for r in module_rules if review_status(r) == "Unreviewed"]
        if todo:
            size, how = sample_size(module_rules)
            units.append({"type": "review", "agent": "business-rules-reviewer", "module": module, "ruleIds": todo,
                          "detail": "%d unreviewed rule(s); minimum to review: %d (%s)." % (len(todo), size, how)})
    reviewed_scopes = {r.get("scope") for r in data["context"].get("coverageReviews", []) if r.get("status") == "Approved"}
    for module in by_module:
        if module not in reviewed_scopes and "ALL" not in {s.upper() for s in reviewed_scopes if s}:
            units.append({"type": "coverage-review", "agent": "business-rules-reviewer", "module": module,
                          "detail": "No approved coverage/journey-completeness review for this module."})
    unconfirmed = [r["id"] for r in rules if review_status(r) == "Approved" and confirmation_status(r) == "None"]
    if unconfirmed:
        units.append({"type": "sme-confirmation", "agent": "human", "ruleIds": unconfirmed,
                      "detail": "%d reviewed rule(s) await SME confirmation (confirm --by <name> --note ...)." % len(unconfirmed)})
    return units


def cmd_next_unit(args):
    project = open_project(args)
    units = compute_units(project.load_all())
    shown = units[:args.limit]
    if args.json:
        out(json.dumps({"remaining": len(units), "units": shown}, indent=2))
        return
    if not units:
        out("Nothing remains: all journeys extracted, reviewed and confirmed.")
        return
    out("%d unit(s) remaining; showing %d." % (len(units), len(shown)))
    for index, unit in enumerate(shown, start=1):
        scope = unit.get("journey") or unit.get("module") or unit.get("area") or ""
        out("%d. [%s] %s %s -> %s" % (index, unit["type"], scope, unit.get("journeyName", ""), unit["agent"]))
        out("   %s" % unit["detail"])
        for step in unit.get("steps", []):
            out("     - %s %s (%s / %s%s)" % (step["id"], step["name"], step["actor"], step["module"], (" / " + step["page"]) if step.get("page") else ""))
        if unit.get("ruleIds"):
            out("     rules: %s" % ", ".join(unit["ruleIds"][:15]) + (" ..." if len(unit["ruleIds"]) > 15 else ""))


def cmd_status(args):
    project = open_project(args)
    data = project.load_all()
    stats = compute_stats(data)
    issues = validate_project(data)
    units = compute_units(data)
    context = data["context"]
    summary = {
        "project": project.name, "phase": context.get("phase"), "operator": context.get("operator"), "folder": str(project.dir),
        "targetCodebasePaths": context.get("targetCodebasePaths"), "legacyCodebasePath": context.get("legacyCodebasePath"),
        "journeys": stats["journeys"], "rules": stats["rules"], "byCategory": stats["byCategory"], "approved": stats["approved"],
        "changesRequested": stats["changesRequested"], "unreviewed": stats["unreviewed"], "confirmed": stats["confirmed"],
        "disputed": stats["disputed"], "hidden": len(stats["hidden"]), "uiOnly": len(stats["uiOnly"]), "conflicts": len(stats["conflicts"]),
        "ledger": stats["ledger"], "openQuestions": len(stats["openQuestions"]),
        "validation": {lvl: sum(1 for i in issues if i["level"] == lvl) for lvl in ("error", "warning", "info")},
        "reportVersion": context.get("reportVersion", 0), "unitsRemaining": len(units),
    }
    if args.json:
        out(json.dumps(summary, indent=2))
        return
    out("Project %s  phase: %s  operator: %s" % (summary["project"], summary["phase"], summary["operator"]))
    out("Folder: %s" % summary["folder"])
    out("Journeys: %d   Active rules: %d   Report version: %s" % (summary["journeys"], summary["rules"], summary["reportVersion"]))
    out("By category: " + ", ".join("%s %d" % (c, n) for c, n in stats["byCategory"].items() if n) if stats["rules"] else "By category: no rules yet")
    out("Review: %d approved, %d changes requested, %d unreviewed (%s%% reviewed)" % (stats["approved"], stats["changesRequested"], stats["unreviewed"], stats["reviewedPct"]))
    out("SME: %d confirmed, %d disputed (%s%% confirmed)" % (stats["confirmed"], stats["disputed"], stats["confirmedPct"]))
    out("Findings: %d hidden (DB only), %d UI-only, %d conflicts" % (summary["hidden"], summary["uiOnly"], summary["conflicts"]))
    out("Ledger: " + ", ".join("%s %d" % (k, v) for k, v in stats["ledger"].items()) + " (total %d)" % stats["ledgerTotal"])
    validation = summary["validation"]
    out("Open questions: %d   Validation: %d error(s), %d warning(s)" % (summary["openQuestions"], validation["error"], validation["warning"]))
    out("Units remaining: %d (run next-unit)" % len(units))


# ---------------------------------------------------------------- parser

def build_parser():
    parser = argparse.ArgumentParser(description="Business Rules toolkit (JSON canonical; HTML/Excel/Markdown generated).")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, handler, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--project", required=True, help="Project name")
        p.add_argument("--by", help="Operator name (defaults to the project operator)")
        p.set_defaults(func=handler)
        return p

    def selectors(p):
        p.add_argument("--ids", help="Comma-separated rule ids")
        p.add_argument("--module", help="Module name")
        p.add_argument("--journey", help="Journey id")
        p.add_argument("--all", action="store_true", help="All active rules")

    p = command("init", cmd_init, "Create the project folder")
    p.add_argument("--target-path", action="append")
    p.add_argument("--legacy-path")
    p.add_argument("--stack", help="Comma-separated detected stack, e.g. csla-dotnet,sql-server-database")

    p = command("set-context", cmd_set_context, "Update intake data")
    p.add_argument("--phase", help=" | ".join(PHASES))
    p.add_argument("--target-path", action="append", help="Replaces the target path list (repeatable)")
    p.add_argument("--legacy-path")
    p.add_argument("--stack")
    p.add_argument("--journeys-of-interest", help="Free text or 'discover'")
    p.add_argument("--add-document", action="append")
    p.add_argument("--add-module", action="append", help="'Name' or 'Name=CODE' (code 1-8 chars A-Z0-9)")
    p.add_argument("--note")

    p = command("save-journeys", cmd_save_journeys, "Validate and save journeys (upsert by id/name)")
    p.add_argument("--file", required=True)
    p.add_argument("--replace", action="store_true", help="Replace the whole journey list")

    p = command("add-rules", cmd_add_rules, "Add or update rules (all-or-nothing validation)")
    p.add_argument("--file", required=True)
    p.add_argument("--update", action="store_true", help="Allow changing existing rule ids (bumps revision, resets review)")

    p = command("record-ledger", cmd_record_ledger, "Record coverage ledger entries")
    p.add_argument("--file")
    p.add_argument("--area")
    p.add_argument("--kind", choices=LEDGER_KINDS)
    p.add_argument("--path")
    p.add_argument("--status", choices=LEDGER_STATUSES)
    p.add_argument("--reason")

    p = command("add-question", cmd_add_question, "Record a project-level open question")
    p.add_argument("--text", required=True)
    p.add_argument("--module")
    p.add_argument("--rule")

    p = command("resolve-question", cmd_resolve_question, "Answer an open question")
    p.add_argument("--id", required=True)
    p.add_argument("--answer", required=True)

    p = command("review", cmd_review, "Reviewer verdict on rules")
    selectors(p)
    p.add_argument("--status", required=True, choices=["Approved", "ChangesRequested"])
    p.add_argument("--notes")
    p.add_argument("--source-verified", action="store_true", help="Reviewer re-opened the cited source (required for Approved)")

    p = command("review-coverage", cmd_review_coverage, "Reviewer verdict on ledger and journey completeness")
    p.add_argument("--scope", required=True, help="Module name or ALL")
    p.add_argument("--status", required=True, choices=["Approved", "ChangesRequested"])
    p.add_argument("--sample", help="What was sampled, e.g. '12 of 40 rules; all High impact'")
    p.add_argument("--notes")

    p = command("confirm", cmd_confirm, "Human (SME) confirmation of rules")
    selectors(p)
    p.add_argument("--status", choices=["Confirmed", "Disputed"], default="Confirmed")
    p.add_argument("--note")

    p = command("retire", cmd_retire, "Retire rules (never deleted)")
    p.add_argument("--ids", required=True)
    p.add_argument("--reason", required=True)

    p = command("validate", cmd_validate, "Deterministic quality gate")
    selectors(p)
    p.add_argument("--json", action="store_true")

    command("build-report", cmd_build_report, "Build HTML, Excel and Markdown")

    p = command("export-uat-requirements", cmd_export_uat, "Export Approved rules as UAT plan requirements")
    p.add_argument("--out")
    p.add_argument("--module")
    p.add_argument("--journey")

    p = command("status", cmd_status, "Project summary")
    p.add_argument("--json", action="store_true")

    p = command("next-unit", cmd_next_unit, "What remains to extract, review or confirm")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except BrError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
