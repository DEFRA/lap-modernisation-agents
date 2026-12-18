"""Deterministic quality gate for business rules, journeys and the coverage ledger.

This is the mechanical half of the review. The business-rules-reviewer agent still has to
re-open the cited source and judge accuracy, category, layer and completeness.
"""
import re

from br_core import (CATEGORY_IDS, JOURNEY_ID_RE, LAYERS, LEDGER_KINDS, LEDGER_STATUSES, LEGACY_STATUSES, LEVELS,
                     NEEDS_INPUT, RULE_ID_RE, STEP_ID_RE, STRENGTHS, active_journeys, active_rules, norm_lines,
                     norm_path, review_status, rule_strength, step_gaps)

VAGUE_PATTERNS = [
    r"\bvalidat(es?|ing|ion)\s+(the\s+)?(user\s+|form\s+)?(input|inputs|data|fields?|entries)\b",
    r"\bhandl(es?|ing)\s+(all\s+|any\s+)?(errors?|exceptions?|failures?|cases)\b",
    r"\bas\s+(appropriate|needed|required|necessary)\b",
    r"\bif\s+(appropriate|necessary|needed)\b",
    r"\bappropriate(ly)?\b",
    r"\betc\b\.?",
    r"\band\s+so\s+on\b",
    r"\bvarious\b",
    r"\bproperly\b",
    r"\bcorrectly\b",
    r"\bapplies\s+(the\s+)?business\s+(logic|rules?)\b",
    r"\bchecks?\s+(that\s+)?(the\s+)?(data|input|value)\s+is\s+valid\b",
    r"\bas\s+per\s+(the\s+)?(requirements?|spec(ification)?|design|brd|hld)\b",
    r"\bworks?\s+as\s+expected\b",
    r"\btbd\b",
]
VAGUE_RE = [re.compile(p, re.IGNORECASE) for p in VAGUE_PATTERNS]
SHAPE_RE = re.compile(r"\b(when|if|unless|must|cannot|can't|only|requires?|required|shall|may\s+not|not\s+allowed|at\s+most|"
                      r"at\s+least|no\s+more\s+than|no\s+less\s+than|exceeds?|"
                      r"is\s+(set|calculated|computed|derived|rejected|allowed|denied|sent|raised)|"
                      r"are\s+(set|calculated|computed|derived|rejected|allowed|denied|sent)|equals?|otherwise)\b|[=<>]",
                      re.IGNORECASE)

SECRET_RES = [
    re.compile(r"\b(password|passwd|pwd|passphrase|secret|api[_-]?key|apikey|client[_-]?secret|access[_-]?key|token)\w*"
               r"\s*(?::|=(?!=))\s*@?[\"'](?!\[REDACTED\])[^\"'\r\n]{3,}[\"']", re.IGNORECASE),
    re.compile(r"\b(Password|Pwd)=(?!\[REDACTED\])[^;\s\"'\[]+", re.IGNORECASE),
    re.compile(r"\b(Data Source|Server|Host)\s*=[^;\r\n]+;[^\r\n]*\b(Password|Pwd|User\s*Id|Uid|Integrated Security)\s*=",
               re.IGNORECASE),
    re.compile(r"\b(AccountKey|SharedAccessKey|SharedAccessSignature)\s*=", re.IGNORECASE),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\."),
    re.compile(r"\bbearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE),
]

REQUIRED_FIELDS = ["id", "category", "module", "title", "statement", "plainSummary", "enforcement",
                   "confidence", "impact"]
SUBSTANTIVE_IGNORE = {"review", "humanConfirmation", "revision", "revisionHistory", "createdAt", "createdBy",
                      "updatedAt", "updatedBy", "status", "retiredReason", "retiredBy", "retiredAt"}


def issue(level, rule_id, message, code=""):
    return {"level": level, "id": rule_id, "message": message, "code": code}


def iter_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from iter_strings(item)


def find_secret(rule):
    for text in iter_strings(rule):
        for pattern in SECRET_RES:
            if pattern.search(text):
                return True
    return False


def _present(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple)):
        return len(value) > 0
    return True


def _numbers(text):
    return {n for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", text or "") if n not in ("0", "1")}


def _compact(text):
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def validate_rule(rule, known_journey_ids, known_rule_ids, has_legacy=False):
    rid = rule.get("id") or "(no id)"
    issues = []
    for field in REQUIRED_FIELDS:
        if not _present(rule.get(field)):
            issues.append(issue("error", rid, "Missing required field '%s'." % field, "MISSING_FIELD"))
    if issues:
        return issues

    if not RULE_ID_RE.match(rule["id"]):
        issues.append(issue("error", rid, "Invalid id format (expected e.g. R-CDC-001).", "BAD_ID"))
    if rule["category"] not in CATEGORY_IDS:
        issues.append(issue("error", rid, "Invalid category '%s'. Allowed: %s." % (rule["category"], ", ".join(CATEGORY_IDS)),
                            "BAD_CATEGORY"))
    for field in ("confidence", "impact"):
        if rule[field] not in LEVELS:
            issues.append(issue("error", rid, "Invalid %s '%s'. Allowed: %s." % (field, rule[field], ", ".join(LEVELS)),
                                "BAD_LEVEL"))
    if rule.get("status", "Active") == "Retired" and not rule.get("retiredReason"):
        issues.append(issue("error", rid, "Retired rule needs 'retiredReason'.", "RETIRED_REASON"))

    statement = str(rule["statement"])
    for field in ("statement", "title"):
        for pattern in VAGUE_RE:
            match = pattern.search(str(rule[field]))
            if match:
                issues.append(issue("error", rid, "Vague wording in %s: '%s'. State the exact condition, literal values "
                                    "and outcome." % (field, match.group(0)), "VAGUE"))
                break
    if len(statement.strip()) < 20:
        issues.append(issue("error", rid, "Statement is too short to be a precise rule (min 20 characters).", "SHORT"))
    elif not SHAPE_RE.search(statement):
        issues.append(issue("warning", rid, "Statement has no condition or obligation wording "
                            "(When/If ... then ...; must; only; cannot).", "SHAPE"))
    summary = str(rule["plainSummary"])
    if "\n" in summary.strip():
        issues.append(issue("warning", rid, "plainSummary should be a single line.", "SUMMARY_LINES"))
    if len(summary) > 300:
        issues.append(issue("warning", rid, "plainSummary is long (>300 characters); keep it to one line.", "SUMMARY_LEN"))

    enforcement = rule["enforcement"]
    if not isinstance(enforcement, list):
        issues.append(issue("error", rid, "'enforcement' must be a list.", "ENFORCEMENT"))
        enforcement = []
    excerpts = []
    for index, entry in enumerate(enforcement, start=1):
        label = "enforcement[%d]" % index
        if not isinstance(entry, dict):
            issues.append(issue("error", rid, "%s must be an object." % label, "ENFORCEMENT"))
            continue
        if entry.get("layer") not in LAYERS:
            issues.append(issue("error", rid, "%s: layer must be one of %s." % (label, ", ".join(LAYERS)), "BAD_LAYER"))
        if entry.get("strength") not in STRENGTHS:
            issues.append(issue("error", rid, "%s: strength must be one of %s." % (label, ", ".join(STRENGTHS)),
                                "BAD_STRENGTH"))
        source_ref = entry.get("sourceRef") or {}
        for key in ("path", "symbol", "lines"):
            if not _present(source_ref.get(key)):
                issues.append(issue("error", rid, "%s: sourceRef.%s is required (no source = no rule)." % (label, key),
                                    "NO_SOURCE"))
        if _present(source_ref.get("lines")) and norm_lines(source_ref["lines"]) is None:
            issues.append(issue("error", rid, "%s: sourceRef.lines '%s' must look like 12 or 12-20." % (
                label, source_ref["lines"]), "BAD_LINES"))
        excerpt = entry.get("excerpt")
        if not _present(excerpt):
            issues.append(issue("error", rid, "%s: a short quoted code excerpt is required." % label, "NO_EXCERPT"))
        else:
            excerpts.append(str(excerpt))
            if len(str(excerpt)) > 2000 or str(excerpt).count("\n") > 40:
                issues.append(issue("error", rid, "%s: excerpt is too long; quote only the lines that encode the rule." % label,
                                    "EXCERPT_LONG"))
        if entry.get("layer") == "UI" and entry.get("strength") == "Authoritative":
            issues.append(issue("warning", rid, "%s: a UI-layer check is Authoritative only if it is enforced "
                                "server-side in the UI layer (e.g. Razor PageModel); confirm." % label, "UI_AUTHORITATIVE"))
        if entry.get("layer") == "Database" and entry.get("strength") == "UiOnly":
            issues.append(issue("error", rid, "%s: Database layer cannot be UiOnly." % label, "LAYER_STRENGTH"))
        if entry.get("layer") == "UI" and entry.get("strength") == "DbOnly":
            issues.append(issue("error", rid, "%s: UI layer cannot be DbOnly." % label, "LAYER_STRENGTH"))

    category = rule["category"]
    if category == "CALCULATION" and not _present(rule.get("formula")):
        issues.append(issue("error", rid, "CALCULATION rules require the exact 'formula'.", "NO_FORMULA"))
    if category == "WORKFLOW":
        transition = rule.get("statusTransition")
        if not isinstance(transition, dict) or not all(_present(transition.get(k)) for k in ("from", "to", "by")):
            issues.append(issue("error", rid, "WORKFLOW rules require statusTransition {from, to, by}.", "NO_TRANSITION"))
    if category == "NOTIFICATION":
        if not _present(rule.get("triggers")):
            issues.append(issue("error", rid, "NOTIFICATION rules require 'triggers'.", "NO_TRIGGERS"))
        if not _present(rule.get("recipients")):
            issues.append(issue("warning", rid, "NOTIFICATION rule has no 'recipients'.", "NO_RECIPIENTS"))
    if category == "TEMPORAL" and not (_present(rule.get("schedule")) or _present(rule.get("period"))):
        issues.append(issue("error", rid, "TEMPORAL rules require 'schedule' or 'period'.", "NO_SCHEDULE"))
    if category == "AUTHORISATION" and not _present(rule.get("rolesAffected")):
        issues.append(issue("warning", rid, "AUTHORISATION rule has no 'rolesAffected'.", "NO_ROLES"))
    if category == "AUDIT" and not _present(rule.get("auditFields")):
        issues.append(issue("warning", rid, "AUDIT rule has no 'auditFields'.", "NO_AUDIT_FIELDS"))

    if find_secret(rule):
        issues.append(issue("error", rid, "Secret-like content (password, key, token or connection string) found. "
                            "Replace the value with [REDACTED] in every field and excerpt.", "SECRET"))
    if any(NEEDS_INPUT in text for text in iter_strings(rule)):
        issues.append(issue("warning", rid, "Contains a [NEEDS INPUT] marker; resolve before approval.", "NEEDS_INPUT"))

    journey_ids = rule.get("journeyIds") or []
    for journey_id in journey_ids:
        if journey_id not in known_journey_ids:
            issues.append(issue("error", rid, "Unknown journeyId '%s'. Save the journey first." % journey_id, "UNKNOWN_JOURNEY"))
    if not journey_ids:
        issues.append(issue("warning", rid, "Rule is not linked to any journey.", "NO_JOURNEY"))
    for related in rule.get("relatedRuleIds") or []:
        if related == rid:
            issues.append(issue("error", rid, "A rule cannot be related to itself.", "SELF_RELATION"))
        elif related not in known_rule_ids:
            issues.append(issue("error", rid, "Unknown relatedRuleId '%s'." % related, "UNKNOWN_RELATED"))

    legacy = rule.get("legacy") or {"status": "NotApplicable"}
    legacy_status = legacy.get("status", "NotApplicable")
    if legacy_status not in LEGACY_STATUSES:
        issues.append(issue("error", rid, "legacy.status must be one of %s." % ", ".join(LEGACY_STATUSES), "BAD_LEGACY"))
    else:
        if legacy_status in ("Same", "Differs", "MissingInNew"):
            ref = legacy.get("sourceRef") or {}
            if not all(_present(ref.get(k)) for k in ("path", "symbol", "lines")):
                issues.append(issue("error", rid, "legacy.status %s needs legacy.sourceRef {path, symbol, lines}." % legacy_status,
                                    "LEGACY_SOURCE"))
        if legacy_status == "Differs" and not _present(legacy.get("note")):
            issues.append(issue("error", rid, "legacy.status Differs needs a note saying how it differs.", "LEGACY_NOTE"))
        if not has_legacy and legacy_status != "NotApplicable":
            issues.append(issue("warning", rid, "Legacy status set but the project has no legacy codebase path.", "LEGACY_PATH"))
        if has_legacy and legacy_status == "NotApplicable":
            issues.append(issue("info", rid, "Parity not assessed (legacy.status NotApplicable) although a legacy codebase "
                                "is recorded.", "PARITY_UNASSESSED"))

    conflicts = rule.get("conflicts")
    if conflicts is not None:
        if not isinstance(conflicts, list):
            issues.append(issue("error", rid, "'conflicts' must be a list.", "CONFLICTS"))
        else:
            for index, conflict in enumerate(conflicts, start=1):
                if not isinstance(conflict, dict) or not _present(conflict.get("description")):
                    issues.append(issue("error", rid, "conflicts[%d] needs a 'description'." % index, "CONFLICTS"))
    if len(excerpts) >= 2 and not rule.get("conflicts"):
        sets = [_numbers(text) for text in excerpts]
        union = set().union(*sets)
        common = set.intersection(*sets)
        if union - common:
            issues.append(issue("warning", rid, "Numeric literals differ between enforcement points (%s). If the layers "
                                "disagree, record it in 'conflicts'." % ", ".join(sorted(union - common)[:6]), "POSSIBLE_CONFLICT"))

    haystack = _compact(" ".join(excerpts))
    missing = []
    for key, value in list((rule.get("thresholds") or {}).items()) + list((rule.get("constants") or {}).items()):
        if _present(value) and _compact(value) not in haystack:
            missing.append("%s=%s" % (key, value))
    for message in rule.get("messages") or []:
        if _present(message) and _compact(message) not in haystack:
            missing.append("message '%s'" % str(message)[:40])
    if missing:
        issues.append(issue("warning", rid, "Literal(s) not found in the quoted excerpts: %s. Copy literals exactly or add the "
                            "line that holds them." % "; ".join(missing[:5]), "LITERAL_NOT_IN_EXCERPT"))

    strength = rule_strength(rule)
    if strength == "UiOnly":
        issues.append(issue("warning", rid, "FINDING: enforced only in the UI (UiOnly). Not authoritative; "
                            "no business-layer or database enforcement found.", "UI_ONLY"))
    elif strength == "DbOnly":
        issues.append(issue("warning", rid, "FINDING: hidden rule - enforced only in the database (DbOnly).", "HIDDEN_RULE"))
    if rule.get("conflicts"):
        issues.append(issue("warning", rid, "FINDING: conflicting enforcement recorded (%d)." % len(rule["conflicts"]), "CONFLICT"))
    return issues


def validate_journey(journey, rule_ids):
    jid = journey.get("id") or "(no id)"
    issues = []
    if not JOURNEY_ID_RE.match(str(journey.get("id", ""))):
        issues.append(issue("error", jid, "Invalid journey id (expected e.g. J-01).", "BAD_JOURNEY_ID"))
    if not _present(journey.get("name")):
        issues.append(issue("error", jid, "Journey needs a name.", "JOURNEY_NAME"))
    steps = journey.get("steps")
    if not isinstance(steps, list) or not steps:
        issues.append(issue("error", jid, "Journey needs at least one step.", "NO_STEPS"))
        return issues
    seen = set()
    for index, step in enumerate(steps, start=1):
        sid = step.get("id")
        label = "%s step %d" % (jid, index)
        if not sid or not STEP_ID_RE.match(str(sid)):
            issues.append(issue("error", jid, "%s: invalid step id." % label, "BAD_STEP_ID"))
        elif sid in seen:
            issues.append(issue("error", jid, "%s: duplicate step id '%s'." % (label, sid), "DUP_STEP"))
        seen.add(sid)
        for key in ("name", "actor", "module"):
            if not _present(step.get(key)):
                issues.append(issue("error", jid, "%s: '%s' is required." % (label, key), "STEP_FIELD"))
        for rule_id in step.get("ruleIds") or []:
            if rule_id not in rule_ids:
                issues.append(issue("error", jid, "%s: unknown ruleId '%s'." % (label, rule_id), "STEP_RULE"))
    for step in steps:
        for target in step.get("next") or []:
            if target not in seen:
                issues.append(issue("error", jid, "Step '%s': next '%s' is not a step of this journey." % (step.get("id"), target),
                                    "STEP_NEXT"))
    for text in iter_strings(journey):
        if any(p.search(text) for p in SECRET_RES):
            issues.append(issue("error", jid, "Secret-like content found in journey.", "SECRET"))
            break
    return issues


def validate_ledger_entry(entry):
    label = "%s:%s" % (entry.get("area"), entry.get("path"))
    issues = []
    for key in ("area", "kind", "path", "status"):
        if not _present(entry.get(key)):
            issues.append(issue("error", label, "Ledger entry needs '%s'." % key, "LEDGER_FIELD"))
    if issues:
        return issues
    if entry["kind"] not in LEDGER_KINDS:
        issues.append(issue("error", label, "kind must be one of %s." % ", ".join(LEDGER_KINDS), "LEDGER_KIND"))
    if entry["status"] not in LEDGER_STATUSES:
        issues.append(issue("error", label, "status must be one of %s." % ", ".join(LEDGER_STATUSES), "LEDGER_STATUS"))
    elif entry["status"] in ("Skipped", "NotApplicable") and not _present(entry.get("reason")):
        issues.append(issue("error", label, "Status %s needs a reason." % entry["status"], "LEDGER_REASON"))
    for text in iter_strings(entry):
        if any(p.search(text) for p in SECRET_RES):
            issues.append(issue("error", label, "Secret-like content found in ledger entry.", "SECRET"))
            break
    return issues


def validate_project(data, rule_filter=None):
    """Validate the whole project; rule_filter limits rule-level checks to a set of ids."""
    context = data["context"]
    rules = data["rules"]
    journeys = data["journeys"]
    has_legacy = bool(context.get("legacyCodebasePath"))
    journey_ids = {j["id"] for j in journeys}
    rule_ids = {r["id"] for r in rules}
    issues = []
    for rule in active_rules(rules):
        if rule_filter is not None and rule["id"] not in rule_filter:
            continue
        issues.extend(validate_rule(rule, journey_ids, rule_ids, has_legacy))
    if rule_filter is not None:
        return issues

    rules_by_id = {r["id"]: r for r in rules}
    for journey in active_journeys(journeys):
        issues.extend(validate_journey(journey, rule_ids))
        for step in step_gaps(journey, rules_by_id):
            issues.append(issue("warning", journey["id"], "Step '%s' (%s) has no rules and no 'noRulesNote' confirming none "
                                "were found." % (step.get("id"), step.get("name")), "STEP_NO_RULES"))
        for step in journey.get("steps", []):
            for rid in step.get("ruleIds") or []:
                if rules_by_id.get(rid, {}).get("status") == "Retired":
                    issues.append(issue("warning", journey["id"], "Step '%s' lists retired rule %s." % (step.get("id"), rid),
                                        "STEP_RETIRED_RULE"))

    seen = {}
    for rule in active_rules(rules):
        for entry in rule.get("enforcement", []) or []:
            ref = entry.get("sourceRef") or {}
            key = (rule.get("module"), rule.get("category"), norm_path(ref.get("path")), str(ref.get("symbol")),
                   str(ref.get("lines")))
            if key in seen and seen[key] != rule["id"]:
                issues.append(issue("warning", rule["id"], "Possible duplicate of %s (same module, category and source)." % seen[key],
                                    "DUPLICATE"))
            seen.setdefault(key, rule["id"])

    ledger = data["ledger"]
    ledger_paths = []
    for entry in ledger:
        issues.extend(validate_ledger_entry(entry))
        ledger_paths.append(norm_path(entry.get("path")))
        if entry.get("status") == "Pending":
            issues.append(issue("warning", "%s:%s" % (entry.get("area"), entry.get("path")),
                                "Ledger item is still Pending (discovered but not examined).", "LEDGER_PENDING"))
    for rule in active_rules(rules):
        for entry in rule.get("enforcement", []) or []:
            path = norm_path((entry.get("sourceRef") or {}).get("path"))
            if ledger and path and not any(p.endswith(path) or path.endswith(p) for p in ledger_paths if p):
                issues.append(issue("warning", rule["id"], "Cited source '%s' is not in the coverage ledger." % (
                    (entry.get("sourceRef") or {}).get("path")), "NOT_IN_LEDGER"))
    if not ledger:
        issues.append(issue("warning", "project", "Coverage ledger is empty: record what was examined versus what exists.",
                            "LEDGER_EMPTY"))

    stats_rules = active_rules(rules)
    by_module = {}
    for rule in stats_rules:
        by_module.setdefault(rule["module"], set()).add(rule["category"])
    for module, categories in sorted(by_module.items()):
        absent = [c for c in CATEGORY_IDS if c not in categories]
        if absent:
            issues.append(issue("info", module, "No rules found for: %s. Confirm these absences with an SME." % ", ".join(absent),
                                "CATEGORY_ABSENT"))
    unreviewed = sum(1 for r in stats_rules if review_status(r) == "Unreviewed")
    if unreviewed:
        issues.append(issue("info", "project", "%d active rule(s) are not yet independently reviewed." % unreviewed, "UNREVIEWED"))
    return issues


def has_errors(issues):
    return any(i["level"] == "error" for i in issues)


def format_issues(issues, limit=200):
    if not issues:
        return "OK: no issues."
    lines = []
    for level in ("error", "warning", "info"):
        for item in [i for i in issues if i["level"] == level][:limit]:
            lines.append("%-7s %-14s %s" % (level.upper(), item["id"], item["message"]))
    counts = {lvl: sum(1 for i in issues if i["level"] == lvl) for lvl in ("error", "warning", "info")}
    lines.append("Summary: %d error(s), %d warning(s), %d info." % (counts["error"], counts["warning"], counts["info"]))
    return "\n".join(lines)


def substantive(rule):
    """The part of a rule that, when changed, invalidates review and human confirmation."""
    return {k: v for k, v in rule.items() if k not in SUBSTANTIVE_IGNORE}
