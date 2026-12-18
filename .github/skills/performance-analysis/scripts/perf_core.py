"""Shared storage and domain helpers for the performance-analysis toolkit.

Canonical state is JSON, stored per project under <ANALYSIS_ROOT>/<project>/performance/.
The HTML, Markdown and Excel reports are generated views of that state.
ANALYSIS_ROOT is the environment variable ANALYSIS_PROJECTS_ROOT, or <repo>/analysis-projects.
"""
import datetime
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

IMPACT_LEVELS = ["High", "Medium", "Low"]
CONFIDENCE_LEVELS = ["Confirmed-in-code", "Suspected-needs-measurement", "Measured"]
EFFORTS = ["S", "M", "L"]
CATEGORIES = ["DataAccess", "Query", "Index", "Algorithm", "Concurrency", "Caching", "Memory", "IO",
              "Network", "Frontend", "Configuration", "Architecture"]
STATUSES = ["Active", "Retired", "Fixed"]
REVIEW_STATUSES = ["Approved", "ChangesRequested"]
LAYERS = ["UI", "Route", "Controller", "Service", "DataAccess", "Database", "External", "Frontend",
          "Configuration", "Other"]
PHASES = ["Intake", "StackDetection", "CallPath", "Analysis", "Review", "Report", "Done"]
EVIDENCE_TYPES = ["QueryPlan", "IOStatistics", "SlowQueryLog", "ApplicationLog", "Trace", "AppInsights",
                  "Profiler", "LoadTest", "DDL", "Other"]
STACK_CONFIDENCE = ["Detected", "Assumed", "Unknown"]
GENERAL_JOURNEY = "General scan"
NEEDS_INPUT = "[NEEDS INPUT"

IMPACT_WEIGHT = {"High": 3, "Medium": 2, "Low": 1}
EFFORT_WEIGHT = {"S": 1, "M": 2, "L": 4}
CONFIDENCE_WEIGHT = {"Measured": 1.0, "Confirmed-in-code": 0.8, "Suspected-needs-measurement": 0.5}
CONFIDENCE_RANK = {"Measured": 0, "Confirmed-in-code": 1, "Suspected-needs-measurement": 2}

PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}$")
HOP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,30}$")
FINDING_ID_RE = re.compile(r"^F-\d{3,4}$")
LINES_RE = re.compile(r"^L?\d+(\s*[-\u2013]\s*L?\d+)?$")

_SECRET_WORDS = r"(?:password|passwd|pwd|secret|api[_ -]?key|account[_ -]?key|sharedaccesskey|client[_ -]?secret)"
SECRET_PATTERNS = [
    (re.compile(r"\b(?:server|data\s+source|host)\s*=\s*[^;\n]+;[^\n]*\b(?:database|initial\s+catalog|user\s*id|"
                r"uid|password|pwd|integrated\s+security|trusted_connection)\s*=", re.IGNORECASE),
     "connection string"),
    (re.compile(r"\b" + _SECRET_WORDS + r"\w*\s*[:=]\s*[\"'][^\"'<*{$@]{3,}[\"']", re.IGNORECASE),
     "quoted secret value"),
    (re.compile(r"\b" + _SECRET_WORDS + r"\w*\s*[:=]\s*[^;\s\"'<*{$()@]{3,}\s*(?:;|$)",
                re.IGNORECASE | re.MULTILINE),
     "secret value"),
    (re.compile(r"\bbearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE), "bearer token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key id"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"//[^/\s:@]+:[^/\s@]+@[A-Za-z0-9.-]+"), "URL with embedded credentials"),
    (re.compile(r"[?&](?:sig|sv|token|access_token|password|pwd|key)=[A-Za-z0-9%+/=_\-]{8,}", re.IGNORECASE),
     "token in URL"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "JWT"),
]


class PerfError(Exception):
    """Raised for expected, user-correctable problems."""


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def today_iso():
    return datetime.date.today().isoformat()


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


def find_secret(text):
    """Return a short description of the first credential-like pattern in text, else None."""
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(text or ""):
            return label
    return None


def flatten_text(value):
    """All string leaves of a nested JSON value, joined by newlines."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(flatten_text(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return "\n".join(flatten_text(v) for v in value)
    return str(value)


class Project:
    def __init__(self, name, root=None):
        if not PROJECT_NAME_RE.match(name or ""):
            raise PerfError("Invalid project name '%s'. Use letters, digits, '.', '_' or '-'." % name)
        self.name = name
        self.root = Path(root) if root else analysis_root()
        self.dir = self.root / name / "performance"
        self.context_path = self.dir / "performance-context.json"
        self.callpaths_path = self.dir / "performance-callpaths.json"
        self.findings_path = self.dir / "performance-findings.json"
        self.measurements_path = self.dir / "performance-measurements.json"
        self.changelog_path = self.dir / "performance-changelog.json"
        self.workbook_path = self.dir / ("Performance-%s.xlsx" % name)
        self.reports_dir = self.dir / "reports"
        self.evidence_dir = self.dir / "evidence"
        self.history_dir = self.dir / "history"
        self.tmp_dir = self.dir / "tmp"

    def exists(self):
        return self.context_path.exists()

    def require(self):
        if not self.exists():
            raise PerfError("Project '%s' not found at %s. Run 'init' first." % (self.name, self.dir))

    def create(self, operator, extra_context=None):
        if self.exists():
            raise PerfError("Project '%s' already exists at %s." % (self.name, self.dir))
        for folder in (self.dir, self.reports_dir, self.evidence_dir, self.history_dir, self.tmp_dir):
            folder.mkdir(parents=True, exist_ok=True)
        context = {
            "project": self.name,
            "operator": operator,
            "createdAt": now_iso(),
            "phase": "Intake",
            "codebasePaths": [],
            "legacyCodebasePath": None,
            "scope": {"generalScan": False, "journeys": [], "description": ""},
            "symptoms": [],
            "dataVolumes": [],
            "environment": "",
            "stackDetected": [],
            "evidence": [],
            "notes": [],
        }
        context.update(extra_context or {})
        write_json_file(self.context_path, context)
        write_json_file(self.callpaths_path, {"callPaths": []})
        write_json_file(self.findings_path, {"findings": []})
        write_json_file(self.measurements_path, {"measurements": []})
        write_json_file(self.changelog_path, {"entries": []})

    def context(self):
        return read_json_file(self.context_path, {})

    def save_context(self, context):
        write_json_file(self.context_path, {k: v for k, v in context.items() if not k.startswith("_")})

    def runtime_context(self):
        """Context plus the project folder as an extra root so evidence paths resolve. Never saved."""
        context = self.context()
        context["_extraRoots"] = [str(self.dir)]
        return context

    def callpaths(self):
        return read_json_file(self.callpaths_path, {"callPaths": []})["callPaths"]

    def save_callpaths(self, callpaths):
        write_json_file(self.callpaths_path, {"callPaths": callpaths})

    def findings(self):
        return read_json_file(self.findings_path, {"findings": []})["findings"]

    def save_findings(self, findings):
        write_json_file(self.findings_path, {"findings": findings})

    def measurements(self):
        return read_json_file(self.measurements_path, {"measurements": []})["measurements"]

    def save_measurements(self, measurements):
        write_json_file(self.measurements_path, {"measurements": measurements})

    def changelog(self):
        return read_json_file(self.changelog_path, {"entries": []})["entries"]

    def log_change(self, by, action, target, detail=""):
        entries = self.changelog()
        entries.append({"at": now_iso(), "by": by, "action": action, "target": target, "detail": detail})
        write_json_file(self.changelog_path, {"entries": entries})

    def resolve_operator(self, by):
        operator = by or self.context().get("operator")
        if not operator:
            raise PerfError("Operator name required: pass --by <name>.")
        return operator

    def snapshot(self, label):
        """Copy the findings and measurements files to history/ before a mutation."""
        self.history_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        for path in (self.findings_path, self.measurements_path):
            if path.exists():
                shutil.copy2(path, self.history_dir / ("%s-%s-%s" % (stamp, label, path.name)))
        snaps = sorted(self.history_dir.glob("*.json"))
        for old in snaps[:-60]:
            old.unlink()

    def store_evidence(self, raw_path):
        """Copy an evidence file into the project evidence folder; return a project-relative path."""
        source = Path(raw_path)
        if not source.is_file():
            raise PerfError("Evidence file not found: %s" % raw_path)
        if source.stat().st_size > 20 * 1024 * 1024:
            raise PerfError("Evidence file larger than 20 MB: %s. Paste the relevant excerpt instead." % raw_path)
        text = source.read_text(encoding="utf-8-sig", errors="replace")
        secret = find_secret(text)
        if secret:
            raise PerfError("Evidence file '%s' contains a %s. Redact it and resubmit; the toolkit never stores "
                            "credentials." % (source.name, secret))
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        destination = self.evidence_dir / source.name
        if source.resolve() != destination.resolve():
            shutil.copy2(source, destination)
        return destination.relative_to(self.dir).as_posix()


# ---------------------------------------------------------------- domain helpers

def active_findings(findings):
    return [f for f in findings if f.get("status", "Active") == "Active"]


def priority_score(finding):
    """impact weight x (1 / effort weight) x confidence weight, rounded to 3 decimals."""
    impact = IMPACT_WEIGHT.get((finding.get("estimatedImpact") or {}).get("level"), 0)
    effort = EFFORT_WEIGHT.get(finding.get("effort"), 4)
    confidence = CONFIDENCE_WEIGHT.get(finding.get("confidence"), 0.5)
    return round(impact * (1.0 / effort) * confidence, 3)


def sort_key(finding):
    """Higher score first; ties broken by confidence, then impact, then id."""
    impact = IMPACT_WEIGHT.get((finding.get("estimatedImpact") or {}).get("level"), 0)
    return (-priority_score(finding), CONFIDENCE_RANK.get(finding.get("confidence"), 9), -impact,
            finding.get("id", ""))


def ranked(findings):
    return sorted(findings, key=sort_key)


def impact_level(finding):
    return (finding.get("estimatedImpact") or {}).get("level", "Low")


def next_finding_number(findings):
    numbers = [int(m.group(1)) for f in findings for m in [re.match(r"^F-(\d+)$", f.get("id", ""))] if m]
    return max(numbers, default=0) + 1


def all_hops(callpaths):
    """hop id -> (journey, hop) over every saved call path."""
    mapping = {}
    for path in callpaths:
        for hop in path.get("hops", []):
            mapping[hop["id"]] = (path["journey"], hop)
    return mapping


def measurements_for(measurements, finding_id):
    return [m for m in measurements if m.get("findingId") == finding_id]


def stack_status(context):
    """'Known' when at least one stack component was detected or assumed with a pack; else 'Unknown'."""
    for item in context.get("stackDetected", []) or []:
        if item.get("confidence") in ("Detected", "Assumed") and item.get("packs"):
            return "Known"
    return "Unknown"


def parse_lines(lines):
    """Return (start, end) ints from '12', 'L12-L40' or '12-40'; None if unparseable."""
    text = str(lines).replace("L", "").replace("\u2013", "-").replace(" ", "")
    match = re.match(r"^(\d+)(?:-(\d+))?$", text)
    if not match:
        return None
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else start
    return start, end


def resolve_source(context, raw_path):
    """Find a cited file on disk using the codebase and evidence paths recorded in the context."""
    candidate = Path(str(raw_path))
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    roots = [Path(p) for p in context.get("codebasePaths", []) or []]
    if context.get("legacyCodebasePath"):
        roots.append(Path(context["legacyCodebasePath"]))
    roots.extend(Path(p) for p in context.get("_extraRoots", []) or [])
    for root in roots:
        probe = root / candidate
        if probe.is_file():
            return probe
    return None


def missing_inputs(context, callpaths, findings):
    """Inputs that would sharpen the analysis and are not present. Returns [{item, why}]."""
    missing = []
    if not context.get("dataVolumes"):
        missing.append({"item": "Data volumes (row counts, concurrent users, payload sizes)",
                        "why": "Impact estimates cannot be tied to a trigger; every estimate says 'volume unknown'."})
    if not context.get("symptoms") and not (context.get("scope") or {}).get("generalScan"):
        missing.append({"item": "Symptoms (what is slow, for whom, when)",
                        "why": "Without a symptom the analysis cannot be prioritised towards the real complaint."})
    if stack_status(context) == "Unknown":
        missing.append({"item": "Technology stack",
                        "why": "No stack pack was loaded; generic patterns only, so findings carry lower confidence."})
    types = {e.get("type") for e in context.get("evidence", []) or []}
    if not types & {"QueryPlan", "IOStatistics", "SlowQueryLog", "ApplicationLog", "Trace", "AppInsights",
                    "Profiler", "LoadTest"}:
        missing.append({"item": "Runtime evidence (execution plans, IO statistics, slow-query output, traces, "
                                "App Insights, logs)",
                        "why": "Without it every finding is Confirmed-in-code or Suspected, never Measured."})
    if "DDL" not in types and any(f.get("category") in ("Index", "Query") for f in findings):
        missing.append({"item": "Index and table definitions (DDL) for the tables involved",
                        "why": "Index findings are derived from the DDL scripts in the codebase; supply the live "
                               "index list if it differs."})
    if not context.get("environment"):
        missing.append({"item": "Environment size (CPU, memory, database tier, instance count)",
                        "why": "Capacity-related findings (thread pool, memory, connection pool) cannot be sized."})
    if not callpaths and not (context.get("scope") or {}).get("generalScan"):
        missing.append({"item": "Journey call path", "why": "No call path saved yet for the named scope."})
    return missing


def is_quick_win(finding):
    return impact_level(finding) in ("High", "Medium") and finding.get("effort") == "S"


def summarise(findings):
    """Counts over the Active findings: by impact, confidence, category, effort, review state."""
    active = active_findings(findings)
    by_impact = {level: 0 for level in IMPACT_LEVELS}
    by_conf = {level: 0 for level in CONFIDENCE_LEVELS}
    by_effort = {level: 0 for level in EFFORTS}
    by_category = {}
    review = {"Approved": 0, "ChangesRequested": 0, "NotReviewed": 0}
    for finding in active:
        by_impact[impact_level(finding)] = by_impact.get(impact_level(finding), 0) + 1
        by_conf[finding.get("confidence")] = by_conf.get(finding.get("confidence"), 0) + 1
        by_effort[finding.get("effort")] = by_effort.get(finding.get("effort"), 0) + 1
        by_category[finding.get("category")] = by_category.get(finding.get("category"), 0) + 1
        state = (finding.get("review") or {}).get("status") or "NotReviewed"
        review[state] = review.get(state, 0) + 1
    total = len(active)
    return {
        "total": total,
        "byImpact": by_impact,
        "byConfidence": by_conf,
        "byEffort": by_effort,
        "byCategory": dict(sorted(by_category.items())),
        "review": review,
        "reviewedPct": round(100.0 * review["Approved"] / total, 1) if total else 0.0,
        "quickWins": sum(1 for f in active if is_quick_win(f)),
        "retired": sum(1 for f in findings if f.get("status") == "Retired"),
        "fixed": sum(1 for f in findings if f.get("status") == "Fixed"),
    }


def what_to_measure(findings):
    """Distinct howToConfirm items ordered by the best priority score of the findings they confirm."""
    groups = {}
    for finding in ranked(active_findings(findings)):
        if finding.get("confidence") == "Measured":
            continue
        text = re.sub(r"\s+", " ", str(finding.get("howToConfirm", ""))).strip()
        key = text.lower()
        group = groups.setdefault(key, {"howToConfirm": text, "findingIds": [], "topScore": 0.0})
        group["findingIds"].append(finding["id"])
        group["topScore"] = max(group["topScore"], priority_score(finding))
    return sorted(groups.values(), key=lambda g: (-g["topScore"], g["findingIds"][0]))


def improvement_pct(measurement):
    """Derived from developer-provided before/after values; None when either is missing or before is 0."""
    before, after = measurement.get("before"), measurement.get("after")
    if before in (None, "") or after in (None, "") or not before:
        return None
    return round(100.0 * (float(before) - float(after)) / float(before), 1)
