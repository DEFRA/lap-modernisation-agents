"""Excel generation and import. The workbook is a generated view of the JSON state.

Only the scenario definition columns are importable. Results are never imported;
they are recorded through the record-result command so evidence rules apply.
"""
import os
import re
import tempfile
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from uat_core import (OUTCOMES, XM_MODULE, UatError, active_scenarios, effective_results, latest_run_no,
                      module_order, now_iso, pass_rate, requirement_coverage, scenario_accounts, summarise)

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
GENERATED_FILL = PatternFill("solid", fgColor="7F7F7F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
OUTCOME_FILL = {
    "As Expected": PatternFill("solid", fgColor="C6EFCE"),
    "Issue": PatternFill("solid", fgColor="FFC7CE"),
    "Blocked": PatternFill("solid", fgColor="FFEB9C"),
    "Pending human confirmation": PatternFill("solid", fgColor="FFEB9C"),
    "Not Run": PatternFill("solid", fgColor="E7E6E6"),
}

STEP_HEADER = "Structured Steps"


def _yes(value):
    return "Yes" if value else "No"


def _list(value):
    return ", ".join(value) if value else ""


def _escape(text):
    return str(text if text is not None else "").replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _unescape(text):
    return text.replace("\\|", "|").replace("\\\\", "\\").strip()


def steps_to_text(steps):
    lines = []
    for step in steps or []:
        lines.append(" | ".join([str(step.get("n", "")), _escape(step.get("kind")), _escape(step.get("role")),
                                 _escape(step.get("module")), _escape(step.get("action")),
                                 _escape(step.get("target")), _escape(step.get("value")),
                                 _escape(step.get("expected"))]))
    return "\n".join(lines)


def text_to_steps(text):
    steps = []
    for line in str(text or "").splitlines():
        if not line.strip():
            continue
        parts = [_unescape(p) for p in re.split(r"(?<!\\)\|", line)]
        parts += [""] * (8 - len(parts))
        n, kind, role, module, action, target, value, expected = parts[:8]
        step = {"n": int(n) if n.isdigit() else n, "kind": kind, "role": role, "action": action,
                "target": target, "value": value, "expected": expected}
        if module:
            step["module"] = module
        steps.append(step)
    return steps


# (header, getter(scenario, result, plan), width, editable-key or None)
def _columns():
    return [
        ("ID", lambda s, r, p: s["id"], 12, None),
        ("Title", lambda s, r, p: s.get("title"), 38, "title"),
        ("Type", lambda s, r, p: s.get("type"), 12, "type"),
        ("Priority", lambda s, r, p: s.get("priority"), 10, "priority"),
        ("Severity", lambda s, r, p: s.get("severity"), 10, "severity"),
        ("Smoke", lambda s, r, p: _yes(s.get("smoke")), 8, "smoke"),
        ("Regression", lambda s, r, p: _yes(s.get("regression")), 11, "regression"),
        ("Roles Required", lambda s, r, p: _list(s.get("roles")), 18, "roles"),
        ("Accounts Needed", lambda s, r, p: "\n".join("%s: %s" % kv for kv in scenario_accounts(p, s).items()), 28, None),
        ("Modules Involved", lambda s, r, p: _list(s.get("modulesInvolved")), 20, "modulesInvolved"),
        ("Depends On", lambda s, r, p: _list(s.get("dependsOn")), 14, "dependsOn"),
        ("Source Reference", lambda s, r, p: s.get("sourceRef"), 30, "sourceRef"),
        ("Covers", lambda s, r, p: _list(s.get("covers")), 16, "covers"),
        ("Preconditions", lambda s, r, p: s.get("preconditions"), 34, "preconditions"),
        ("Data Strategy", lambda s, r, p: s.get("dataStrategy"), 34, "dataStrategy"),
        ("Test Data", lambda s, r, p: s.get("testData"), 34, "testData"),
        ("Gherkin", lambda s, r, p: s.get("gherkin"), 60, "gherkin"),
        (STEP_HEADER, lambda s, r, p: steps_to_text(s.get("steps")), 60, "steps"),
        ("Expected Result", lambda s, r, p: s.get("expected"), 40, "expected"),
        ("Actual Result", lambda s, r, p: (r or {}).get("actual", ""), 40, None),
        ("Evidence Excerpt", lambda s, r, p: (r or {}).get("evidenceExcerpt", ""), 40, None),
        ("Outcome", lambda s, r, p: (r or {}).get("outcome", "Not Run"), 20, None),
        ("Repro Steps", lambda s, r, p: "\n".join("%d. %s" % (i, t) for i, t in enumerate((r or {}).get("reproSteps") or [], 1)), 50, None),
        ("Evidence", lambda s, r, p: "\n".join((r or {}).get("evidence") or []), 30, None),
        ("Last Run", lambda s, r, p: (r or {}).get("runNo", ""), 9, None),
        ("Run Date", lambda s, r, p: (r or {}).get("completedAt", ""), 20, None),
        ("Executed By", lambda s, r, p: (r or {}).get("executedBy", ""), 16, None),
        ("Environment", lambda s, r, p: (r or {}).get("environmentUrl", ""), 28, None),
        ("Defect Ref", lambda s, r, p: (r or {}).get("defectRef", ""), 12, None),
        ("Review", lambda s, r, p: (s.get("review") or {}).get("status", "Pending"), 12, None),
        ("Human Approval", lambda s, r, p: (s.get("approval") or {}).get("by", "Pending"), 14, None),
        ("Result Stale", lambda s, r, p: "Yes" if r and r.get("scenarioRevision") != s.get("revision", 1) else "", 11, None),
        ("Status", lambda s, r, p: s.get("status", "Active") + (": " + s["retiredReason"] if s.get("retiredReason") else ""), 18, None),
    ]


def _write_header(ws, headers, generated=None):
    generated = generated or set()
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = GENERATED_FILL if header in generated else HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = BORDER
    ws.freeze_panes = "C2"


def _style_row(ws, row, ncols):
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.alignment = WRAP
        cell.border = BORDER


def _sheet_name(name, used):
    base = re.sub(r"[\\/*?:\[\]]", "-", name)[:31] or "Sheet"
    candidate, counter = base, 2
    while candidate.lower() in used:
        suffix = " (%d)" % counter
        candidate = base[:31 - len(suffix)] + suffix
        counter += 1
    used.add(candidate.lower())
    return candidate


def _kv_sheet(ws, rows, widths=(34, 70)):
    for r, (key, value) in enumerate(rows, start=1):
        ws.cell(row=r, column=1, value=key).font = Font(bold=True)
        ws.cell(row=r, column=2, value=value).alignment = WRAP
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _table(ws, start_row, headers, rows, widths=None):
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(row=start_row, column=col, value=header)
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for offset, row in enumerate(rows, start=1):
        for col, value in enumerate(row, start=1):
            cell = ws.cell(row=start_row + offset, column=col, value=value)
            cell.alignment, cell.border = WRAP, BORDER
            if value in OUTCOME_FILL:
                cell.fill = OUTCOME_FILL[value]
    if widths:
        for i, w in enumerate(widths, start=1):
            letter = get_column_letter(i)
            ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, w)
    return start_row + len(rows) + 2


def _summary_sheet(wb, project, plan, scenarios, runs, effective, summary, exit_lines):
    ws = wb.active
    ws.title = "Summary"
    latest = max(runs, key=lambda r: r["runNo"]) if runs else None
    overall = summary["overall"]
    rows = [
        ("Project", project.name),
        ("Generated", now_iso()),
        ("Latest run", ("Run %d (%s)" % (latest["runNo"], latest.get("status")) if latest else "No runs yet")),
        ("Environment", latest.get("environmentUrl") if latest else ""),
        ("Build / version", latest.get("buildVersion") if latest else ""),
        ("Plan approved by", (plan.get("approval") or {}).get("by", "Not approved")),
        ("Active scenarios", overall["total"]),
        ("Pass rate (As Expected / all active)", "%s%%" % pass_rate(overall)),
    ]
    _kv_sheet(ws, rows)
    r = len(rows) + 2
    r = _table(ws, r, ["Module"] + OUTCOMES + ["Total", "Pass %"],
               [[m] + [c[o] for o in OUTCOMES] + [c["total"], pass_rate(c)] for m, c in sorted(summary["byModule"].items())],
               [24, 12, 10, 10, 10, 18, 8, 8])
    if exit_lines:
        _table(ws, r, ["Exit criterion", "Result", "Detail"], exit_lines, [30, 12, 60])


def _plan_sheet(wb, plan, scenarios):
    ws = wb.create_sheet("Plan")
    active = active_scenarios(scenarios)
    rows = []
    for module in plan.get("modules", []):
        mine = [s for s in active if s["module"] == module["name"]]
        targets = module.get("targets", {})
        counts = {}
        for s in mine:
            counts[s["type"]] = counts.get(s["type"], 0) + 1
        coverage = "; ".join("%s %d/%s" % (t, counts.get(t, 0), n) for t, n in targets.items()) or "-"
        rows.append([module["code"], module["name"], _list(module.get("roles")), _list(module.get("integrations")),
                     coverage, len(mine), module.get("notes", "")])
    r = _table(ws, 1, ["Code", "Module", "Roles", "Integrations", "Authored / Target by type", "Authored total", "Notes"],
               rows, [8, 24, 30, 24, 50, 12, 40])
    accounts = [[a.get("alias"), a.get("role"), _list(a.get("modules")), a.get("notes", "")] for a in plan.get("accounts", [])]
    ws.cell(row=r, column=1, value="Account matrix (aliases and roles only - never credentials)").font = Font(bold=True)
    r = _table(ws, r + 1, ["Account alias", "Role", "Modules", "Notes"], accounts)
    ws.cell(row=r, column=1, value="Execution flow").font = Font(bold=True)
    r = _table(ws, r + 1, ["Order", "Module / step"], [[i, f] for i, f in enumerate(plan.get("flow", []), 1)])
    ws.cell(row=r, column=1, value="Entry criteria").font = Font(bold=True)
    r = _table(ws, r + 1, ["Criterion"], [[c] for c in plan.get("entryCriteria", [])])
    exit_c = plan.get("exitCriteria", {})
    ws.cell(row=r, column=1, value="Exit criteria").font = Font(bold=True)
    r = _table(ws, r + 1, ["Criterion", "Value"], [[k, str(v)] for k, v in exit_c.items()])
    ws.cell(row=r, column=1, value="Open questions").font = Font(bold=True)
    _table(ws, r + 1, ["ID", "Question", "Status", "Answer"],
           [[q.get("id"), q.get("question"), q.get("status", "Open"), q.get("answer", "")] for q in plan.get("openQuestions", [])])


def _traceability_sheet(wb, plan, scenarios):
    ws = wb.create_sheet("Traceability")
    coverage = requirement_coverage(plan, scenarios)
    rows = []
    for req in plan.get("requirements", []):
        ids = coverage.get(req["id"], [])
        status = "Waived" if req.get("waived") else ("Covered" if ids else "GAP")
        rows.append([req["id"], req.get("category"), req.get("module"), req.get("text"), req.get("sourceRef"),
                     _list(ids), status, req.get("waiverReason", "")])
    _table(ws, 1, ["Requirement / rule", "Category", "Module", "Text", "Source", "Scenarios", "Status", "Waiver reason"],
           rows, [14, 16, 20, 60, 30, 30, 10, 30])
    ws.freeze_panes = "A2"


def _scenario_sheet(wb, name, scenarios, effective, plan, used):
    ws = wb.create_sheet(_sheet_name(name, used))
    columns = _columns()
    headers = [c[0] for c in columns]
    generated = {c[0] for c in columns if c[3] is None}
    _write_header(ws, headers, generated)
    outcome_col = headers.index("Outcome") + 1
    for row, scenario in enumerate(scenarios, start=2):
        result = effective.get(scenario["id"])
        for col, (_, getter, _, _) in enumerate(columns, start=1):
            ws.cell(row=row, column=col, value=getter(scenario, result, plan))
        _style_row(ws, row, len(columns))
        fill = OUTCOME_FILL.get(ws.cell(row=row, column=outcome_col).value)
        if fill:
            ws.cell(row=row, column=outcome_col).fill = fill
    for col, (_, _, width, _) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(columns)), max(2, len(scenarios) + 1))


def _run_history_sheet(wb, runs, scenarios):
    ws = wb.create_sheet("Run History")
    modules = {s["id"]: s["module"] for s in scenarios}
    rows = []
    for run in sorted(runs, key=lambda r: r["runNo"]):
        for res in run.get("results", []):
            rows.append([run["runNo"], res.get("completedAt"), run.get("environmentUrl"), run.get("buildVersion"),
                         run.get("executedBy"), res["scenarioId"], modules.get(res["scenarioId"], ""), res["outcome"],
                         res.get("actual", ""), res.get("evidenceExcerpt", ""), res.get("defectRef", ""),
                         "\n".join(res.get("evidence") or [])])
    _table(ws, 1, ["Run", "Date", "Environment", "Build", "Executed by", "Scenario", "Module", "Outcome", "Actual",
                   "Evidence excerpt", "Defect", "Evidence"], rows, [6, 20, 28, 14, 16, 12, 20, 20, 40, 40, 12, 30])
    ws.freeze_panes = "A2"


def _defects_sheet(wb, defects):
    ws = wb.create_sheet("Defects")
    rows = [[d["id"], d["scenarioId"], d.get("module"), d.get("severity"), d.get("status"), d.get("openedRun"),
             d.get("closedRun", ""), d.get("summary", ""), len(d.get("occurrences", []))] for d in defects]
    _table(ws, 1, ["Defect", "Scenario", "Module", "Severity", "Status", "Opened (run)", "Verified fixed (run)",
                   "Summary", "Occurrences"], rows, [12, 12, 20, 10, 16, 10, 12, 60, 11])
    ws.freeze_panes = "A2"


def _changelog_sheet(wb, entries):
    ws = wb.create_sheet("Change Log")
    _table(ws, 1, ["When", "By", "Action", "Target", "Detail"],
           [[e["at"], e["by"], e["action"], e["target"], e.get("detail", "")] for e in entries], [22, 16, 20, 20, 80])
    ws.freeze_panes = "A2"


def assert_writable(path):
    path = Path(path)
    if path.exists():
        try:
            with open(path, "ab"):
                pass
        except PermissionError:
            raise UatError("Workbook %s is open in Excel. Close it and retry." % path)


def build_workbook(project, exit_lines=None):
    assert_writable(project.workbook_path)
    plan, scenarios, runs = project.plan(), project.scenarios(), project.runs()
    effective = effective_results(runs)
    summary = summarise(scenarios, effective)
    wb = Workbook()
    _summary_sheet(wb, project, plan, scenarios, runs, effective, summary, exit_lines)
    _plan_sheet(wb, plan, scenarios)
    _traceability_sheet(wb, plan, scenarios)
    used = {"summary", "plan", "traceability", "run history", "defects", "change log", "cross-module"}
    for module_name in module_order(plan):
        mine = [s for s in scenarios if s["module"] == module_name]
        if mine:
            _scenario_sheet(wb, module_name, mine, effective, plan, used)
    known = {m["name"] for m in plan.get("modules", [])}
    for orphan in sorted({s["module"] for s in scenarios} - known - {XM_MODULE}):
        _scenario_sheet(wb, orphan, [s for s in scenarios if s["module"] == orphan], effective, plan, used)
    xm = [s for s in scenarios if s["module"] == XM_MODULE]
    _scenario_sheet(wb, XM_MODULE, xm, effective, plan, set())
    _run_history_sheet(wb, runs, scenarios)
    _defects_sheet(wb, project.defects())
    _changelog_sheet(wb, project.changelog())

    handle, tmp = tempfile.mkstemp(dir=str(project.dir), suffix=".xlsx")
    os.close(handle)
    try:
        wb.save(tmp)
        os.replace(tmp, project.workbook_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return project.workbook_path


def import_workbook(project, by):
    """Import human edits of definition columns. Returns list of changed (id, [fields])."""
    if not project.workbook_path.exists():
        raise UatError("Workbook not found: %s" % project.workbook_path)
    wb = load_workbook(project.workbook_path, data_only=True)
    columns = _columns()
    editable = {c[0]: c[3] for c in columns if c[3]}
    scenarios = project.scenarios()
    by_id = {s["id"]: s for s in scenarios}
    changes = []
    skip = {"Summary", "Plan", "Traceability", "Run History", "Defects", "Change Log"}
    for ws in wb.worksheets:
        if ws.title in skip:
            continue
        headers = [c.value for c in ws[1]]
        if "ID" not in headers:
            continue
        index = {h: i for i, h in enumerate(headers)}
        for row in ws.iter_rows(min_row=2, values_only=True):
            sid = row[index["ID"]]
            if not sid:
                continue
            if sid not in by_id:
                raise UatError("Row '%s' on sheet '%s' is not a known scenario. New scenarios must be added with "
                               "add-scenarios so they pass validation." % (sid, ws.title))
            scenario, changed = by_id[sid], []
            for header, key in editable.items():
                if header not in index:
                    continue
                raw = row[index[header]]
                text = "" if raw is None else str(raw).strip()
                if key in ("smoke", "regression"):
                    new = text.lower() in ("yes", "true", "y")
                elif key in ("roles", "covers", "modulesInvolved", "dependsOn"):
                    new = [p.strip() for p in text.split(",") if p.strip()]
                elif key == "steps":
                    new = text_to_steps(text)
                else:
                    new = text
                old = scenario.get(key, [] if key in ("roles", "covers", "modulesInvolved", "dependsOn", "steps") else
                                   (False if key in ("smoke", "regression") else ""))
                if key == "steps":
                    old = text_to_steps(steps_to_text(old))
                if new != old and not (new in ("", [], False) and old in ("", [], False, None)):
                    scenario[key] = new
                    changed.append(key)
            if changed:
                scenario["revision"] = scenario.get("revision", 1) + 1
                scenario["review"] = {"status": "Pending"}
                scenario["approval"] = None
                changes.append((sid, changed))
    if changes:
        project.save_scenarios(scenarios)
        for sid, fields in changes:
            project.log_change(by, "excel-import", sid, "Fields changed: %s. Review and approval reset." % ", ".join(fields))
    return changes
