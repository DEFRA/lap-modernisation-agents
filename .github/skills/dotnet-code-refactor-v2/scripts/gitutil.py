"""Small git and path helpers shared by delivery.py and quality_gate.py (standard library only)."""
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

PROTECTED_BRANCHES = {"main", "master", "develop", "release", "production"}


class GateError(Exception):
    """Raised for expected, user-correctable problems."""


def run(cmd, cwd, check=False, input_text=None):
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", input=input_text)
    if check and proc.returncode != 0:
        raise GateError("%s failed: %s" % (" ".join(cmd[:3]), (proc.stderr or proc.stdout).strip()[:400]))
    return proc


def git(repo, *args, check=True):
    return run(["git", *args], repo, check=check).stdout


def current_branch(repo):
    return git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()


def has_head(repo):
    return run(["git", "rev-parse", "--verify", "--quiet", "HEAD"], repo).returncode == 0


def detect_base(repo):
    for candidate in ("origin/main", "main", "origin/master", "master", "origin/develop", "develop"):
        if run(["git", "rev-parse", "--verify", "--quiet", candidate], repo).returncode == 0:
            return candidate
    return None


def changed_files(repo, base=None):
    """Repo-relative posix paths changed on this branch vs base, plus staged, unstaged and untracked."""
    files = set()
    if base:
        files |= set(git(repo, "diff", "--name-only", "%s...HEAD" % base, check=False).split("\n"))
    files |= set(git(repo, "diff", "--name-only", "HEAD" if has_head(repo) else "--cached", check=False).split("\n"))
    files |= set(git(repo, "diff", "--name-only", "--cached", check=False).split("\n"))
    files |= set(git(repo, "ls-files", "--others", "--exclude-standard", check=False).split("\n"))
    return sorted(f for f in files if f and (Path(repo) / f).exists())


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _parse_added(diff_text, into):
    current = None
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            into.setdefault(current, set())
        elif line.startswith("+++ "):
            current = None
        else:
            match = _HUNK.match(line)
            if match and current:
                start = int(match.group(1))
                count = int(match.group(2)) if match.group(2) is not None else 1
                into[current].update(range(start, start + count))


def added_lines(repo, base=None):
    """Map path -> set of added/changed line numbers (committed since base, staged, unstaged, untracked)."""
    result = {}
    if base:
        _parse_added(git(repo, "diff", "-U0", "%s...HEAD" % base, check=False), result)
    _parse_added(git(repo, "diff", "-U0", "HEAD" if has_head(repo) else "--cached", check=False), result)
    for path in git(repo, "ls-files", "--others", "--exclude-standard", check=False).split("\n"):
        full = Path(repo) / path
        if path and full.is_file():
            try:
                count = len(full.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError:
                continue
            result.setdefault(path, set()).update(range(1, count + 1))
    return {p: lines for p, lines in result.items() if lines and (Path(repo) / p).exists()}


def glob_to_regex(pattern):
    pattern = pattern.replace("\\", "/")
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile("^" + out + "$")


def match_any(path, patterns):
    path = path.replace("\\", "/")
    return any(glob_to_regex(p.strip()).match(path) for p in patterns if p.strip())


def sonar_settings(repo):
    """Read sonar.* properties from SonarQube.Analysis.xml, split into glob lists."""
    xml_path = Path(repo) / "SonarQube.Analysis.xml"
    settings = {}
    if not xml_path.exists():
        return settings
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return settings
    for element in root.iter():
        if element.tag.endswith("Property") and element.get("Name"):
            settings[element.get("Name")] = [p.strip() for p in (element.text or "").split(",") if p.strip()]
    return settings


def is_test_path(path):
    lowered = "/" + path.lower().replace("\\", "/")
    return "/tests/" in lowered or ".tests/" in lowered or lowered.endswith("tests.cs")


def is_generated(path):
    lowered = path.lower().replace("\\", "/")
    return lowered.endswith((".g.cs", ".designer.cs", ".generated.cs", "assemblyinfo.cs")) or "/obj/" in lowered or "/bin/" in lowered
