#!/usr/bin/env python
"""Deterministic delivery helpers for the dotnet-code-refactor v2 agent.

Commands: conventions, preflight, branch-name, check-commit, check-author, labels, pr-body,
commit, push, pr-create. Standard library only. Exit code 2 means a rule was violated.

Safe by default: commit is local; push and pr-create only run with --execute and
--confirmed-by <human name>; PRs are always created as drafts; protected branches are refused.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gitutil import (PROTECTED_BRANCHES, GateError, changed_files, current_branch, detect_base,  # noqa: E402
                     git, glob_to_regex, match_any, run)

BRANCH_TYPES = {"feature": "feature", "bugfix": "bugfix", "hotfix": "hotfix", "chore": "chore",
                "docs": "docs", "refactor": "chore"}
BRANCH_RE = re.compile(r"^(feature|bugfix|hotfix|chore|docs)/[a-z0-9][a-z0-9._-]{2,60}$")
BUMP_FOR_TYPE = {"bugfix": "patch", "hotfix": "patch", "feature": "minor", "chore": "patch", "refactor": "patch",
                 "breaking": "major"}
GENERIC_SUBJECTS = {"update", "updates", "fix", "fixes", "changes", "wip", "misc", "stuff", "update code",
                    "fix bug", "fix bugs", "minor changes", "code changes", "refactor", "cleanup"}
NOT_VERBS_ENDING_S = {"access", "address", "bypass", "process", "pass", "focus", "bias", "alias", "canvas",
                      "status", "bonus", "class", "success", "business", "compress", "express", "press",
                      "assess", "progress", "dismiss", "discuss", "stress", "cross", "toss", "miss", "kiss"}
VERBS_ENDING_ED_OR_ING = {"embed", "need", "speed", "feed", "proceed", "succeed", "exceed", "seed", "shed",
                          "bleed", "breed", "bring", "string", "swing", "spring", "ring", "sing", "wing"}
AI_TRAILER_RE = re.compile(r"co-authored-by|generated (with|by)|copilot|chatgpt|claude|signed-off-by:.*bot", re.IGNORECASE)
ATTESTATION_RE = re.compile(r"self-?review|reviewed (my|the) (own )?(diff|code)|i have (read|reviewed|checked)", re.IGNORECASE)


def out(text=""):
    print(text)


def state_dir(repo):
    git_dir = git(repo, "rev-parse", "--git-dir").strip()
    path = Path(git_dir) if Path(git_dir).is_absolute() else Path(repo) / git_dir
    path = path / "agent-delivery"
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ branch, commit, author

def make_branch_name(change_type, summary, ticket=None):
    if change_type not in BRANCH_TYPES:
        raise GateError("Unknown change type '%s'. Use: %s." % (change_type, ", ".join(sorted(BRANCH_TYPES))))
    slug = re.sub(r"[^a-z0-9]+", "-", summary.lower()).strip("-")
    words = [w for w in slug.split("-") if w][:7]
    slug = "-".join(words)[:48].strip("-")
    if ticket:
        slug = "%s-%s" % (re.sub(r"[^a-z0-9]+", "", ticket.lower()), slug)
    name = "%s/%s" % (BRANCH_TYPES[change_type], slug)
    if not BRANCH_RE.match(name):
        raise GateError("Could not build a valid branch name from '%s'." % summary)
    return name


def check_commit_message(message):
    errors, warnings = [], []
    lines = message.replace("\r\n", "\n").split("\n")
    subject = lines[0].strip() if lines else ""
    if not subject:
        return ["Empty subject."], warnings
    if len(subject) > 72:
        errors.append("Subject is %d characters; keep it to 72 or fewer." % len(subject))
    if subject.endswith("."):
        errors.append("Subject must not end with a full stop.")
    first = re.split(r"\s+", subject)[0]
    lower = first.lower().rstrip(":")
    if re.match(r"^(feat|fix|chore|docs|refactor|test|perf|build|ci)(\([^)]*\))?!?:", subject, re.IGNORECASE):
        warnings.append("Conventional-commit prefix found; repo history uses plain imperative subjects.")
        remainder = re.sub(r"^[^:]+:\s*", "", subject)
        first = remainder.split()[0] if remainder.split() else ""
        lower = first.lower()
    if not first[:1].isupper():
        errors.append("Subject must start with a capital letter.")
    is_past_or_gerund = lower.endswith(("ed", "ing")) and lower not in VERBS_ENDING_ED_OR_ING
    is_third_person = lower.endswith("s") and not lower.endswith("ss") and lower not in NOT_VERBS_ENDING_S and len(lower) > 3
    if is_past_or_gerund or is_third_person:
        errors.append("Subject must be imperative ('Add', 'Fix', 'Remove'), not '%s'." % first)
    if lower in GENERIC_SUBJECTS or len(subject.split()) < 3:
        errors.append("Subject is too generic; say what changed and where (at least three words).")
    if len(lines) > 1 and lines[1].strip():
        errors.append("Leave a blank line between subject and body.")
    for number, line in enumerate(lines[2:], start=3):
        if len(line) > 100 and not line.startswith(("http", "    ")):
            warnings.append("Body line %d is longer than 100 characters." % number)
    if AI_TRAILER_RE.search(message):
        errors.append("Message mentions Co-authored-by/Copilot/AI generation. No AI trailers or attributions in commits.")
    return errors, warnings


def check_author(repo):
    errors = []
    name = git(repo, "config", "user.name", check=False).strip()
    email = git(repo, "config", "user.email", check=False).strip()
    if not name or not email:
        errors.append("git user.name/user.email are not configured. Ask the human to configure them; never invent an identity.")
    if re.search(r"copilot|\[bot\]|github-actions|noreply@anthropic|openai", "%s %s" % (name, email), re.IGNORECASE):
        errors.append("Commit identity '%s <%s>' looks like an AI/bot. Commits must carry the human's identity." % (name, email))
    return errors, {"name": name, "email": email}


# ------------------------------------------------------------------ labels

def parse_path_filters(repo):
    """Parse dorny/paths-filter 'filters: |' blocks from workflows: {component: [globs]}."""
    filters = {}
    workflows = Path(repo) / ".github" / "workflows"
    if not workflows.exists():
        return filters
    for workflow in sorted(list(workflows.glob("*.yml")) + list(workflows.glob("*.yaml"))):
        lines = workflow.read_text(encoding="utf-8", errors="replace").splitlines()
        if not any("paths-filter" in l for l in lines):
            continue
        for index, line in enumerate(lines):
            if re.match(r"^\s*filters:\s*\|\s*$", line):
                base_indent = len(line) - len(line.lstrip())
                current = None
                for sub in lines[index + 1:]:
                    if not sub.strip():
                        continue
                    if len(sub) - len(sub.lstrip()) <= base_indent:
                        break
                    text = sub.strip()
                    if text.endswith(":") and not text.startswith("-"):
                        current = text[:-1].strip("'\"")
                        filters.setdefault(current, [])
                    elif text.startswith("-") and current:
                        filters[current].append(text[1:].strip().strip("'\""))
    return filters


def load_label_names(repo, labels_file=None):
    if labels_file:
        data = json.loads(Path(labels_file).read_text(encoding="utf-8-sig"))
        return [d["name"] if isinstance(d, dict) else d for d in data]
    proc = run(["gh", "label", "list", "--json", "name", "--limit", "300"], repo)
    if proc.returncode != 0:
        return None
    return [d["name"] for d in json.loads(proc.stdout or "[]")]


def derive_labels(repo, files, bump, label_names):
    """Return dict: components touched, labels to apply, warnings, decisions needed."""
    filters = parse_path_filters(repo)
    result = {"components": {}, "labels": [], "warnings": [], "needsHumanDecision": []}
    if not filters:
        generic = [l for l in (label_names or []) if re.match(r"^release:(patch|minor|major)$", l)]
        if generic:
            if bump:
                result["labels"] = ["release:%s" % bump]
            else:
                result["needsHumanDecision"].append("Release increment (patch/minor/major) not given.")
        else:
            result["warnings"].append("No path filters or release labels found; this repo may not use release labels.")
        return result
    for component, globs in filters.items():
        hit = [f for f in files if match_any(f, globs)]
        if hit:
            result["components"][component] = hit
    if not result["components"]:
        result["warnings"].append("No release component is affected by these files; no release label needed.")
        return result
    for component in sorted(result["components"]):
        level = (bump or {}).get(component) if isinstance(bump, dict) else bump
        if not level:
            result["needsHumanDecision"].append("Release increment for component '%s' not given." % component)
            continue
        label = "release:%s:%s" % (component, level)
        if label_names is not None and label not in label_names:
            result["warnings"].append("Label '%s' does not exist in the repo. Do not invent labels; ask the human." % label)
            result["needsHumanDecision"].append("Label '%s' missing." % label)
            continue
        result["labels"].append(label)
    return result


def parse_bump(value, components=None):
    if not value:
        return None
    if "=" in value:
        return dict(part.split("=", 1) for part in value.split(",") if "=" in part)
    if value not in ("patch", "minor", "major"):
        raise GateError("--bump must be patch, minor, major or component=level pairs.")
    return value


# ------------------------------------------------------------------ PR body

def fill_template(template, data):
    warnings = []
    parts = re.split(r"(?m)^(## .+)$", template)
    preamble, sections = parts[0], list(zip(parts[1::2], parts[2::2]))
    ticked = [t.lower() for t in data.get("ticked", [])]
    attested = [t.lower() for t in data.get("humanAttested", [])]
    built = [preamble.rstrip("\n")] if preamble.strip() else []
    for heading, body in sections:
        key = heading[3:].strip().lower()
        content = body.strip("\n")
        if "description" in key:
            text = (data.get("description") or "").strip()
            if not text:
                warnings.append("Description is empty.")
            content = text or "_No description provided._"
        elif "ticket" in key or "issue" in key:
            tickets = data.get("tickets") or []
            if tickets:
                content = "\n".join("Closes #%s" % t.lstrip("#") if re.match(r"^#?\d+$", t) else t for t in tickets)
            else:
                content = ("Closes #\n\n_No ticket provided. The human must link the ticket before marking this PR ready "
                           "for review._")
                warnings.append("No ticket supplied; do not invent one.")
        elif "tested" in key or "testing" in key:
            text = (data.get("testing") or "").strip()
            if not text:
                warnings.append("Testing section is empty.")
            content = text or "_Not described._"
        elif "type of change" in key or "checklist" in key:
            new_lines = []
            for line in content.splitlines():
                match = re.match(r"^(\s*)- \[[ xX]\]\s*(.*)$", line)
                if not match:
                    new_lines.append(line)
                    continue
                label = match.group(2)
                lowered = label.lower()
                if "type of change" in key:
                    chosen = lowered in {x.lower() for x in data.get("typeOfChange", [])}
                elif ATTESTATION_RE.search(label):
                    chosen = any(t in lowered for t in attested)
                else:
                    chosen = any(t in lowered for t in ticked)
                new_lines.append("%s- [%s] %s" % (match.group(1), "x" if chosen else " ", label))
            content = "\n".join(new_lines)
        else:
            warnings.append("Template section '%s' has no mapped data; left unchanged." % heading[3:].strip())
        built.append("%s\n\n%s" % (heading, content))
    ai = data.get("aiDisclosure") or {}
    reviewer = ai.get("reviewer") or "_to be completed by the human reviewer_"
    if not ai.get("reviewer"):
        warnings.append("Human reviewer name not supplied (Defra AI Toolkit requires it in the PR description).")
    built.append("## AI assistance\n\nThis change was prepared with AI assistance (%s). It was checked by the quality, security "
                 "and performance gates below, but it has not been human-reviewed until the reviewer confirms.\n\n"
                 "Human reviewer: %s" % (ai.get("tool", "GitHub Copilot - dotnet-code-refactor-agent v2"), reviewer))
    for title, key in (("Quality gate results", "qualityGate"), ("Security review", "securitySummary"),
                       ("Performance considerations", "performanceNotes"), ("Release label rationale", "releaseRationale")):
        value = data.get(key)
        if value:
            built.append("## %s\n\n%s" % (title, value.strip() if isinstance(value, str) else json.dumps(value, indent=2)))
        else:
            warnings.append("No content for '%s'." % title)
    return "\n\n".join(built).rstrip() + "\n", warnings


# ------------------------------------------------------------------ gate evidence

def staged_hash(repo):
    return hashlib.sha256(git(repo, "diff", "--cached", "--binary", check=False).encode("utf-8", "replace")).hexdigest()


def require_gate(repo, require_commit=False):
    gate = read_json(state_dir(repo) / "gate-result.json")
    if not gate:
        raise GateError("No quality-gate result found. Run quality_gate.py run first.")
    if gate.get("status") != "passed":
        raise GateError("Quality gate status is '%s'. Fix the failures and rerun the gate." % gate.get("status"))
    if require_commit:
        head = git(repo, "rev-parse", "HEAD").strip()
        if gate.get("commit") != head:
            raise GateError("HEAD (%s) is not the commit the gate validated (%s). Rerun the gate and commit again." %
                            (head[:8], (gate.get("commit") or "none")[:8]))
    return gate


# ------------------------------------------------------------------ commands

def cmd_conventions(args):
    repo = Path(args.repo)
    info = {"branch": current_branch(repo), "base": detect_base(repo)}
    for candidate in (".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md", "pull_request_template.md"):
        if (repo / candidate).exists():
            info["prTemplate"] = candidate
            break
    filters = parse_path_filters(repo)
    info["releaseComponents"] = {k: len(v) for k, v in filters.items()}
    labels = load_label_names(repo, args.labels_file)
    info["releaseLabels"] = sorted(l for l in (labels or []) if l.startswith("release:")) if labels is not None else "gh unavailable"
    remote = git(repo, "branch", "-a", "--format=%(refname:short)", check=False).split()
    names = [b[len("origin/"):] if b.startswith("origin/") else b for b in remote if b != "origin/HEAD" and b != "origin"]
    info["branchPrefixesSeen"] = sorted({b.split("/")[0] for b in names if "/" in b})[:12]
    info["husky"] = (repo / ".husky" / "task-runner.json").exists()
    info["sonarConfig"] = (repo / "SonarQube.Analysis.xml").exists()
    info["copilotInstructions"] = (repo / ".github" / "copilot-instructions.md").exists()
    out(json.dumps(info, indent=2))


def cmd_preflight(args):
    repo = Path(args.repo)
    problems = []
    branch = current_branch(repo)
    status = git(repo, "status", "--porcelain").strip()
    errors, identity = check_author(repo)
    problems += errors
    if args.expect_clean and status:
        problems.append("Working tree is not clean; stash or commit unrelated work first.")
    if args.for_commit and branch in PROTECTED_BRANCHES:
        problems.append("On protected branch '%s'. Create a branch first." % branch)
    if args.for_commit and branch != "HEAD" and not BRANCH_RE.match(branch):
        problems.append("Branch '%s' does not follow <feature|bugfix|hotfix|chore|docs>/<kebab-summary>." % branch)
    out(json.dumps({"branch": branch, "identity": identity, "dirty": bool(status), "problems": problems}, indent=2))
    return 2 if problems else 0


def cmd_branch_name(args):
    out(make_branch_name(args.type, args.summary, args.ticket))


def cmd_check_commit(args):
    message = Path(args.message_file).read_text(encoding="utf-8") if args.message_file else args.message
    errors, warnings = check_commit_message(message or "")
    for item in errors:
        out("ERROR   " + item)
    for item in warnings:
        out("WARNING " + item)
    out("OK: commit message passes." if not errors else "Summary: %d error(s)." % len(errors))
    return 2 if errors else 0


def cmd_check_author(args):
    errors, identity = check_author(args.repo)
    out(json.dumps({"identity": identity, "errors": errors}, indent=2))
    return 2 if errors else 0


def cmd_labels(args):
    repo = Path(args.repo)
    base = args.base or detect_base(repo)
    files = [l.strip() for l in Path(args.files_from).read_text(encoding="utf-8").splitlines() if l.strip()] \
        if args.files_from else changed_files(repo, base)
    bump = parse_bump(args.bump)
    if not bump and args.type:
        bump = BUMP_FOR_TYPE.get(args.type)
    result = derive_labels(repo, files, bump, load_label_names(repo, args.labels_file))
    result["base"] = base
    result["filesConsidered"] = len(files)
    out(json.dumps(result, indent=2))
    return 2 if result["needsHumanDecision"] else 0


def cmd_pr_body(args):
    repo = Path(args.repo)
    template_path = Path(args.template) if args.template else None
    if not template_path:
        for candidate in (".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md"):
            if (repo / candidate).exists():
                template_path = repo / candidate
                break
    if not template_path or not template_path.exists():
        raise GateError("No PR template found; pass --template. Do not invent a template.")
    data = read_json(args.data, {})
    gate = read_json(state_dir(repo) / "gate-result.json")
    if gate and not data.get("qualityGate"):
        data["qualityGate"] = gate.get("summaryMarkdown", "")
    body, warnings = fill_template(template_path.read_text(encoding="utf-8"), data)
    Path(args.out).write_text(body, encoding="utf-8")
    for item in warnings:
        out("WARNING " + item)
    out("PR body written to %s" % args.out)


def cmd_commit(args):
    repo = Path(args.repo)
    message = Path(args.message_file).read_text(encoding="utf-8")
    errors, _ = check_commit_message(message)
    author_errors, identity = check_author(repo)
    branch = current_branch(repo)
    if branch in PROTECTED_BRANCHES:
        errors.append("Refusing to commit on protected branch '%s'." % branch)
    if not BRANCH_RE.match(branch):
        errors.append("Branch '%s' does not follow the naming convention." % branch)
    errors += author_errors
    if run(["git", "diff", "--quiet"], repo).returncode != 0:
        errors.append("Unstaged changes exist; stage exactly what you validated (git add <paths>) so the gate matches the commit.")
    if git(repo, "ls-files", "--others", "--exclude-standard", check=False).strip():
        errors.append("Untracked files exist; stage or ignore them so the gate matches the commit.")
    if not git(repo, "diff", "--cached", "--name-only", check=False).strip():
        errors.append("Nothing is staged.")
    gate = read_json(state_dir(repo) / "gate-result.json")
    if not gate or gate.get("status") != "passed":
        errors.append("Quality gate has not passed. Run quality_gate.py run and fix failures first (hooks are skipped with -n, so the gate is the control).")
    elif gate.get("stagedHash") != staged_hash(repo):
        errors.append("Staged changes differ from what the gate validated. Rerun the gate.")
    if errors:
        for item in errors:
            out("ERROR   " + item)
        return 2
    if args.dry_run:
        out("DRY RUN: would run: git commit -n -F %s  (author %s <%s>)" % (args.message_file, identity["name"], identity["email"]))
        return 0
    git(repo, "commit", "-n", "-F", str(args.message_file))
    sha = git(repo, "rev-parse", "HEAD").strip()
    gate["commit"] = sha
    write_json(state_dir(repo) / "gate-result.json", gate)
    out("Committed %s on %s (hooks skipped with -n; gate evidence verified)." % (sha[:8], branch))
    return 0


def cmd_push(args):
    repo = Path(args.repo)
    branch = current_branch(repo)
    if branch in PROTECTED_BRANCHES:
        raise GateError("Refusing to push protected branch '%s'." % branch)
    require_gate(repo, require_commit=True)
    command = ["git", "push", "-u", "origin", branch]
    if not (args.execute and args.confirmed_by):
        out("DRY RUN (needs --execute and --confirmed-by <human>): " + " ".join(command))
        return 0
    git(repo, *command[1:])
    out("Pushed %s (confirmed by %s)." % (branch, args.confirmed_by))
    return 0


def cmd_pr_create(args):
    repo = Path(args.repo)
    branch = current_branch(repo)
    if branch in PROTECTED_BRANCHES:
        raise GateError("Refusing to open a PR from protected branch '%s'." % branch)
    gate = require_gate(repo, require_commit=True)
    body_file = Path(args.body_file)
    if not body_file.exists() or not body_file.read_text(encoding="utf-8").strip():
        raise GateError("PR body file is missing or empty.")
    base = args.base or (detect_base(repo) or "main").replace("origin/", "")
    labels = [l for l in (args.labels or "").split(",") if l]
    label_names = load_label_names(repo, args.labels_file)
    problems = []
    if label_names is not None:
        for label in labels:
            if label not in label_names:
                problems.append("Label '%s' does not exist in the repo." % label)
    expected = derive_labels(repo, changed_files(repo, "origin/%s" % base if detect_base(repo) and detect_base(repo).startswith("origin/") else base),
                             parse_bump(args.bump) or BUMP_FOR_TYPE.get(args.type or ""), label_names)
    release_applied = sorted(l for l in labels if l.startswith("release:"))
    if sorted(expected["labels"]) != release_applied and not expected["needsHumanDecision"]:
        problems.append("Release labels %s do not match the repo contract %s." % (release_applied, sorted(expected["labels"])))
    if any(re.match(r"^release:(patch|minor|major)$", l) for l in labels) and parse_path_filters(repo):
        problems.append("Generic release labels are not allowed in this repo; use release:<component>:<level>.")
    if problems:
        for item in problems:
            out("ERROR   " + item)
        return 2
    command = ["gh", "pr", "create", "--draft", "--base", base, "--head", branch, "--title", args.title,
               "--body-file", str(body_file)]
    for label in labels:
        command += ["--label", label]
    artifact = {"draft": True, "base": base, "head": branch, "title": args.title, "labels": labels,
                "bodyFile": str(body_file), "gateCommit": gate.get("commit"), "executed": False,
                "confirmedBy": args.confirmed_by}
    if not (args.execute and args.confirmed_by):
        write_json(state_dir(repo) / "pr-artifact.json", artifact)
        out("DRY RUN (needs --execute and --confirmed-by <human>): " + " ".join(command))
        return 0
    proc = run(command, repo)
    if proc.returncode != 0:
        raise GateError("gh pr create failed: %s" % (proc.stderr or proc.stdout).strip()[:400])
    artifact["executed"] = True
    artifact["url"] = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    write_json(state_dir(repo) / "pr-artifact.json", artifact)
    out("Draft PR created: %s" % artifact["url"])
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Delivery helpers")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--repo", default=".")
        p.set_defaults(func=func)
        return p

    p = add("conventions", cmd_conventions, "Detect the repo's PR template, labels, branch prefixes, hooks")
    p.add_argument("--labels-file")
    p = add("preflight", cmd_preflight, "Check identity, branch and tree state")
    p.add_argument("--for-commit", action="store_true")
    p.add_argument("--expect-clean", action="store_true")
    p = add("branch-name", cmd_branch_name, "Build a valid branch name")
    p.add_argument("--type", required=True)
    p.add_argument("--summary", required=True)
    p.add_argument("--ticket")
    p = add("check-commit", cmd_check_commit, "Validate a commit message")
    p.add_argument("--message")
    p.add_argument("--message-file")
    add("check-author", cmd_check_author, "Check the git identity is the human's")
    p = add("labels", cmd_labels, "Derive release labels from changed paths and the repo's path filters")
    p.add_argument("--base")
    p.add_argument("--type", help="bugfix|feature|breaking|chore|refactor|hotfix")
    p.add_argument("--bump", help="patch|minor|major or component=level,component=level")
    p.add_argument("--labels-file")
    p.add_argument("--files-from")
    p = add("pr-body", cmd_pr_body, "Fill the PR template from a data JSON")
    p.add_argument("--template")
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p = add("commit", cmd_commit, "Commit with -n after verifying the quality-gate evidence")
    p.add_argument("--message-file", required=True)
    p.add_argument("--dry-run", action="store_true")
    p = add("push", cmd_push, "Push the branch (needs --execute and --confirmed-by)")
    p.add_argument("--execute", action="store_true")
    p.add_argument("--confirmed-by")
    p = add("pr-create", cmd_pr_create, "Create a DRAFT PR (needs --execute and --confirmed-by)")
    p.add_argument("--title", required=True)
    p.add_argument("--body-file", required=True)
    p.add_argument("--base")
    p.add_argument("--labels", help="comma separated")
    p.add_argument("--type")
    p.add_argument("--bump")
    p.add_argument("--labels-file")
    p.add_argument("--execute", action="store_true")
    p.add_argument("--confirmed-by")
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except GateError as exc:
        print("ERROR: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
