"""Shared storage and domain helpers for the UAT toolkit.

Canonical state is JSON, stored per project under <repo>/uat-projects/<project>/.
The Excel workbook and HTML reports are generated views of that state.
"""
import datetime
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

OUTCOMES = ["As Expected", "Issue", "Blocked", "Not Run", "Pending human confirmation"]
TYPES = ["Positive", "Negative", "Edge", "Role", "Validation", "Workflow", "Email", "Report", "CrossModule"]
PRIORITIES = ["High", "Medium", "Low"]
SEVERITIES = ["Blocker", "Major", "Minor", "Cosmetic"]
STEP_KINDS = ["navigate", "action", "verify", "human-confirm", "role-switch"]
XM_MODULE = "Cross-Module"
XM_CODE = "XM"
NEEDS_INPUT = "[NEEDS INPUT"

PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,60}$")


class UatError(Exception):
    """Raised for expected, user-correctable problems."""


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def repo_root():
    return Path(__file__).resolve().parents[4]


def projects_root():
    override = os.environ.get("UAT_PROJECTS_ROOT")
    return Path(override) if override else repo_root() / "uat-projects"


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


class Project:
    def __init__(self, name, root=None):
        if not PROJECT_NAME_RE.match(name or ""):
            raise UatError("Invalid project name '%s'. Use letters, digits, '.', '_' or '-'." % name)
        self.name = name
        self.root = Path(root) if root else projects_root()
        self.dir = self.root / name
        self.context_path = self.dir / "uat-context.json"
        self.model_path = self.dir / "application-model.json"
        self.plan_path = self.dir / "uat-plan.json"
        self.scenarios_path = self.dir / "uat-scenarios.json"
        self.runs_path = self.dir / "uat-runs.json"
        self.defects_path = self.dir / "uat-defects.json"
        self.changelog_path = self.dir / "uat-changelog.json"
        self.workbook_path = self.dir / ("UAT-%s.xlsx" % name)
        self.reports_dir = self.dir / "reports"
        self.evidence_dir = self.dir / "evidence"
        self.history_dir = self.dir / "history"

    def exists(self):
        return self.context_path.exists()

    def require(self):
        if not self.exists():
            raise UatError("Project '%s' not found at %s. Run 'init' first." % (self.name, self.dir))

    def create(self, operator, extra_context=None):
        if self.exists():
            raise UatError("Project '%s' already exists at %s." % (self.name, self.dir))
        for folder in (self.dir, self.reports_dir, self.evidence_dir, self.history_dir, self.dir / "tmp"):
            folder.mkdir(parents=True, exist_ok=True)
        context = {
            "project": self.name,
            "operator": operator,
            "createdAt": now_iso(),
            "phase": "Intake",
            "targetCodebasePath": None,
            "legacyCodebasePath": None,
            "documents": [],
            "notes": [],
        }
        context.update(extra_context or {})
        write_json_file(self.context_path, context)
        write_json_file(self.scenarios_path, {"scenarios": []})
        write_json_file(self.runs_path, {"runs": []})
        write_json_file(self.defects_path, {"defects": []})
        write_json_file(self.changelog_path, {"entries": []})
        write_json_file(self.plan_path, {
            "modules": [], "accounts": [], "requirements": [], "flow": [],
            "entryCriteria": [], "exitCriteria": {}, "openQuestions": [], "approval": None,
        })

    def context(self):
        return read_json_file(self.context_path, {})

    def plan(self):
        return read_json_file(self.plan_path, {})

    def scenarios(self):
        return read_json_file(self.scenarios_path, {"scenarios": []})["scenarios"]

    def save_scenarios(self, scenarios):
        write_json_file(self.scenarios_path, {"scenarios": scenarios})

    def runs(self):
        return read_json_file(self.runs_path, {"runs": []})["runs"]

    def save_runs(self, runs):
        write_json_file(self.runs_path, {"runs": runs})

    def defects(self):
        return read_json_file(self.defects_path, {"defects": []})["defects"]

    def save_defects(self, defects):
        write_json_file(self.defects_path, {"defects": defects})

    def changelog(self):
        return read_json_file(self.changelog_path, {"entries": []})["entries"]

    def log_change(self, by, action, target, detail=""):
        entries = self.changelog()
        entries.append({"at": now_iso(), "by": by, "action": action, "target": target, "detail": detail})
        write_json_file(self.changelog_path, {"entries": entries})

    def resolve_operator(self, by):
        operator = by or self.context().get("operator")
        if not operator:
            raise UatError("Operator name required: pass --by <name>.")
        return operator

    def run_dir_name(self, run_no):
        return "run-%03d" % run_no


def find_run(runs, run_no):
    for run in runs:
        if run["runNo"] == run_no:
            return run
    raise UatError("Run %s not found." % run_no)


def latest_run_no(runs):
    return max((r["runNo"] for r in runs), default=0)


def effective_results(runs, upto=None):
    """Latest recorded result per scenario across runs (carry-forward), as of run 'upto'."""
    effective = {}
    for run in sorted(runs, key=lambda r: r["runNo"]):
        if upto is not None and run["runNo"] > upto:
            continue
        for result in run.get("results", []):
            merged = dict(result)
            merged["runNo"] = run["runNo"]
            merged["environmentUrl"] = run.get("environmentUrl")
            merged["buildVersion"] = run.get("buildVersion")
            merged["executedBy"] = run.get("executedBy")
            effective[result["scenarioId"]] = merged
    return effective


def active_scenarios(scenarios):
    return [s for s in scenarios if s.get("status", "Active") != "Retired"]


def outcome_of(scenario_id, effective):
    result = effective.get(scenario_id)
    return result["outcome"] if result else "Not Run"


def blank_counts():
    counts = {o: 0 for o in OUTCOMES}
    counts["total"] = 0
    return counts


def summarise(scenarios, effective):
    """Counts overall, by module and by type using carry-forward results."""
    overall, by_module, by_type = blank_counts(), {}, {}
    for scenario in active_scenarios(scenarios):
        outcome = outcome_of(scenario["id"], effective)
        for bucket in (overall, by_module.setdefault(scenario["module"], blank_counts()),
                       by_type.setdefault(scenario["type"], blank_counts())):
            bucket[outcome] += 1
            bucket["total"] += 1
    return {"overall": overall, "byModule": by_module, "byType": by_type}


def pass_rate(counts):
    """Percentage of ALL active scenarios that are As Expected (unrun scenarios count against)."""
    if counts["total"] == 0:
        return 0.0
    return round(100.0 * counts["As Expected"] / counts["total"], 1)


def requirement_coverage(plan, scenarios):
    """Map requirement id -> list of active scenario ids covering it."""
    coverage = {req["id"]: [] for req in plan.get("requirements", [])}
    for scenario in active_scenarios(scenarios):
        for req_id in scenario.get("covers", []) or []:
            if req_id in coverage:
                coverage[req_id].append(scenario["id"])
    return coverage


def account_for_role(plan, role):
    return [a["alias"] for a in plan.get("accounts", []) if a.get("role") == role]


def scenario_accounts(plan, scenario):
    """Role -> account alias text for a scenario (explicit override first, plan matrix second)."""
    explicit = scenario.get("accounts") or {}
    mapping = {}
    for role in scenario.get("roles", []):
        mapping[role] = explicit.get(role) or ", ".join(account_for_role(plan, role)) or "[NEEDS INPUT: account alias]"
    return mapping


def module_order(plan):
    names = [m["name"] for m in plan.get("modules", [])]
    flow = plan.get("flow", [])
    return [n for n in flow if n in names] + [n for n in names if n not in flow]


def order_scope(plan, scenarios_by_id, ids):
    """Smoke first, module flow order, cross-module last, then by id."""
    order = {name: i for i, name in enumerate(module_order(plan))}

    def key(scenario_id):
        s = scenarios_by_id[scenario_id]
        is_xm = 1 if s["module"] == XM_MODULE else 0
        return (is_xm, 0 if s.get("smoke") else 1, order.get(s["module"], 999), scenario_id)

    return sorted(ids, key=key)


def safe_slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "module"


def copy_evidence(project, run_no, scenario_id, paths):
    """Copy evidence files into the project evidence folder; return project-relative paths."""
    stored = []
    target_dir = project.evidence_dir / project.run_dir_name(run_no) / scenario_id
    for raw in paths or []:
        source = Path(raw)
        if source.is_file():
            target_dir.mkdir(parents=True, exist_ok=True)
            destination = target_dir / source.name
            if source.resolve() != destination.resolve():
                shutil.copy2(source, destination)
            stored.append(destination.relative_to(project.dir).as_posix())
        else:
            stored.append(str(raw))
    return stored
