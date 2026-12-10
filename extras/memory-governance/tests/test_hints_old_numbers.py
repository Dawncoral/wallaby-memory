#!/usr/bin/env python3
"""1.5.0: hints (does this task already have a capability?) and old numbers (route --paths finds a changed number
still sitting in other files). Everything runs in temporary directories."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / "extras" / "memory-governance" / "memory_governance.py"
sys.path.insert(0, str(CLI.parent))
import memory_governance as mg  # noqa: E402

CAPS = """# CAPABILITIES.md

## Capabilities

| Capability | Form | Entry point | Trigger words | State | Call / output |
|---|---|---|---|---|---|
| `health_check.py` | Script | `scripts/health_check.py` | tidy up, stale files, index drift | active | `python3 scripts/health_check.py` |
| Export report | Script | `tools/export_report.py` | monthly export, csv report | incubating | `python3 tools/export_report.py` |
| `<capability>` | `<script>` | `<path>` | `<natural words>` | `<incubating / active / retired>` | `<call>` |
"""


def run(root, *argv):
    return subprocess.run([sys.executable, str(CLI), "--target", str(root)] + list(argv),
                          capture_output=True, text=True, timeout=60)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hints-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))


class HintTests(Base):
    def hints(self, task="", paths=()):
        (self.root / "CAPABILITIES.md").write_text(CAPS, encoding="utf-8")
        return mg.task_hints(self.root, task, paths)

    def test_naming_an_entry_file_means_it_is_already_there(self):
        rows = self.hints("make export_report.py also write xlsx")["rows"]
        self.assertEqual([(r["kind"], r["capability"]) for r in rows], [("already", "Export report")])
        self.assertEqual(rows[0]["named"], ["export_report.py"])

    def test_a_trigger_word_or_the_name_is_a_maybe(self):
        rows = self.hints("Please tidy up the docs folder")["rows"]
        self.assertEqual([(r["kind"], r["capability"], r["hits"]) for r in rows], [("maybe", "health_check.py", ["tidy up"])])
        rows = self.hints("run the health check before release")["rows"]
        self.assertEqual([r["capability"] for r in rows], ["health_check.py"])

    def test_words_must_be_whole_words_and_placeholders_never_match(self):
        res = self.hints("write a capabilitymonthly exporter for the script path")
        self.assertEqual(res["rows"], [])
        self.assertIn("does not mean it does not exist", res["note"])

    def test_a_file_the_task_points_to_can_name_the_entry(self):
        (self.root / "plan.md").write_text("Step 2: build scripts/health_check.py from scratch.\n", encoding="utf-8")
        rows = self.hints("follow the plan", ["plan.md"])["rows"]
        self.assertEqual([(r["kind"], r["capability"]) for r in rows], [("already", "health_check.py")])

    def test_files_outside_the_project_are_not_read(self):
        outside = Path(tempfile.mkdtemp(prefix="hints-out-"))
        self.addCleanup(lambda: shutil.rmtree(outside, ignore_errors=True))
        (outside / "plan.md").write_text("build scripts/health_check.py\n", encoding="utf-8")
        res = self.hints("follow the plan", [str(outside / "plan.md")])
        self.assertEqual(res["rows"], [])
        self.assertEqual(len(res["unread"]), 1)

    def test_no_registry_says_so(self):
        res = mg.task_hints(self.root, "tidy up")
        self.assertIn("no CAPABILITIES.md", res["note"])

    def test_cli_json(self):
        (self.root / "CAPABILITIES.md").write_text(CAPS, encoding="utf-8")
        r = run(self.root, "hints", "--json", "--task", "csv report for the board")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["rows"][0]["capability"], "Export report")


class OldNumberKeyTests(unittest.TestCase):
    def test_one_number_replaced_gives_keys_with_the_word_beside_it(self):
        self.assertEqual(mg.old_number_keys("The server has 10 tools.", "The server has 11 tools."), {"10 tools"})
        self.assertEqual(mg.old_number_keys("Server version 0.5.2.", "Server version 0.5.3."), {"version 0.5.2"})
        self.assertEqual(mg.old_number_keys("about 53 checks run", "about 115 checks run"), {"53 checks"})

    def test_dates_identifiers_and_rewordings_give_nothing(self):
        self.assertEqual(mg.old_number_keys("Released 2026-12-01 to users", "Released 2026-12-09 to users"), set())
        self.assertEqual(mg.old_number_keys("runs at 08:37 daily", "runs at 09:15 daily"), set())
        self.assertEqual(mg.old_number_keys("uses py39 builds", "uses py312 builds"), set())
        self.assertEqual(mg.old_number_keys("10 tools ship", "eleven tools ship now"), set())
        self.assertEqual(mg.old_number_keys("added in 2025 for users", "added in 2026 for users"), set())


@unittest.skipUnless(shutil.which("git"), "git is needed")
class OldNumberRouteTests(Base):
    def setUp(self):
        super().setUp()
        g = ["git", "-C", str(self.root)]
        subprocess.run(g + ["init", "-q"], check=True)
        subprocess.run(g + ["config", "user.email", "t@example.invalid"], check=True)
        subprocess.run(g + ["config", "user.name", "t"], check=True)
        (self.root / "README.md").write_text("# Server\n\nThe server has 10 tools.\nReleased 2026-12-01.\n", encoding="utf-8")
        (self.root / "docs").mkdir()
        (self.root / "docs/guide.md").write_text("All 10 tools are read-only.\n", encoding="utf-8")
        (self.root / "LOG.md").write_text("- [2026-12-01] shipped with 10 tools\n", encoding="utf-8")
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-qm", "init"], check=True)
        text = (self.root / "README.md").read_text(encoding="utf-8")
        (self.root / "README.md").write_text(text.replace("10 tools", "11 tools").replace("2026-12-01", "2026-12-09"),
                                             encoding="utf-8")

    def test_route_lists_the_old_number_still_in_another_file_and_skips_the_log(self):
        r = run(self.root, "route", "--json", "add a tool", "--paths", "README.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        card = json.loads(r.stdout)
        self.assertEqual(card["old_numbers"], [{"key": "10 tools", "changed_in": ["README.md"],
                                                "files": [{"path": "docs/guide.md", "count": 1}]}])
        self.assertTrue(any("old numbers" in n for n in card["next"]))

    def test_text_card_shows_it(self):
        r = run(self.root, "route", "add a tool", "--paths", "README.md")
        self.assertIn('"10 tools" (README.md) -> docs/guide.md×1', r.stdout)

    def test_a_file_committed_with_crlf_still_gives_the_old_number(self):
        # Found 2026-12-10 on the Windows CI runner: git show returned the committed \r\n, the file was read with
        # \n, every line differed by its \r, and the old number was never found.
        g = ["git", "-C", str(self.root)]
        (self.root / "README.md").write_bytes(b"# Server\r\n\r\nThe server has 10 tools.\r\nReleased 2026-12-01.\r\n")
        subprocess.run(g + ["-c", "core.autocrlf=false", "add", "README.md"], check=True)
        # On Windows the fixture's write_text already committed these CRLF bytes, so the commit may be empty.
        subprocess.run(g + ["-c", "core.autocrlf=false", "commit", "--allow-empty", "-qm", "crlf"], check=True)
        (self.root / "README.md").write_bytes(b"# Server\r\n\r\nThe server has 11 tools.\r\nReleased 2026-12-09.\r\n")
        card = json.loads(run(self.root, "route", "--json", "add a tool", "--paths", "README.md").stdout)
        self.assertEqual(card.get("old_numbers"), [{"key": "10 tools", "changed_in": ["README.md"],
                                                    "files": [{"path": "docs/guide.md", "count": 1}]}])

    def test_nothing_changed_means_no_section(self):
        subprocess.run(["git", "-C", str(self.root), "checkout", "-q", "--", "README.md"], check=True)
        card = json.loads(run(self.root, "route", "--json", "add a tool", "--paths", "README.md").stdout)
        self.assertNotIn("old_numbers", card)

    def test_a_file_outside_git_history_is_skipped(self):
        (self.root / "new.md").write_text("It has 10 tools.\n", encoding="utf-8")
        card = json.loads(run(self.root, "route", "--json", "x", "--paths", "new.md").stdout)
        self.assertNotIn("old_numbers", card)


if __name__ == "__main__":
    unittest.main()
