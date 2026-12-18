"""Deterministic quality gate for scenarios and the plan.

This is the mechanical half of the review. The uat-reviewer agent still has to
verify that source references resolve against the real code and documents.
"""
import re

from uat_core import (NEEDS_INPUT, PRIORITIES, SEVERITIES, STEP_KINDS, TYPES, XM_CODE,
                      XM_MODULE, active_scenarios, requirement_coverage)

ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,7}-\d{3,4}$")
ROLE_TAG_RE = re.compile(r"\[([^\[\]]+)\]")
KEYWORD_RE = re.compile(r"^\s*(Given|When|Then|And|But)\b", re.IGNORECASE)

VAGUE_PATTERNS = [
    r"\bworks?\s+(as\s+expected|correctly|properly|fine|well)\b",
    r"\bas\s+expected\b",
    r"\bbehaves?\s+(correctly|properly|as)\b",
    r"\b(displayed|shown|rendered)\s+(correctly|properly)\b",
    r"\bshould\s+work\b",
    r"\bappropriate(ly)?\b",
    r"\bas\s+per\s+(the\s+)?(requirements?|spec(ification)?|design|brd|hld)\b",
    r"\bsuccessfully\s*\.?$",
    r"\betc\.?\b",
    r"\btbd\b",
    r"\bvalid\s+(result|response|output)\b",
]
VAGUE_RE = [re.compile(p, re.IGNORECASE) for p in VAGUE_PATTERNS]

CREDENTIAL_RE = [
    re.compile(r"\b(password|passwd|pwd|passcode|secret|api[ _-]?key|client[ _-]?secret|token)\b\s*[:=]", re.IGNORECASE),
    re.compile(r"\bbearer\s+[A-Za-z0-9._\-]{10,}", re.IGNORECASE),
    re.compile(r"\b(enter|type|input|fill|supply|provide)\w*\b[^.\n]*\bpassword\b", re.IGNORECASE),
    re.compile(r"\blog(s|ged)?\s*in\s+(with|using)\b[^.\n]*\b(username|user name|password|credentials)\b", re.IGNORECASE),
]

TEXT_FIELDS = ["title", "sourceRef", "preconditions", "dataStrategy", "testData", "gherkin", "expected"]
REQUIRED_FIELDS = ["id", "module", "title", "type", "priority", "severity", "roles", "sourceRef",
                   "preconditions", "dataStrategy", "testData", "gherkin", "expected", "steps"]


def _issue(level, scenario_id, message):
    return {"level": level, "id": scenario_id, "message": message}


def _all_text(scenario):
    parts = [str(scenario.get(f, "")) for f in TEXT_FIELDS]
    for step in scenario.get("steps", []) or []:
        parts.extend(str(step.get(k, "")) for k in ("action", "target", "value", "expected"))
    return "\n".join(parts)


def validate_scenario(scenario, plan, known_ids, module_roles):
    sid = scenario.get("id") or "(no id)"
    issues = []

    for field in REQUIRED_FIELDS:
        value = scenario.get(field)
        if value in (None, "", [], {}):
            issues.append(_issue("error", sid, "Missing required field '%s'." % field))
    if issues:
        return issues

    if not ID_RE.match(scenario["id"]):
        issues.append(_issue("error", sid, "Invalid id format (expected e.g. ADM-001)."))
    if scenario["type"] not in TYPES:
        issues.append(_issue("error", sid, "Invalid type '%s'. Allowed: %s." % (scenario["type"], ", ".join(TYPES))))
    if scenario["priority"] not in PRIORITIES:
        issues.append(_issue("error", sid, "Invalid priority '%s'." % scenario["priority"]))
    if scenario["severity"] not in SEVERITIES:
        issues.append(_issue("error", sid, "Invalid severity '%s'." % scenario["severity"]))
    if scenario.get("status") == "Retired" and not scenario.get("retiredReason"):
        issues.append(_issue("error", sid, "Retired scenario needs 'retiredReason'."))

    text = _all_text(scenario)
    for pattern in CREDENTIAL_RE:
        if pattern.search(text):
            issues.append(_issue("error", sid, "Credential-like content or credential entry step detected. "
                                 "Scenarios must never contain credentials; the human logs in."))
            break
    if NEEDS_INPUT in text:
        issues.append(_issue("warning", sid, "Contains [NEEDS INPUT] - must be resolved before execution."))

    expected = scenario["expected"]
    for pattern in VAGUE_RE:
        match = pattern.search(expected)
        if match:
            issues.append(_issue("error", sid, "Expected result is vague ('%s'). State exact text, values, "
                                 "labels or status." % match.group(0)))
            break
    if not re.search(r"[\"'“”‘’].+?[\"'“”‘’]", expected):
        issues.append(_issue("warning", sid, "Expected result has no quoted literal (message, label, value)."))

    roles = scenario["roles"]
    if not isinstance(roles, list) or not all(isinstance(r, str) and r.strip() for r in roles):
        issues.append(_issue("error", sid, "'roles' must be a non-empty list of role names."))
        return issues
    for role in roles:
        if module_roles and role not in module_roles:
            issues.append(_issue("warning", sid, "Role '%s' is not in the plan role list." % role))

    gherkin_lines = [l for l in scenario["gherkin"].splitlines() if KEYWORD_RE.match(l)]
    keywords = {KEYWORD_RE.match(l).group(1).lower() for l in gherkin_lines}
    for needed in ("given", "when", "then"):
        if needed not in keywords:
            issues.append(_issue("error", sid, "Gherkin is missing a '%s' step." % needed.capitalize()))
    tags_used = set()
    for line in gherkin_lines:
        tags = [t for t in ROLE_TAG_RE.findall(line) if not t.upper().startswith("NEEDS INPUT")]
        tags_used.update(tags)
        for tag in tags:
            if tag not in roles:
                issues.append(_issue("error", sid, "Gherkin role tag [%s] is not in 'roles'." % tag))
        if len(roles) > 1 and not tags:
            issues.append(_issue("error", sid, "Multi-role scenario: every Gherkin step needs a [Role] tag "
                                 "(line: '%s')." % line.strip()[:60]))
    for role in roles:
        if len(roles) > 1 and role not in tags_used:
            issues.append(_issue("error", sid, "Role '%s' is listed but never used in Gherkin." % role))

    steps = scenario["steps"]
    if not isinstance(steps, list):
        issues.append(_issue("error", sid, "'steps' must be a list."))
        return issues
    kinds = set()
    for index, step in enumerate(steps, start=1):
        if step.get("n") != index:
            issues.append(_issue("error", sid, "Step numbering must be sequential from 1 (step %d)." % index))
        kind = step.get("kind")
        kinds.add(kind)
        if kind not in STEP_KINDS:
            issues.append(_issue("error", sid, "Step %d has invalid kind '%s'." % (index, kind)))
        if step.get("role") not in roles:
            issues.append(_issue("error", sid, "Step %d role '%s' is not in 'roles'." % (index, step.get("role"))))
        if not str(step.get("action", "")).strip():
            issues.append(_issue("error", sid, "Step %d has no action." % index))
        if kind == "verify":
            step_expected = str(step.get("expected", "")).strip()
            if not step_expected:
                issues.append(_issue("error", sid, "Verify step %d needs 'expected'." % index))
            elif any(p.search(step_expected) for p in VAGUE_RE):
                issues.append(_issue("error", sid, "Verify step %d expected result is vague." % index))
        if kind in ("action", "navigate") and not str(step.get("target", "")).strip():
            issues.append(_issue("warning", sid, "Step %d has no 'target' (page, URL or field label)." % index))
    if "verify" not in kinds and "human-confirm" not in kinds:
        issues.append(_issue("error", sid, "Scenario needs at least one verify or human-confirm step."))
    if len(roles) > 1:
        switches = sum(1 for a, b in zip(steps, steps[1:]) if a.get("role") != b.get("role"))
        if switches and "role-switch" not in kinds:
            issues.append(_issue("error", sid, "Role changes between steps but no 'role-switch' step is present "
                                 "(the human must log in as the next role)."))

    if scenario["type"] == "Email":
        if "human-confirm" not in kinds:
            issues.append(_issue("error", sid, "Email scenario needs a 'human-confirm' step for receipt."))
        if not scenario.get("requiresHumanConfirmation"):
            issues.append(_issue("error", sid, "Email scenario must set requiresHumanConfirmation=true."))

    is_xm = scenario["module"] == XM_MODULE
    if scenario["type"] == "CrossModule" and not is_xm:
        issues.append(_issue("error", sid, "CrossModule scenarios must use module '%s'." % XM_MODULE))
    if is_xm:
        involved = scenario.get("modulesInvolved") or []
        if len(involved) < 2:
            issues.append(_issue("error", sid, "Cross-module scenario needs 'modulesInvolved' with 2+ modules."))
        for index, step in enumerate(steps, start=1):
            if step.get("module") not in involved:
                issues.append(_issue("error", sid, "Cross-module step %d needs a 'module' from modulesInvolved." % index))
        if not scenario["id"].startswith(XM_CODE + "-"):
            issues.append(_issue("error", sid, "Cross-module ids must start with '%s-'." % XM_CODE))

    for dep in scenario.get("dependsOn", []) or []:
        if dep not in known_ids:
            issues.append(_issue("error", sid, "dependsOn references unknown scenario '%s'." % dep))
        if dep == scenario["id"]:
            issues.append(_issue("error", sid, "Scenario cannot depend on itself."))

    requirement_ids = {r["id"] for r in plan.get("requirements", [])}
    for req_id in scenario.get("covers", []) or []:
        if req_id not in requirement_ids:
            issues.append(_issue("error", sid, "covers references unknown requirement '%s'." % req_id))
    if not scenario.get("covers"):
        issues.append(_issue("warning", sid, "Scenario covers no requirement/business rule (traceability gap)."))
    return issues


def validate_plan(plan):
    issues = []
    codes, names = set(), set()
    for module in plan.get("modules", []):
        label = module.get("name", "(module)")
        for field in ("code", "name", "roles"):
            if not module.get(field):
                issues.append(_issue("error", label, "Plan module missing '%s'." % field))
        if module.get("code") in codes:
            issues.append(_issue("error", label, "Duplicate module code '%s'." % module.get("code")))
        if module.get("name") in names:
            issues.append(_issue("error", label, "Duplicate module name."))
        codes.add(module.get("code"))
        names.add(module.get("name"))
    if XM_CODE in codes:
        issues.append(_issue("error", XM_CODE, "Module code '%s' is reserved for cross-module scenarios." % XM_CODE))
    aliases = [a.get("alias") for a in plan.get("accounts", [])]
    if len(aliases) != len(set(aliases)):
        issues.append(_issue("error", "accounts", "Duplicate account alias."))
    for account in plan.get("accounts", []):
        blob = " ".join(str(v) for v in account.values())
        if any(p.search(blob) for p in CREDENTIAL_RE[:2]):
            issues.append(_issue("error", account.get("alias", "account"),
                                 "Account entry looks like it contains a credential. Aliases and roles only."))
        for forbidden in ("password", "secret", "token"):
            if forbidden in {k.lower() for k in account}:
                issues.append(_issue("error", account.get("alias", "account"),
                                     "Account entry has a '%s' field. Never store credentials." % forbidden))
    return issues


def validate_project(project, module=None, ids=None, for_execution=False):
    plan = project.plan()
    scenarios = project.scenarios()
    issues = validate_plan(plan)
    known_ids = {s.get("id") for s in scenarios}

    seen = set()
    for scenario in scenarios:
        if scenario.get("id") in seen:
            issues.append(_issue("error", scenario.get("id"), "Duplicate scenario id."))
        seen.add(scenario.get("id"))

    module_roles = {m["name"]: set(m.get("roles", [])) for m in plan.get("modules", [])}
    selected = []
    for scenario in scenarios:
        if module and scenario.get("module") != module:
            continue
        if ids and scenario.get("id") not in ids:
            continue
        selected.append(scenario)

    for scenario in selected:
        roles_for_module = module_roles.get(scenario.get("module"))
        if scenario.get("module") == XM_MODULE:
            roles_for_module = set().union(*module_roles.values()) if module_roles else set()
        elif roles_for_module is None:
            issues.append(_issue("error", scenario.get("id"), "Module '%s' is not in the plan." % scenario.get("module")))
        issues.extend(validate_scenario(scenario, plan, known_ids, roles_for_module or set()))

    if for_execution:
        for scenario in selected:
            if scenario.get("status") == "Retired":
                continue
            sid = scenario.get("id")
            if NEEDS_INPUT in _all_text(scenario):
                issues.append(_issue("error", sid, "[NEEDS INPUT] unresolved - cannot execute."))
            if (scenario.get("review") or {}).get("status") != "Approved":
                issues.append(_issue("error", sid, "Not approved by uat-reviewer."))
            if not (scenario.get("approval") or {}).get("by"):
                issues.append(_issue("error", sid, "Not approved by the human operator."))
        if not plan.get("approval"):
            issues.append(_issue("error", "plan", "Plan has not been approved by the human operator."))

    # Module-level coverage checks over the active scenarios in scope.
    active = active_scenarios(selected)
    coverage = requirement_coverage(plan, active_scenarios(scenarios))
    in_scope_modules = {s["module"] for s in active} if (module or ids) else {m["name"] for m in plan.get("modules", [])}
    for module_def in plan.get("modules", []):
        name = module_def["name"]
        if name not in in_scope_modules:
            continue
        module_scenarios = [s for s in active_scenarios(scenarios) if s["module"] == name]
        if not module_scenarios:
            continue
        types = {s["type"] for s in module_scenarios}
        wanted = {"Positive", "Negative", "Edge"}
        if len(module_def.get("roles", [])) > 1:
            wanted.add("Role")
        integrations = {i.lower() for i in module_def.get("integrations", [])}
        if "email" in integrations:
            wanted.add("Email")
        if "report" in integrations or "pdf" in integrations:
            wanted.add("Report")
        for missing in sorted(wanted - types):
            issues.append(_issue("warning", name, "Module has no '%s' scenario." % missing))
    for req in plan.get("requirements", []):
        if req.get("waived"):
            if not req.get("waiverReason"):
                issues.append(_issue("error", req["id"], "Waived requirement needs 'waiverReason'."))
            continue
        module_name = req.get("module")
        if module_name and module_name not in in_scope_modules:
            continue
        if not coverage.get(req["id"]):
            issues.append(_issue("warning", req["id"], "Requirement not covered by any active scenario: %s"
                                 % str(req.get("text", ""))[:80]))
    if scenarios and not any(s.get("smoke") for s in active_scenarios(scenarios)):
        issues.append(_issue("warning", "project", "No scenario is flagged smoke=true."))
    return issues


def has_errors(issues):
    return any(i["level"] == "error" for i in issues)


def format_issues(issues):
    if not issues:
        return "OK: no issues."
    lines = []
    for level in ("error", "warning"):
        for item in [i for i in issues if i["level"] == level]:
            lines.append("%-7s %-12s %s" % (level.upper(), item["id"], item["message"]))
    errors = sum(1 for i in issues if i["level"] == "error")
    lines.append("Summary: %d error(s), %d warning(s)." % (errors, len(issues) - errors))
    return "\n".join(lines)
