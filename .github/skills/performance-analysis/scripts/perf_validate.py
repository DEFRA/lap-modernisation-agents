"""Deterministic quality gate for findings, call paths and intake context.

This is the mechanical half of the review. The performance-reviewer agent must still
re-open each cited location and judge whether the mechanism, impact and fix are right.
"""
import re
from pathlib import Path

from perf_core import (CATEGORIES, CONFIDENCE_LEVELS, EFFORTS, EVIDENCE_TYPES, FINDING_ID_RE,
                       HOP_ID_RE, IMPACT_LEVELS, LAYERS, LINES_RE, NEEDS_INPUT, PHASES, REVIEW_STATUSES,
                       STACK_CONFIDENCE, STATUSES, all_hops, find_secret, flatten_text, measurements_for,
                       parse_lines, resolve_source, stack_status)

VAGUE_PATTERNS = [
    r"\b(may|might|could|can|would|possibly|potentially|probably)\s+(be|become|get|cause|lead\s+to|result\s+in)?\s*"
    r"(slow|slower|inefficient|a\s+problem|an\s+issue|issues?|problems?|expensive)\b",
    r"\b(may|might|could|can)\s+(be\s+)?(slow|inefficient)\b",
    r"\boptimi[sz](e|ed|es|ing|ation)\b",
    r"\betc\.?\b",
    r"\binefficient\b(?!\s+because)",
    r"\bnot\s+(optimal|optimised|optimized|ideal|efficient)\b",
    r"\b(bad|poor)\s+for\s+performance\b",
    r"\bperformance\s+(issue|problem|concern|hit|impact)s?\s*\.?$",
    r"\bshould\s+be\s+(faster|improved|better)\b",
    r"\btbd\b",
    r"\band\s+so\s+on\b",
    r"\bsome\s+(overhead|cost)\b",
]
VAGUE_RE = [re.compile(p, re.IGNORECASE) for p in VAGUE_PATTERNS]
VAGUE_TRIGGER_RE = re.compile(r"^\s*(large|big|huge|lots\s+of|many|high)\s+(data|volumes?|records|rows|load|"
                              r"traffic)\s*\.?\s*$", re.IGNORECASE)
VOLUME_UNKNOWN_RE = re.compile(r"volumes?\s+unknown", re.IGNORECASE)
MEASURED_CLAIM_RE = re.compile(r"(?<!un)(?<!not\s)(?<!never\s)\bmeasured\b", re.IGNORECASE)
UNIT_RE = re.compile(r"^\s*(ms|msec|s|sec|secs|seconds?|minutes?|mins?|hours?|%|x|times|mb|gb|kb)\b|^\s*%",
                     re.IGNORECASE)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)

REQUIRED_TEXT = ["title", "journey", "category", "antiPattern", "excerpt", "mechanism", "trigger",
                 "confidence", "howToConfirm", "tradeoffs", "risk", "effort", "stackPack"]
SECRET_HINT = " Redact the value (for example password=<redacted>) and resubmit; findings never hold credentials."


def issue(level, item_id, message):
    return {"level": level, "id": item_id, "message": message}


def has_errors(issues):
    return any(i["level"] == "error" for i in issues)


def format_issues(issues):
    if not issues:
        return "No issues."
    lines = []
    for i in issues:
        lines.append("%s [%s] %s" % (i["level"].upper(), i["id"], i["message"]))
    errors = sum(1 for i in issues if i["level"] == "error")
    lines.append("%d error(s), %d warning(s)." % (errors, len(issues) - errors))
    return "\n".join(lines)


def available_packs():
    packs_dir = Path(__file__).resolve().parents[1] / "references" / "stack-packs"
    names = {p.stem for p in packs_dir.glob("*.md")} if packs_dir.is_dir() else set()
    return sorted(names)


def _norm(text):
    return re.sub(r"\s+", " ", text).strip()


def _numbers(text):
    """Set of normalised numbers in text (commas removed, trailing .0 dropped)."""
    found = set()
    for match in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text or ""):
        found.add(match.group(0).replace(",", "").rstrip("."))
    return found


def _known_text(finding, context, hops_by_id, measurements):
    parts = [flatten_text(context.get("dataVolumes")), flatten_text(context.get("symptoms")),
             flatten_text(context.get("environment")), flatten_text(context.get("notes")),
             flatten_text([e.get("note") for e in context.get("evidence", []) or []]),
             flatten_text(finding.get("excerpt")), flatten_text(measurements)]
    for entry in context.get("evidence", []) or []:
        resolved = resolve_source(context, entry["path"]) if entry.get("path") else None
        if resolved is not None:
            try:
                parts.append(resolved.read_text(encoding="utf-8-sig", errors="replace")[:200000])
            except OSError:
                pass
    for hop_id in finding.get("callPathHopIds", []) or []:
        if hop_id in hops_by_id:
            parts.append(flatten_text(hops_by_id[hop_id][1]))
    return "\n".join(parts)


def _check_numbers(item_id, label, text, known_numbers, units_are_errors, issues):
    for match in re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)", text or ""):
        value = match.group(1).replace(",", "").rstrip(".")
        try:
            if float(value) <= 3:
                continue
        except ValueError:
            continue
        if value in known_numbers:
            continue
        tail = (text or "")[match.end():match.end() + 14]
        with_unit = bool(UNIT_RE.match(tail))
        if with_unit and units_are_errors:
            issues.append(issue("error", item_id, "%s quotes '%s' with a unit, which is not in the provided "
                                "volumes, evidence, code or measurements. Estimates must not invent timings, sizes "
                                "or percentages; express them as counts or complexity (for example 'one query per "
                                "row') or say 'volume unknown - needs input'." % (label, match.group(1))))
        else:
            issues.append(issue("warning", item_id, "%s contains the number %s that is not traceable to the "
                                "provided volumes, evidence or code; the reviewer will check it." %
                                (label, match.group(1))))


def _check_source_ref(ref, item_id, label, issues):
    if not isinstance(ref, dict):
        issues.append(issue("error", item_id, "%s must be an object with path, symbol and lines." % label))
        return False
    ok = True
    for key in ("path", "symbol", "lines"):
        if ref.get(key) in (None, "", []):
            issues.append(issue("error", item_id, "%s is missing '%s'." % (label, key)))
            ok = False
    if ok and not LINES_RE.match(str(ref["lines"]).strip()):
        issues.append(issue("error", item_id, "%s lines '%s' must look like 42 or 42-60." % (label, ref["lines"])))
        ok = False
    return ok


def _check_against_file(finding, context, item_id, issues):
    ref = finding["sourceRef"]
    resolved = resolve_source(context, ref["path"])
    if resolved is None:
        issues.append(issue("warning", item_id, "Cannot resolve '%s' under the recorded codebase paths, so the "
                            "excerpt was not checked against the file. The reviewer must open it." % ref["path"]))
        return
    try:
        if resolved.stat().st_size > 5 * 1024 * 1024:
            return
        file_lines = resolved.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError as exc:
        issues.append(issue("warning", item_id, "Could not read %s: %s" % (resolved, exc)))
        return
    normalised = [_norm(line) for line in file_lines]
    blob = "\n".join(normalised)
    start, end = parse_lines(ref["lines"]) or (None, None)
    if start is not None and start > len(file_lines):
        issues.append(issue("error", item_id, "sourceRef lines %s are beyond the end of %s (%d lines)." %
                            (ref["lines"], ref["path"], len(file_lines))))
    excerpt_lines = []
    for raw in str(finding["excerpt"]).splitlines():
        line = _norm(raw)
        if len(line) < 6 or re.fullmatch(r"(//|--|#|/\*)?\s*(\.\.\.|\[\.\.\.\]|\u2026)\s*(\*/)?", line):
            continue
        excerpt_lines.append(line)
    missing = [line for line in excerpt_lines if line not in blob]
    if missing:
        issues.append(issue("error", item_id, "Excerpt is not verbatim from %s (line not found: \"%s\"). Quote the "
                            "code exactly as it appears, or mark elisions with '...'." % (ref["path"], missing[0][:80])))
        return
    if excerpt_lines and start is not None:
        first = excerpt_lines[0]
        positions = [i + 1 for i, line in enumerate(normalised) if first in line]
        if positions and not any(start - 3 <= p <= end + 3 for p in positions):
            issues.append(issue("warning", item_id, "The first excerpt line is at line(s) %s but sourceRef cites "
                                "%s; correct the line numbers." % (", ".join(map(str, positions[:5])), ref["lines"])))


def validate_finding(finding, context, hops_by_id, measurements, packs=None):
    fid = finding.get("id") or "(new)"
    issues = []
    packs = packs if packs is not None else available_packs()

    for field in REQUIRED_TEXT:
        value = finding.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            issues.append(issue("error", fid, "Missing required field '%s'." % field))
    if not isinstance(finding.get("callPathHopIds"), list):
        issues.append(issue("error", fid, "Missing required field 'callPathHopIds' (use [] for none)."))
    for key in ("sourceRef", "estimatedImpact", "recommendation"):
        if not isinstance(finding.get(key), dict):
            issues.append(issue("error", fid, "Missing required object '%s'." % key))
    if has_errors(issues):
        return issues

    if finding.get("id") and not FINDING_ID_RE.match(finding["id"]):
        issues.append(issue("error", fid, "Invalid id format (expected F-001)."))
    if finding["category"] not in CATEGORIES:
        issues.append(issue("error", fid, "Invalid category '%s'. Allowed: %s." % (finding["category"],
                                                                                    ", ".join(CATEGORIES))))
    if finding["confidence"] not in CONFIDENCE_LEVELS:
        issues.append(issue("error", fid, "Invalid confidence '%s'. Allowed: %s." % (finding["confidence"],
                                                                                       ", ".join(CONFIDENCE_LEVELS))))
    if finding["effort"] not in EFFORTS:
        issues.append(issue("error", fid, "Invalid effort '%s'. Allowed: S, M, L." % finding["effort"]))
    status = finding.get("status", "Active")
    if status not in STATUSES:
        issues.append(issue("error", fid, "Invalid status '%s'." % status))
    if status in ("Retired", "Fixed") and not finding.get("statusReason"):
        issues.append(issue("error", fid, "%s finding needs 'statusReason'." % status))
    review = finding.get("review")
    if review and review.get("status") not in REVIEW_STATUSES:
        issues.append(issue("error", fid, "Invalid review status '%s'." % review.get("status")))

    stack_pack = finding["stackPack"]
    if stack_pack not in packs and not str(stack_pack).startswith("other:"):
        issues.append(issue("error", fid, "Unknown stackPack '%s'. Use one of: %s, or 'other:<name>'." %
                            (stack_pack, ", ".join(packs))))

    ok_ref = _check_source_ref(finding["sourceRef"], fid, "sourceRef", issues)

    impact = finding["estimatedImpact"]
    if impact.get("level") not in IMPACT_LEVELS:
        issues.append(issue("error", fid, "estimatedImpact.level must be one of High, Medium, Low."))
    for key in ("basis", "magnitudeNote"):
        if not str(impact.get(key, "")).strip():
            issues.append(issue("error", fid, "estimatedImpact.%s is required." % key))
    basis = str(impact.get("basis", ""))
    volume_names = [str(v.get("name", "")).lower() for v in context.get("dataVolumes", []) or [] if v.get("name")]
    anchored = (re.search(r"\d", basis) or VOLUME_UNKNOWN_RE.search(basis)
                or any(name and name in basis.lower() for name in volume_names))
    if basis.strip() and not anchored:
        issues.append(issue("error", fid, "estimatedImpact.basis must reference a trigger or data volume from the "
                            "intake (a number or a named volume) or state 'volume unknown - needs input'."))
    if impact.get("label", "Estimated") != "Estimated":
        issues.append(issue("error", fid, "estimatedImpact.label must be 'Estimated'. Measured values are recorded "
                            "with record-measurement."))
    if finding["confidence"] != "Measured":
        for key in ("basis", "magnitudeNote"):
            if MEASURED_CLAIM_RE.search(str(impact.get(key, ""))):
                issues.append(issue("error", fid, "estimatedImpact.%s presents an estimate as measured. Only "
                                    "record-measurement may establish a measurement." % key))

    for label, text in (("mechanism", finding["mechanism"]), ("recommendation.summary",
                                                              finding["recommendation"].get("summary", ""))):
        for pattern in VAGUE_RE:
            match = pattern.search(text)
            if match:
                issues.append(issue("error", fid, "%s is vague ('%s'). State the exact mechanism: what executes, "
                                    "how often, and why that costs time or memory." % (label, match.group(0))))
                break
    if len(finding["mechanism"].split()) < 12:
        issues.append(issue("error", fid, "mechanism is too short (min 12 words); explain precisely why it is slow."))
    if VAGUE_TRIGGER_RE.match(finding["trigger"]):
        issues.append(issue("error", fid, "trigger is vague. State the data volume or condition where it hurts, "
                            "tied to the intake, or 'volume unknown - needs input'."))

    recommendation = finding["recommendation"]
    steps = recommendation.get("steps")
    if not isinstance(steps, list) or not [s for s in steps if str(s).strip()]:
        issues.append(issue("error", fid, "recommendation.steps must be a non-empty list."))
    if not str(recommendation.get("summary", "")).strip():
        issues.append(issue("error", fid, "recommendation.summary is required."))
    if not str(recommendation.get("docsRef", "")).strip():
        issues.append(issue("error", fid, "recommendation.docsRef is required (official guidance name and "
                            "section; do not invent URLs)."))
    elif URL_RE.search(str(recommendation["docsRef"])):
        issues.append(issue("warning", fid, "docsRef contains a URL; confirm it exists. Prefer the document name "
                            "and section."))
    for key in ("before", "after"):
        if finding["effort"] in ("S", "M") and not str(recommendation.get(key, "")).strip():
            issues.append(issue("error", fid, "recommendation.%s (code or SQL) is required when effort is S or M." %
                                key))
        elif finding["effort"] == "L" and not str(recommendation.get(key, "")).strip():
            issues.append(issue("warning", fid, "recommendation.%s is empty; describe the target design in steps."
                                % key))

    text = flatten_text({k: v for k, v in finding.items() if k not in ("review", "revisionLog")})
    secret = find_secret(text)
    if secret:
        issues.append(issue("error", fid, "Credential-like content detected (%s)." % secret + SECRET_HINT))
    if NEEDS_INPUT in text:
        issues.append(issue("warning", fid, "Contains [NEEDS INPUT] - resolve before the report is presented."))

    hop_ids = finding["callPathHopIds"]
    journeys = set()
    for hop_id in hop_ids:
        if hop_id not in hops_by_id:
            issues.append(issue("error", fid, "Unknown callPathHopId '%s'. Save the call path first." % hop_id))
        else:
            journeys.add(hops_by_id[hop_id][0])
    if journeys and journeys != {finding["journey"]}:
        issues.append(issue("error", fid, "callPathHopIds belong to journey(s) %s but the finding journey is '%s'." %
                            (", ".join(sorted(journeys)), finding["journey"])))
    if not hop_ids:
        issues.append(issue("warning", fid, "Not tied to a call-path hop; fine for a general scan, but name the "
                            "journey hop when one exists."))

    measured = measurements_for(measurements, finding.get("id"))
    if finding["confidence"] == "Measured" and not measured:
        issues.append(issue("error", fid, "Confidence 'Measured' requires a measurement record. Use "
                            "record-measurement with the developer-provided values and source."))
    if measured and finding["confidence"] != "Measured":
        issues.append(issue("warning", fid, "Measurement records exist but confidence is not 'Measured'."))
    if stack_status(context) == "Unknown" and finding["confidence"] == "Confirmed-in-code" \
            and stack_pack == "generic":
        issues.append(issue("error", fid, "Stack is unknown, so generic-pack findings must be labelled "
                            "'Suspected-needs-measurement' (or 'Measured' with evidence), not Confirmed-in-code."))
    detected_packs = {p for item in context.get("stackDetected", []) or [] for p in item.get("packs", []) or []}
    if stack_pack != "generic" and not str(stack_pack).startswith("other:") and detected_packs \
            and stack_pack not in detected_packs:
        issues.append(issue("warning", fid, "stackPack '%s' is not among the packs recorded for this project (%s)." %
                            (stack_pack, ", ".join(sorted(detected_packs)))))

    known = _numbers(_known_text(finding, context, hops_by_id, measured))
    if not VOLUME_UNKNOWN_RE.search(basis):
        _check_numbers(fid, "estimatedImpact.basis", basis, known, True, issues)
    _check_numbers(fid, "estimatedImpact.magnitudeNote", str(impact.get("magnitudeNote", "")), known, True, issues)
    _check_numbers(fid, "trigger", finding["trigger"], known, False, issues)

    if ok_ref and status == "Active":
        _check_against_file(finding, context, fid, issues)
    if len(str(finding["excerpt"]).splitlines()) > 40:
        issues.append(issue("warning", fid, "Excerpt longer than 40 lines; quote only the lines that matter."))
    return issues


def validate_callpath(callpath, context, other_hop_ids):
    journey = callpath.get("journey")
    cid = "callpath:%s" % (journey or "(no journey)")
    issues = []
    if not str(journey or "").strip():
        return [issue("error", cid, "Call path needs a 'journey' name.")]
    hops = callpath.get("hops")
    if not isinstance(hops, list) or not hops:
        return [issue("error", cid, "Call path needs a non-empty 'hops' list.")]
    seen = set()
    for index, hop in enumerate(hops, 1):
        label = "%s hop %d" % (cid, index)
        hid = hop.get("id")
        if not hid or not HOP_ID_RE.match(str(hid)):
            issues.append(issue("error", label, "Invalid or missing hop id (letters, digits, '.', '_', '-')."))
            continue
        if hid in seen:
            issues.append(issue("error", label, "Duplicate hop id '%s' in this call path." % hid))
        if hid in other_hop_ids:
            issues.append(issue("error", label, "Hop id '%s' is already used by another journey; hop ids are "
                                "unique across the project." % hid))
        seen.add(hid)
        if hop.get("layer") not in LAYERS:
            issues.append(issue("error", label, "Invalid layer '%s'. Allowed: %s." % (hop.get("layer"),
                                                                                       ", ".join(LAYERS))))
        if not str(hop.get("name", "")).strip():
            issues.append(issue("error", label, "Hop 'name' is required."))
        if not str(hop.get("evidence", "")).strip():
            issues.append(issue("error", label, "Hop 'evidence' note is required: what in the code proves this "
                                "hop calls the next."))
        if _check_source_ref(hop.get("sourceRef"), label, "sourceRef", issues):
            if resolve_source(context, hop["sourceRef"]["path"]) is None:
                issues.append(issue("warning", label, "Cannot resolve '%s' under the recorded codebase paths." %
                                    hop["sourceRef"]["path"]))
    secret = find_secret(flatten_text(callpath))
    if secret:
        issues.append(issue("error", cid, "Credential-like content detected (%s)." % secret + SECRET_HINT))
    return issues


def validate_context(context):
    issues = []
    cid = "context"
    if context.get("phase") not in PHASES:
        issues.append(issue("error", cid, "Invalid phase '%s'. Allowed: %s." % (context.get("phase"),
                                                                                  ", ".join(PHASES))))
    for item in context.get("stackDetected", []) or []:
        if not item.get("name"):
            issues.append(issue("error", cid, "Each stackDetected entry needs a 'name'."))
        if item.get("confidence") not in STACK_CONFIDENCE:
            issues.append(issue("error", cid, "stackDetected '%s' confidence must be one of %s." %
                                (item.get("name"), ", ".join(STACK_CONFIDENCE))))
        if not isinstance(item.get("packs", []), list):
            issues.append(issue("error", cid, "stackDetected 'packs' must be a list."))
    for item in context.get("dataVolumes", []) or []:
        if not item.get("name") or str(item.get("value", "")).strip() == "":
            issues.append(issue("error", cid, "Each dataVolumes entry needs 'name' and 'value'."))
    for item in context.get("evidence", []) or []:
        if item.get("type") not in EVIDENCE_TYPES:
            issues.append(issue("error", cid, "Evidence type '%s' invalid. Allowed: %s." %
                                (item.get("type"), ", ".join(EVIDENCE_TYPES))))
        if not item.get("name"):
            issues.append(issue("error", cid, "Each evidence entry needs a 'name'."))
    for path in context.get("codebasePaths", []) or []:
        if not Path(path).exists():
            issues.append(issue("warning", cid, "Codebase path does not exist: %s" % path))
    secret = find_secret(flatten_text(context))
    if secret:
        issues.append(issue("error", cid, "Credential-like content detected in the context (%s)." % secret +
                            SECRET_HINT))
    scope = context.get("scope") or {}
    if not scope.get("generalScan") and not scope.get("journeys"):
        issues.append(issue("warning", cid, "No scope recorded: name a journey or set general scan."))
    return issues


def validate_findings(findings, context, callpaths, measurements, ids=None):
    hops = all_hops(callpaths)
    issues = []
    packs = available_packs()
    seen_keys = {}
    for finding in findings:
        if ids and finding.get("id") not in ids:
            continue
        issues.extend(validate_finding(finding, context, hops, measurements, packs))
        if finding.get("status", "Active") == "Active" and isinstance(finding.get("sourceRef"), dict):
            key = (str(finding["sourceRef"].get("path", "")).lower(), str(finding["sourceRef"].get("symbol", "")),
                   str(finding.get("antiPattern", "")).lower())
            if key in seen_keys:
                issues.append(issue("error", finding.get("id"), "Duplicate of %s (same file, symbol and anti-pattern)."
                                    % seen_keys[key]))
            seen_keys[key] = finding.get("id")
    return issues


def validate_project(project, ids=None):
    context = project.runtime_context()
    callpaths = project.callpaths()
    issues = validate_context(context)
    other = set()
    for callpath in callpaths:
        issues.extend(validate_callpath(callpath, context, other))
        other.update(h.get("id") for h in callpath.get("hops", []))
    issues.extend(validate_findings(project.findings(), context, callpaths, project.measurements(), ids))
    return issues
