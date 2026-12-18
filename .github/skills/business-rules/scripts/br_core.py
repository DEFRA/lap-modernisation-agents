"""Shared storage and domain helpers for the Business Rules toolkit.

Canonical state is JSON, stored per project under
<ANALYSIS_ROOT>/<project>/business-rules/ where ANALYSIS_ROOT is the environment variable
ANALYSIS_PROJECTS_ROOT or <repo>/analysis-projects. The HTML, Excel and Markdown outputs are
generated views of that state and are never edited by hand.
"""
import datetime
import json
import os
import re
import tempfile
from pathlib import Path

CATEGORIES = [
    ("VALIDATION", "Validation", "Validation rules (data integrity)", "VA",
     "Required fields, formats, ranges, lengths, uniqueness."),
    ("CALCULATION", "Calculation", "Calculation / derivation rules", "CA",
     "Values computed or derived from other data."),
    ("WORKFLOW", "Workflow", "Workflow / process rules", "WF",
     "State transitions and who can move an item to the next step."),
    ("AUTHORISATION", "Authorisation", "Authorisation / access rules", "AU",
     "Who can view, create, edit or approve, by role or claim."),
    ("CONSTRAINT", "Constraint", "Constraint / referential rules", "CO",
     "Relationships and dependencies between entities."),
    ("DECISION", "Decision", "Decision / eligibility rules", "DE",
     "Conditional logic that determines an outcome or path."),
    ("NOTIFICATION", "Notification", "Notification / event-trigger rules", "NO",
     "What happens automatically when something occurs."),
    ("TEMPORAL", "Temporal", "Temporal / scheduling rules", "TE",
     "Deadlines, expiry, retention, reporting periods."),
    ("REPORTING", "Reporting", "Reporting / presentation rules", "RE",
     "What a report must contain and how data is grouped, filtered, formatted."),
    ("AUDIT", "Audit", "Audit / compliance rules", "AD",
     "What must be logged, retained or reported for regulatory or security reasons."),
]
CATEGORY_IDS = [c[0] for c in CATEGORIES]
CATEGORY_NO = {c[0]: i + 1 for i, c in enumerate(CATEGORIES)}
CATEGORY_SHORT = {c[0]: c[1] for c in CATEGORIES}
CATEGORY_NAME = {c[0]: c[2] for c in CATEGORIES}
CATEGORY_CODE = {c[0]: c[3] for c in CATEGORIES}
CATEGORY_HELP = {c[0]: c[4] for c in CATEGORIES}

LAYERS = ["UI", "BusinessLayer", "Database", "Config", "Other"]
STRENGTHS = ["Authoritative", "UiOnly", "DbOnly", "Partial"]
LEGACY_STATUSES = ["Same", "Differs", "MissingInNew", "NewOnly", "NotApplicable"]
LEVELS = ["High", "Medium", "Low"]
REVIEW_STATUSES = ["Unreviewed", "Approved", "ChangesRequested"]
LEDGER_KINDS = ["file", "class", "procedure", "page", "table"]
LEDGER_STATUSES = ["Examined", "Skipped", "NotApplicable", "Pending"]
PHASES = ["Intake", "Discovery", "Journeys", "Extraction", "Review", "Report", "Complete"]
NEEDS_INPUT = "[NEEDS INPUT"

HONEST_LIMITS = (
    "Static extraction cannot prove completeness. This report lists the business rules that were "
    "found in the code that was examined and cited. Absence of a rule is not proof that none exists. "
    "The controls are: the coverage ledger (what was examined versus what exists), independent "
    "reviewer sampling against the cited source, and confirmation by a subject-matter expert (SME). "
    "Never read this report as \"all rules found\". Unreviewed and unconfirmed rules are marked as such."
)

PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}$")
RULE_ID_RE = re.compile(r"^R-[A-Z0-9]{1,8}-\d{3,4}$")
JOURNEY_ID_RE = re.compile(r"^J-[A-Za-z0-9]{1,10}$")
STEP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,12}$")
LINES_RE = re.compile(r"^(\d+)(?:-(\d+))?$")


class BrError(Exception):
    """Raised for expected, user-correctable problems."""


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def repo_root():
    return Path(__file__).resolve().parents[4]


def analysis_root():
    override = os.environ.get("ANALYSIS_PROJECTS_ROOT")
    return Path(override) if override else repo_root() / "analysis-projects"


def read_json_file(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json_file(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as tmp:
            json.dump(data, tmp, indent=2, ensure_ascii=False)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def safe_slug(text, fallback="item"):
    return re.sub(r"[^A-Za-z0-9]+", "-", str(text or "")).strip("-").lower() or fallback


def split_csv(value):
    return [p.strip() for p in (value or "").split(",") if p.strip()]


class Project:
    def __init__(self, name, root=None):
        if not PROJECT_NAME_RE.match(name or ""):
            raise BrError("Invalid project name '%s'. Use letters, digits, '.', '_' or '-'." % name)
        self.name = name
        self.root = Path(root) if root else analysis_root()
        self.dir = self.root / name / "business-rules"
        self.context_path = self.dir / "br-context.json"
        self.journeys_path = self.dir / "br-journeys.json"
        self.rules_path = self.dir / "br-rules.json"
        self.ledger_path = self.dir / "br-ledger.json"
        self.questions_path = self.dir / "br-questions.json"
        self.changelog_path = self.dir / "br-changelog.json"
        self.reports_dir = self.dir / "reports"
        self.tmp_dir = self.dir / "tmp"
        self.workbook_path = self.dir / ("BusinessRules-%s.xlsx" % name)

    def exists(self):
        return self.context_path.exists()

    def require(self):
        if not self.exists():
            raise BrError("Project '%s' not found at %s. Run 'init' first." % (self.name, self.dir))

    def create(self, operator, extra_context=None):
        if self.exists():
            raise BrError("Project '%s' already exists at %s." % (self.name, self.dir))
        for folder in (self.dir, self.reports_dir, self.tmp_dir):
            folder.mkdir(parents=True, exist_ok=True)
        context = {
            "project": self.name,
            "operator": operator,
            "createdAt": now_iso(),
            "phase": "Intake",
            "targetCodebasePaths": [],
            "legacyCodebasePath": None,
            "documents": [],
            "journeysOfInterest": "discover",
            "stack": [],
            "modules": {},
            "coverageReviews": [],
            "reportVersion": 0,
            "notes": [],
        }
        context.update(extra_context or {})
        write_json_file(self.context_path, context)
        write_json_file(self.journeys_path, {"journeys": []})
        write_json_file(self.rules_path, {"rules": []})
        write_json_file(self.ledger_path, {"entries": []})
        write_json_file(self.questions_path, {"questions": []})
        write_json_file(self.changelog_path, {"entries": []})

    def context(self):
        return read_json_file(self.context_path, {})

    def save_context(self, context):
        write_json_file(self.context_path, context)

    def journeys(self):
        return read_json_file(self.journeys_path, {"journeys": []})["journeys"]

    def save_journeys(self, journeys):
        write_json_file(self.journeys_path, {"journeys": journeys})

    def rules(self):
        return read_json_file(self.rules_path, {"rules": []})["rules"]

    def save_rules(self, rules):
        write_json_file(self.rules_path, {"rules": rules})

    def ledger(self):
        return read_json_file(self.ledger_path, {"entries": []})["entries"]

    def save_ledger(self, entries):
        write_json_file(self.ledger_path, {"entries": entries})

    def questions(self):
        return read_json_file(self.questions_path, {"questions": []})["questions"]

    def save_questions(self, questions):
        write_json_file(self.questions_path, {"questions": questions})

    def changelog(self):
        return read_json_file(self.changelog_path, {"entries": []})["entries"]

    def log_change(self, by, action, target, detail=""):
        entries = self.changelog()
        entries.append({"at": now_iso(), "by": by, "action": action, "target": target, "detail": detail})
        write_json_file(self.changelog_path, {"entries": entries})

    def resolve_operator(self, by):
        operator = by or self.context().get("operator")
        if not operator:
            raise BrError("Operator name required: pass --by <name>.")
        return operator

    def load_all(self):
        return {
            "context": self.context(), "journeys": self.journeys(), "rules": self.rules(),
            "ledger": self.ledger(), "questions": self.questions(), "changelog": self.changelog(),
        }


# ---------------------------------------------------------------- rule helpers

def active_rules(rules):
    return [r for r in rules if r.get("status", "Active") != "Retired"]


def active_journeys(journeys):
    return [j for j in journeys if j.get("status", "Active") != "Retired"]


def norm_lines(value):
    """Normalise a line range to '12' or '12-20'; return None when it cannot be understood."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) in (1, 2) and all(isinstance(v, int) for v in value):
        value = "-".join(str(v) for v in value)
    text = re.sub(r"[Ll]", "", str(value)).replace("\u2013", "-").replace(" ", "").replace("..", "-")
    match = LINES_RE.match(text)
    if not match:
        return None
    start, end = int(match.group(1)), match.group(2)
    if start < 1 or (end is not None and int(end) < start):
        return None
    return text


def ref_text(source_ref):
    source_ref = source_ref or {}
    text = str(source_ref.get("path", ""))
    if source_ref.get("symbol"):
        text += "::" + str(source_ref["symbol"])
    if source_ref.get("lines"):
        text += ":" + str(source_ref["lines"])
    return text


def rule_strength(rule):
    """Overall strength derived from the enforcement entries."""
    strengths = [e.get("strength") for e in rule.get("enforcement", []) or []]
    if not strengths:
        return "Partial"
    if "Authoritative" in strengths:
        return "Authoritative"
    if all(s == "UiOnly" for s in strengths):
        return "UiOnly"
    if all(s == "DbOnly" for s in strengths):
        return "DbOnly"
    return "Partial"


def rule_layers(rule):
    layers = []
    for entry in rule.get("enforcement", []) or []:
        if entry.get("layer") and entry["layer"] not in layers:
            layers.append(entry["layer"])
    return layers


def review_status(rule):
    return (rule.get("review") or {}).get("status", "Unreviewed")


def confirmation_status(rule):
    confirmation = rule.get("humanConfirmation")
    if not confirmation:
        return "None"
    return confirmation.get("status", "Confirmed")


def module_code_for(name, existing):
    """Derive a short unique module code and avoid clashes with codes already in use."""
    words = re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|\d+", str(name))
    if len(words) > 1:
        code = "".join(w[0] for w in words).upper()[:6]
    else:
        code = re.sub(r"[^A-Za-z0-9]", "", str(name)).upper()[:4]
    code = code or "MOD"
    used = set(existing.values())
    candidate, n = code, 2
    while candidate in used:
        candidate = "%s%d" % (code[:6], n)
        n += 1
    return candidate


def ensure_module(context, name, code=None):
    modules = context.setdefault("modules", {})
    if name not in modules:
        if code and not re.match(r"^[A-Z0-9]{1,8}$", code):
            raise BrError("Module code '%s' must be 1-8 characters A-Z or 0-9." % code)
        if code and code in modules.values():
            raise BrError("Module code '%s' is already used by another module." % code)
        modules[name] = code or module_code_for(name, modules)
    return modules[name]


def next_rule_id(rules, code, extra_ids=()):
    pattern = re.compile(r"^R-%s-(\d+)$" % re.escape(code))
    numbers = [0]
    for rid in list(r["id"] for r in rules) + list(extra_ids):
        match = pattern.match(rid)
        if match:
            numbers.append(int(match.group(1)))
    return "R-%s-%03d" % (code, max(numbers) + 1)


def journey_slugs(journeys):
    slugs, used = {}, set()
    for journey in journeys:
        slug = safe_slug(journey.get("name"), "journey")
        if slug in used:
            slug = "%s-%s" % (slug, safe_slug(journey["id"]))
        used.add(slug)
        slugs[journey["id"]] = slug
    return slugs


def select_rules(rules, ids=None, module=None, journey=None, select_all=False, active_only=True):
    pool = active_rules(rules) if active_only else list(rules)
    if select_all:
        return pool
    if not (ids or module or journey):
        return []
    chosen = []
    for rule in pool:
        if ids and rule["id"] not in ids:
            continue
        if module and rule.get("module") != module:
            continue
        if journey and journey not in (rule.get("journeyIds") or []):
            continue
        chosen.append(rule)
    return chosen


# ---------------------------------------------------------------- statistics

def _pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def norm_path(path):
    return str(path or "").replace("\\", "/").strip().lower()


def module_names(data):
    """Modules with rules, journey steps or an explicit registration (ledger-only areas are not modules)."""
    names = []
    sources = (
        list(data["context"].get("modules", {}).keys()),
        [r.get("module") for r in active_rules(data["rules"])],
        [s.get("module") for j in active_journeys(data["journeys"]) for s in j.get("steps", [])],
    )
    for source in sources:
        for name in source:
            if name and name not in names:
                names.append(name)
    return names


def compute_stats(data):
    context, journeys = data["context"], active_journeys(data["journeys"])
    rules = active_rules(data["rules"])
    total = len(rules)
    by_cat = {c: 0 for c in CATEGORY_IDS}
    modules = module_names(data)
    matrix = {m: {c: 0 for c in CATEGORY_IDS} for m in modules}
    layers = {layer: 0 for layer in LAYERS}
    strengths = {s: 0 for s in STRENGTHS}
    confidence = {level: 0 for level in LEVELS}
    impact = {level: 0 for level in LEVELS}
    parity = {s: 0 for s in LEGACY_STATUSES}
    approved = changes = unreviewed = confirmed = disputed = 0
    hidden, ui_only, conflicts, differs = [], [], [], []
    for rule in rules:
        by_cat[rule["category"]] = by_cat.get(rule["category"], 0) + 1
        matrix.setdefault(rule["module"], {c: 0 for c in CATEGORY_IDS})
        matrix[rule["module"]][rule["category"]] += 1
        for layer in rule_layers(rule):
            layers[layer] = layers.get(layer, 0) + 1
        strength = rule_strength(rule)
        strengths[strength] += 1
        if strength == "DbOnly":
            hidden.append(rule)
        elif strength == "UiOnly":
            ui_only.append(rule)
        confidence[rule.get("confidence", "Medium")] = confidence.get(rule.get("confidence", "Medium"), 0) + 1
        impact[rule.get("impact", "Medium")] = impact.get(rule.get("impact", "Medium"), 0) + 1
        for conflict in rule.get("conflicts") or []:
            conflicts.append((rule, conflict))
        legacy_status = (rule.get("legacy") or {}).get("status", "NotApplicable")
        parity[legacy_status] = parity.get(legacy_status, 0) + 1
        if legacy_status in ("Differs", "MissingInNew", "NewOnly"):
            differs.append(rule)
        status = review_status(rule)
        approved += status == "Approved"
        changes += status == "ChangesRequested"
        unreviewed += status == "Unreviewed"
        confirmation = confirmation_status(rule)
        confirmed += confirmation == "Confirmed"
        disputed += confirmation == "Disputed"
    ledger_counts = {s: 0 for s in LEDGER_STATUSES}
    for entry in data["ledger"]:
        key = entry.get("status", "Pending")
        ledger_counts[key] = ledger_counts.get(key, 0) + 1
    questions = []
    for question in data["questions"]:
        if question.get("status", "Open") == "Open":
            questions.append({"id": question["id"], "source": "Project", "module": question.get("module"),
                              "ruleId": question.get("ruleId"), "text": question["text"]})
    for rule in rules:
        for text in rule.get("openQuestions") or []:
            questions.append({"id": "-", "source": "Rule", "module": rule.get("module"),
                              "ruleId": rule["id"], "text": text})
    return {
        "journeys": len(journeys), "rules": total, "retired": len(data["rules"]) - total,
        "byCategory": by_cat, "modules": modules, "matrix": matrix,
        "layers": layers, "strengths": strengths, "confidence": confidence, "impact": impact,
        "parity": parity, "hasLegacy": bool(context.get("legacyCodebasePath")),
        "approved": approved, "changesRequested": changes, "unreviewed": unreviewed,
        "confirmed": confirmed, "disputed": disputed,
        "reviewedPct": _pct(approved, total), "confirmedPct": _pct(confirmed, total),
        "hidden": hidden, "uiOnly": ui_only, "conflicts": conflicts, "parityDiffs": differs,
        "ledger": ledger_counts, "ledgerTotal": len(data["ledger"]), "openQuestions": questions,
    }


def ledger_rule_counts(data):
    """Active rules citing each ledger entry, keyed by entry index (suffix match, case-insensitive)."""
    rule_paths = [norm_path((e.get("sourceRef") or {}).get("path"))
                  for r in active_rules(data["rules"]) for e in r.get("enforcement", []) or []]
    counts = {}
    for index, entry in enumerate(data["ledger"]):
        path = norm_path(entry.get("path"))
        counts[index] = sum(1 for p in rule_paths if p and path and (p.endswith(path) or path.endswith(p)))
    return counts


def step_gaps(journey, rules_by_id):
    """Steps with no active rule and no explicit 'no rules found' note."""
    gaps = []
    for step in journey.get("steps", []):
        has_rule = any(rules_by_id.get(rid, {}).get("status", "Active") != "Retired" for rid in step.get("ruleIds", []))
        if not has_rule and not step.get("noRulesNote"):
            gaps.append(step)
    return gaps
