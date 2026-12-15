#!/usr/bin/env python3
"""Tests for 1.5.4 converge: CAPABILITIES.md is tidied only where the change itself shows it is safe.

Every test builds a synthetic project in a temporary directory; nothing touches a real project.
Run: python3 -m unittest tests.test_converge   (from extras/memory-governance/)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import memory_governance as mg  # noqa: E402

CLI = HERE.parents[0] / "memory_governance.py"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1", "HOME": tempfile.gettempdir()}
HEAD = ("# CAPABILITIES.md\n\n## Capabilities\n\n"
        "| Capability | Form | Entry point | Trigger words | State | Call / output |\n"
        "|---|---|---|---|---|---|\n")


def row(name, entry, state="active", call=None):
    return f"| `{name}` | Script | `{entry}` | {name} words | {state} | `{call or 'python3 ' + entry}` |\n"


class ConvergeBase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="converge-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / ".memory").mkdir()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def caps(self):
        with open(self.root / "CAPABILITIES.md", encoding="utf-8", newline="") as f:
            return f.read()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(CLI), "--target", str(self.root), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def git(self, *args):
        r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                           env=dict(os.environ, **GIT_ENV))
        self.assertEqual(r.returncode, 0, r.stderr)

    def events(self, kind):
        return [r for r in mg.read_events(self.root) if r.get("event") == kind]

    def plan_file(self, plan):
        p = self.root / "plan.json"
        p.write_text(json.dumps(plan), encoding="utf-8")
        return str(p)

    def used(self, *names):
        """Mention the scripts in a note, so that no row counts as unused."""
        self.write("NOTES.md", "uses " + " ".join(names) + "\n")


class FormatTests(ConvergeBase):
    def test_trailing_spaces_are_fixed_kept_and_undone(self):
        self.write("scripts/a.py", "print(1)\n")
        self.used("a.py")
        before = HEAD + row("a.py", "scripts/a.py").replace("|\n", "|   \n") + "\n"
        self.write("CAPABILITIES.md", before)
        r = self.cli("converge")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FIX 1", r.stdout)
        self.assertIn("spaces at the end of 1 line(s)", r.stdout)
        self.assertEqual(self.caps(), before, "the report alone writes nothing")
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.caps(), before.replace("|   \n", "|\n"))
        ev = self.events("converge")
        self.assertEqual(len(ev), 1)
        cid = ev[0]["ref"]
        self.assertRegex(cid, r"^cv-[0-9a-f]{12}$")
        self.assertEqual((self.root / ".memory" / "converge" / f"{cid}.md").read_text(encoding="utf-8"), before)
        self.assertEqual(ev[0]["sha256"], mg.file_sha(self.root / "CAPABILITIES.md"))
        r = self.cli("converge", "undo", cid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.caps(), before)
        self.assertEqual(len(self.events("converge_undo")), 1)
        r = self.cli("converge", "undo", cid)
        self.assertEqual(r.returncode, 2)
        self.assertIn("changed after", r.stderr)

    def test_crlf_lines_keep_their_endings(self):
        self.write("scripts/a.py", "x\n")
        self.used("a.py")
        before = (HEAD + row("a.py", "scripts/a.py")).replace("\n", "\r\n").replace("|\r\n", "| \t\r\n")
        self.write("CAPABILITIES.md", before)
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.caps(), before.replace("| \t\r\n", "|\r\n"))

    def test_nothing_to_do_says_so(self):
        self.write("scripts/a.py", "x\n")
        self.used("a.py")
        self.write("CAPABILITIES.md", HEAD + row("a.py", "scripts/a.py"))
        r = self.cli("converge")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CONVERGE OK", r.stdout)
        self.assertEqual(self.events("converge"), [])


    def test_outside_git_a_missing_entry_goes_to_a_person(self):
        self.write("scripts/b.py", "x\n")
        self.used("b.py")
        self.write("CAPABILITIES.md", HEAD + row("old", "scripts/old_name.py") + row("b.py", "scripts/b.py"))
        r = self.cli("converge")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ghost", r.stdout)
        self.assertIn("FIX 0", r.stdout)


class RenameTests(ConvergeBase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.write("scripts/old_name.py", "print('a')\n")
        self.write("scripts/old_name.pyc.txt", "a neighbour with a longer name\n")
        self.write("scripts/b.py", "print('b')\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "one")

    def test_a_path_git_renamed_is_fixed_everywhere_in_the_file_and_nothing_longer(self):
        self.git("mv", "scripts/old_name.py", "scripts/new_name.py")
        self.git("commit", "-q", "-m", "rename")
        self.used("new_name.py", "b.py")
        text = (HEAD + row("old", "scripts/old_name.py", call="python3 scripts/old_name.py --x")
                + row("b.py", "scripts/b.py") + "\nSee `scripts/old_name.pyc.txt` for the neighbour.\n")
        self.write("CAPABILITIES.md", text)
        r = self.cli("converge", "--out", str(self.root / "plan.json"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("`scripts/old_name.py` -> `scripts/new_name.py`, renamed in git", r.stdout)
        r = self.cli("converge", "check", str(self.root / "plan.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("RISK low", r.stdout)
        r = self.cli("converge", "apply", str(self.root / "plan.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = self.caps()
        self.assertIn("`scripts/new_name.py`", after)
        self.assertIn("`python3 scripts/new_name.py --x`", after)
        self.assertNotIn("scripts/old_name.py`", after)
        self.assertIn("`scripts/old_name.pyc.txt`", after, "a longer path that only starts the same stays")

    def test_a_chain_of_renames_is_followed_to_the_file_that_exists(self):
        self.git("mv", "scripts/old_name.py", "scripts/mid.py")
        self.git("commit", "-q", "-m", "r1")
        (self.root / "tools").mkdir()
        self.git("mv", "scripts/mid.py", "tools/last.py")
        self.git("commit", "-q", "-m", "r2")
        self.used("last.py", "b.py")
        self.write("CAPABILITIES.md", HEAD + row("old", "scripts/old_name.py") + row("b.py", "scripts/b.py"))
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("`tools/last.py`", self.caps())

    def test_a_deleted_entry_with_no_rename_goes_to_a_person(self):
        self.git("rm", "-q", "scripts/old_name.py")
        self.git("commit", "-q", "-m", "gone")
        self.used("b.py")
        text = HEAD + row("old", "scripts/old_name.py") + row("b.py", "scripts/b.py")
        self.write("CAPABILITIES.md", text)
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FIX 0", r.stdout)
        self.assertIn("does not exist and git shows no single rename", r.stdout)
        self.assertEqual(self.caps(), text)
        self.assertEqual(self.events("converge"), [])

    def test_a_rename_onto_another_rows_entry_goes_to_a_person(self):
        self.git("rm", "-q", "scripts/b.py")
        self.git("commit", "-q", "-m", "drop b")
        self.git("mv", "scripts/old_name.py", "scripts/b.py")
        self.git("commit", "-q", "-m", "old becomes b")
        self.used("b.py")
        text = HEAD + row("old", "scripts/old_name.py") + row("b.py", "scripts/b.py")
        self.write("CAPABILITIES.md", text)
        r = self.cli("converge", "--apply")
        self.assertIn("where another row already starts: merge the two rows", r.stdout)
        self.assertEqual(self.caps(), text)

    def test_a_retired_row_is_left_alone(self):
        self.git("rm", "-q", "scripts/old_name.py")
        self.git("commit", "-q", "-m", "gone")
        self.used("b.py")
        text = HEAD + row("old", "scripts/old_name.py", state="retired") + row("b.py", "scripts/b.py")
        self.write("CAPABILITIES.md", text)
        r = self.cli("converge")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CONVERGE OK", r.stdout)



class CheckTests(ConvergeBase):
    def setUp(self):
        super().setUp()
        self.write("scripts/a.py", "x\n")
        self.write("scripts/b.py", "x\n")
        self.used("a.py", "b.py")
        self.text = HEAD + row("a.py", "scripts/a.py") + row("b.py", "scripts/b.py")
        self.write("CAPABILITIES.md", self.text)

    def plan(self, new, **extra):
        return dict({"file": "CAPABILITIES.md", "old_sha256": mg.sha256_text(self.text), "new_text": new}, **extra)

    def test_a_hand_written_state_change_is_a_persons_call_and_apply_refuses_it(self):
        new = self.text.replace("| active | `python3 scripts/b.py`", "| retired | `python3 scripts/b.py`")
        path = self.plan_file(self.plan(new))
        r = self.cli("converge", "check", path)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("RISK person", r.stdout)
        self.assertIn("state of b.py: active -> retired", r.stdout)
        r = self.cli("converge", "apply", path)
        self.assertEqual(r.returncode, 2)
        self.assertIn("a person's call", r.stderr)
        self.assertEqual(self.caps(), self.text)

    def test_removing_a_row_or_changing_trigger_words_is_named(self):
        new = self.text.replace(row("b.py", "scripts/b.py"), "").replace("a.py words", "a.py other")
        level, reasons = mg.converge_risk(self.root, self.plan(new))
        self.assertEqual(level, "person")
        self.assertIn("rows: 2 -> 1", reasons)
        self.assertIn("trigger words of a.py: a.py words -> a.py other", reasons)

    def test_a_claimed_rename_git_never_saw_is_not_believed(self):
        (self.root / "scripts/a.py").rename(self.root / "scripts/z.py")
        new = self.text.replace("scripts/a.py", "scripts/z.py")
        level, reasons = mg.converge_risk(self.root, self.plan(new, renames={"scripts/a.py": "scripts/z.py"}))
        self.assertEqual(level, "person")
        self.assertIn("git shows no single rename of `scripts/a.py` to `scripts/z.py`", reasons)

    def test_a_rename_claim_cannot_carry_other_edits(self):
        (self.root / "scripts/a.py").rename(self.root / "scripts/z.py")
        orig = mg.git_renames
        mg.git_renames = lambda root: {"scripts/a.py": {"scripts/z.py"}}
        self.addCleanup(setattr, mg, "git_renames", orig)
        new = self.text.replace("scripts/a.py", "scripts/z.py")
        self.assertEqual(mg.converge_risk(self.root, self.plan(new, renames={"scripts/a.py": "scripts/z.py"}))[0], "low")
        worse = new.replace("| active | `python3 scripts/b.py`", "| retired | `python3 scripts/b.py`")
        level, reasons = mg.converge_risk(self.root, self.plan(worse, renames={"scripts/a.py": "scripts/z.py"}))
        self.assertEqual(level, "person")
        self.assertIn("state of b.py: active -> retired", reasons)

    def test_two_paths_renamed_onto_one_go_to_a_person(self):
        (self.root / "scripts/a.py").unlink()
        (self.root / "scripts/b.py").unlink()
        self.write("scripts/c.py", "x\n")
        self.used("c.py")
        orig = mg.git_renames
        mg.git_renames = lambda root: {"scripts/a.py": {"scripts/c.py"}, "scripts/b.py": {"scripts/c.py"}}
        self.addCleanup(setattr, mg, "git_renames", orig)
        plan, fixes, findings = mg.converge_plan(self.root)
        self.assertEqual([f["kind"] for f in fixes], ["path"])
        self.assertIn("merge the two rows", " ".join(f["detail"] for f in findings))
        both = self.text.replace("scripts/a.py", "scripts/c.py").replace("scripts/b.py", "scripts/c.py")
        level, reasons = mg.converge_risk(self.root, self.plan(
            both, renames={"scripts/a.py": "scripts/c.py", "scripts/b.py": "scripts/c.py"}))
        self.assertEqual(level, "person")

    def test_a_plan_made_before_the_file_changed_is_refused(self):
        path = self.plan_file(self.plan(self.text.replace("|\n", "| \n")))
        self.write("CAPABILITIES.md", self.text + "\n")
        r = self.cli("converge", "apply", path)
        self.assertEqual(r.returncode, 2)
        self.assertIn("changed after this plan was made", r.stderr)

    def test_a_plan_for_another_file_is_refused(self):
        plan = self.plan("x")
        plan["file"] = "MEMORY.md"
        self.assertEqual(mg.converge_risk(self.root, plan)[0], "person")

    def test_apply_needs_the_memory_folder_for_undo(self):
        shutil.rmtree(self.root / ".memory")
        self.write("CAPABILITIES.md", self.text.replace("|\n", "| \n"))
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 2)
        self.assertIn("run init first", r.stderr)
        r = self.cli("converge")
        self.assertIn("FIX 1", r.stdout, "the report still works")

    def test_undo_refuses_when_the_file_changed_after_the_change(self):
        self.write("CAPABILITIES.md", self.text.replace("|\n", "| \n"))
        r = self.cli("converge", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cid = self.events("converge")[0]["ref"]
        self.write("CAPABILITIES.md", self.caps() + row("c", "scripts/a.py"))
        r = self.cli("converge", "undo", cid)
        self.assertEqual(r.returncode, 2)
        self.assertIn(f".memory/converge/{cid}.md", r.stderr)
        r = self.cli("converge", "undo", "cv-000000000000")
        self.assertEqual(r.returncode, 2)


class FindingTests(ConvergeBase):
    def test_duplicates_and_unused_rows_are_listed_for_a_person(self):
        self.write("scripts/a.py", "x\n")
        self.write("scripts/b.py", "x\n")
        self.write("scripts/c.py", "x\n")
        self.used("a.py", "b.py")
        self.write("CAPABILITIES.md", HEAD + row("a.py", "scripts/a.py") + row("alias", "scripts/a.py")
                   + row("b.py", "scripts/b.py") + row("b.py", "scripts/b2.py") + row("c-tool", "scripts/c.py"))
        plan, fixes, findings = mg.converge_plan(self.root)
        kinds = [(f["kind"], f["detail"]) for f in findings]
        self.assertIn(("duplicate", "2 rows start at `scripts/a.py`: merge them, or retire all but one"), kinds)
        self.assertIn(("duplicate", "2 rows have one name: merge them, or rename the one that differs"), kinds)
        self.assertTrue(any(k == "unused" and "c-tool" in f["item"] for f in findings for k in [f["kind"]]), findings)
        self.assertIsNone(plan)
        r = self.cli("converge", "--json")
        data = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(data["applied"], None)

    def test_no_capabilities_file_is_an_error_not_a_crash(self):
        r = self.cli("converge")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no CAPABILITIES.md", r.stderr)


if __name__ == "__main__":
    unittest.main()
