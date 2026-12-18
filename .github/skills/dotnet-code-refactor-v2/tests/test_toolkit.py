"""Unit tests for the dotnet-code-refactor v2 delivery and quality-gate scripts.

Run: python -m unittest discover -s .github/skills/dotnet-code-refactor-v2/tests -v
"""
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import delivery  # noqa: E402
import quality_gate as qg  # noqa: E402
from gitutil import added_lines  # noqa: E402

WORKFLOW = textwrap.dedent("""\
    name: build
    jobs:
      changes:
        steps:
          - uses: dorny/paths-filter@abc
            with:
              filters: |
                api:
                  - 'src/App.Api/**'
                  - 'src/App.Core/**'
                web:
                  - 'src/App.Web/**'
                  - 'src/App.Core/**'
      other:
        steps: []
    """)
LABELS = ["release:api:patch", "release:api:minor", "release:api:major",
          "release:web:patch", "release:web:minor", "release:web:major", "bug"]


def sh(repo, *args):
    subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True, text=True)


def write(repo, rel, text):
    path = Path(repo) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_repo(files=None):
    tmp = tempfile.TemporaryDirectory()
    repo = Path(tmp.name)
    sh(repo, "init")
    sh(repo, "config", "user.name", "Test Human")
    sh(repo, "config", "user.email", "human@example.org")
    for rel, text in (files or {"README.md": "x\n"}).items():
        write(repo, rel, text)
    sh(repo, "add", "-A")
    sh(repo, "commit", "-m", "Add baseline files")
    sh(repo, "branch", "-M", "main")
    return tmp, repo


class CommitMessageTests(unittest.TestCase):
    def check(self, message):
        return delivery.check_commit_message(message)[0]

    def test_good_imperative(self):
        self.assertEqual(self.check("Add retry handling to the export job"), [])
        self.assertEqual(self.check("Exclude migration scripts from duplication detection"), [])
        self.assertEqual(self.check("Embed the caller identity in telemetry events"), [])

    def test_bad_tense_and_style(self):
        for msg in ("Added retry handling to export", "Fixes the null reference in login", "Updating the logging setup now",
                    "fix stuff", "Update", "Add retry handling to export.", "Add retry handling to export\nbody without blank"):
            self.assertTrue(self.check(msg), msg)

    def test_ai_trailers_rejected(self):
        msg = "Add retry handling to export\n\nCo-authored-by: Copilot <x@users.noreply.github.com>"
        self.assertTrue(any("Co-authored-by" in e for e in self.check(msg)))

    def test_words_ending_in_s_are_not_misflagged(self):
        self.assertEqual(self.check("Address review feedback on the export page"), [])
        self.assertEqual(self.check("Bypass the cache for admin lookups"), [])


class BranchTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(delivery.make_branch_name("bugfix", "Fix null reference on login page!"), "bugfix/fix-null-reference-on-login-page")
        self.assertEqual(delivery.make_branch_name("refactor", "Remove dead code", "PTL-123"), "chore/ptl123-remove-dead-code")
        with self.assertRaises(Exception):
            delivery.make_branch_name("wip", "thing")


class LabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.repo = make_repo({".github/workflows/build.yml": WORKFLOW, "README.md": "x\n"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_filters_parsed(self):
        filters = delivery.parse_path_filters(self.repo)
        self.assertEqual(set(filters), {"api", "web"})
        self.assertIn("src/App.Core/**", filters["api"])

    def test_shared_project_affects_both(self):
        result = delivery.derive_labels(self.repo, ["src/App.Core/Thing.cs"], "minor", LABELS)
        self.assertEqual(sorted(result["labels"]), ["release:api:minor", "release:web:minor"])

    def test_single_component(self):
        result = delivery.derive_labels(self.repo, ["src/App.Web/Page.cs"], {"web": "patch"}, LABELS)
        self.assertEqual(result["labels"], ["release:web:patch"])

    def test_tests_and_docs_need_no_label(self):
        result = delivery.derive_labels(self.repo, ["tests/App.Web.Tests/X.cs", "README.md"], "patch", LABELS)
        self.assertEqual(result["labels"], [])
        self.assertFalse(result["needsHumanDecision"])

    def test_missing_increment_needs_human(self):
        result = delivery.derive_labels(self.repo, ["src/App.Api/A.cs"], None, LABELS)
        self.assertTrue(result["needsHumanDecision"])

    def test_missing_label_not_invented(self):
        result = delivery.derive_labels(self.repo, ["src/App.Api/A.cs"], "patch", ["bug"])
        self.assertEqual(result["labels"], [])
        self.assertTrue(result["needsHumanDecision"])


class PrBodyTests(unittest.TestCase):
    TEMPLATE = textwrap.dedent("""\
        ## Description

        ## Related tickets

        Closes #

        ## Type of change

        - [ ] Bug fix
        - [ ] New feature

        ## How has this been tested?

        ## Checklist

        - [ ] I have self-reviewed my own diff
        - [ ] Tests added/updated and passing locally
        """)

    def test_attestation_not_ticked_and_ai_disclosure_present(self):
        body, warnings = delivery.fill_template(self.TEMPLATE, {
            "description": "Remove empty catch blocks.", "typeOfChange": ["Bug fix"], "testing": "dotnet test passed",
            "ticked": ["tests added", "self-reviewed"], "aiDisclosure": {"reviewer": "A. Human"}})
        self.assertIn("- [x] Bug fix", body)
        self.assertIn("- [ ] New feature", body)
        self.assertIn("- [x] Tests added/updated and passing locally", body)
        self.assertIn("- [ ] I have self-reviewed my own diff", body)
        self.assertIn("## AI assistance", body)
        self.assertIn("A. Human", body)
        self.assertTrue(any("ticket" in w.lower() for w in warnings))
        self.assertIn("Closes #\n", body)
        self.assertIn("No ticket provided", body)

    def test_ticket_formats(self):
        body, _ = delivery.fill_template(self.TEMPLATE, {"description": "x", "tickets": ["42"], "testing": "y"})
        self.assertIn("Closes #42", body)


class AuthorTests(unittest.TestCase):
    def test_copilot_identity_rejected(self):
        tmp, repo = make_repo()
        try:
            sh(repo, "config", "user.name", "Copilot")
            sh(repo, "config", "user.email", "223556219+Copilot@users.noreply.github.com")
            errors, _ = delivery.check_author(repo)
            self.assertTrue(errors)
        finally:
            tmp.cleanup()


class PatternTests(unittest.TestCase):
    def test_new_code_patterns_and_suppression(self):
        tmp, repo = make_repo({"src/Old.cs": "class Old { }\n"})
        try:
            code = textwrap.dedent('''\
                class Demo
                {
                    void A()
                    {
                        try { Run(); } catch { }
                        var x = Task.Run(() => 1).Result;
                        var c = new SqlCommand("SELECT * FROM T WHERE Id=" + id);
                        // SECRET_PLACEHOLDER
                        foreach (var i in items)
                        {
                            _context.Orders.Where(o => o.Id == i).ToList();
                        }
                        // agent-gate-ignore: PERF-NEW-HTTPCLIENT short-lived console tool, no DI available
                        var h = new HttpClient();
                    }
                }
                ''')
            # Built at runtime so no secret-shaped literal sits in this file (push protection and scanners flag it).
            code = code.replace("// SECRET_PLACEHOLDER", "string " + "pass" + "word" + ' = "' + "x" * 12 + '";')
            write(repo, "src/New.cs", code)
            write(repo, "tests/NewTests.cs", code)
            findings, suppressed = qg.scan_patterns(repo, added_lines(repo, "main"))
            ids = {f["id"] for f in findings}
            self.assertTrue({"REL-EMPTY-CATCH", "PERF-SYNC-OVER-ASYNC", "SEC-SQL-CONCAT", "SEC-HARDCODED-SECRET",
                             "PERF-IO-IN-LOOP", "PERF-SELECT-STAR"} <= ids, ids)
            self.assertEqual([s["id"] for s in suppressed], ["PERF-NEW-HTTPCLIENT"])
            self.assertTrue(all("tests/" not in f["file"] for f in findings))
        finally:
            tmp.cleanup()

    def test_existing_code_is_not_flagged(self):
        tmp, repo = make_repo({"src/Old.cs": "class Old { void A() { try { } catch { } } }\n"})
        try:
            write(repo, "src/Other.cs", "class Other { }\n")
            findings, _ = qg.scan_patterns(repo, added_lines(repo, "main"))
            self.assertEqual(findings, [])
        finally:
            tmp.cleanup()


class DuplicationTests(unittest.TestCase):
    def test_duplicate_block_detected(self):
        block = "\n".join("        var v%d = Compute(%d, input);" % (i, i) for i in range(12))
        existing = "class A\n{\n    void M(int input)\n    {\n%s\n    }\n}\n" % block
        tmp, repo = make_repo({"src/A.cs": existing})
        try:
            write(repo, "src/B.cs", existing.replace("class A", "class B"))
            result = qg.duplication(repo, added_lines(repo, "main"), 10)
            self.assertGreater(result["percent"], 3)
            write(repo, "src/C.cs", "class C { int X() { return 1; } }\n")
            clean = qg.duplication(repo, {"src/C.cs": {1}}, 10)
            self.assertEqual(clean["percent"], 0.0)
        finally:
            tmp.cleanup()


class CoverageTests(unittest.TestCase):
    def test_changed_line_coverage(self):
        tmp, repo = make_repo({"src/A.cs": "class A { }\n"})
        try:
            write(repo, "src/Svc.cs", "class Svc\n{\n    int Go()\n    {\n        var a = 1;\n        var b = 2;\n        return a + b;\n    }\n}\n")
            xml = '<coverage><sources><source>C:/x/</source></sources><packages><package><classes><class filename="src/Svc.cs"><lines>' \
                  '<line number="5" hits="3"/><line number="6" hits="3"/><line number="7" hits="0"/></lines></class></classes></package></packages></coverage>'
            report = Path(repo) / "coverage.cobertura.xml"
            report.write_text(xml, encoding="utf-8")
            added = {"src/Svc.cs": set(range(1, 10))}
            result = qg.new_code_coverage(repo, added, qg.parse_cobertura([str(report)]))
            self.assertEqual((result["covered"], result["coverable"]), (2, 3))
            self.assertAlmostEqual(result["percent"], 66.67, places=1)
        finally:
            tmp.cleanup()

    def test_file_missing_from_report_counts_as_uncovered(self):
        tmp, repo = make_repo({"src/A.cs": "class A { }\n"})
        try:
            write(repo, "src/Other.cs", "class Other\n{\n    int Go()\n    {\n        return 1;\n    }\n}\n")
            result = qg.new_code_coverage(repo, added_lines(repo, "main"), {})
            self.assertEqual(result["covered"], 0)
            self.assertIn("src/Other.cs", result["notInReport"])
        finally:
            tmp.cleanup()

    def test_sonar_exclusions_respected(self):
        tmp, repo = make_repo({"src/A.cs": "class A { }\n", "SonarQube.Analysis.xml":
                               '<P xmlns="x"><Property Name="sonar.coverage.exclusions">**/Program.cs</Property></P>'})
        try:
            write(repo, "src/Program.cs", "class Program\n{\n    static void Main()\n    {\n        Run();\n    }\n}\n")
            result = qg.new_code_coverage(repo, added_lines(repo, "main"), {})
            self.assertIsNone(result["percent"])
        finally:
            tmp.cleanup()


class CommitFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.repo = make_repo({"src/A.cs": "class A { }\n"})
        self.msg = Path(self.repo) / ".git" / "msg.txt"
        self.msg.write_text("Add the B class to the model\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return delivery.main(["commit", "--repo", str(self.repo), *args])

    def stage_b(self, status="passed"):
        sh(self.repo, "checkout", "-b", "feature/add-b-class")
        write(self.repo, "src/B.cs", "class B { }\n")
        sh(self.repo, "add", "-A")
        gate = {"status": status, "stagedHash": delivery.staged_hash(self.repo), "commit": None}
        (delivery.state_dir(self.repo) / "gate-result.json").write_text(json.dumps(gate), encoding="utf-8")

    def test_refuses_protected_branch(self):
        write(self.repo, "src/B.cs", "class B { }\n")
        sh(self.repo, "add", "-A")
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 2)

    def test_refuses_without_gate(self):
        sh(self.repo, "checkout", "-b", "feature/add-b-class")
        write(self.repo, "src/B.cs", "class B { }\n")
        sh(self.repo, "add", "-A")
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 2)

    def test_commits_with_gate_and_records_sha(self):
        self.stage_b()
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 0)
        state = delivery.state_dir(self.repo)
        recorded = json.loads((state / "gate-result.json").read_text(encoding="utf-8"))
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(self.repo), capture_output=True, text=True).stdout.strip()
        self.assertEqual(recorded["commit"], head)
        log = subprocess.run(["git", "log", "-1", "--format=%an|%B"], cwd=str(self.repo), capture_output=True, text=True).stdout
        self.assertTrue(log.startswith("Test Human|Add the B class"))
        self.assertNotIn("Co-authored-by", log)

    def test_gate_hash_mismatch_refused(self):
        self.stage_b()
        gate_path = delivery.state_dir(self.repo) / "gate-result.json"
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
        gate["stagedHash"] = "deadbeef"
        gate_path.write_text(json.dumps(gate), encoding="utf-8")
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 2)

    def test_partial_gate_refused(self):
        self.stage_b(status="partial")
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 2)

    def test_push_and_pr_dry_run_need_confirmation(self):
        self.stage_b()
        self.assertEqual(self.run_cli("--message-file", str(self.msg)), 0)
        self.assertEqual(delivery.main(["push", "--repo", str(self.repo)]), 0)
        body = Path(self.repo) / ".git" / "body.md"
        body.write_text("## Description\n\nx\n", encoding="utf-8")
        labels = Path(self.repo) / ".git" / "labels.json"
        labels.write_text(json.dumps(["bug"]), encoding="utf-8")
        code = delivery.main(["pr-create", "--repo", str(self.repo), "--title", "Add the B class to the model",
                              "--body-file", str(body), "--labels-file", str(labels), "--base", "main"])
        self.assertEqual(code, 0)
        artifact = json.loads((delivery.state_dir(self.repo) / "pr-artifact.json").read_text(encoding="utf-8"))
        self.assertTrue(artifact["draft"])
        self.assertFalse(artifact["executed"])


if __name__ == "__main__":
    unittest.main()
