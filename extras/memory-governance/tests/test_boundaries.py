#!/usr/bin/env python3
"""The project root is a wall. Writes never land outside it, events and failure kinds are redacted, and doctor
says when the weekly scripts found something. From the 2026-12-14 independent review.

Run: python3 -m unittest tests.test_boundaries   (from extras/memory-governance/)
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from test_stream import Base, CLI, REPO

MCP = REPO / "extras" / "memory-mcp" / "wallaby_memory_mcp.py"


@unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
class OutsideTests(Base):
    def setUp(self):
        super().setUp()
        self.out = Path(tempfile.mkdtemp(prefix="memory-outside-"))
        self.addCleanup(lambda: shutil.rmtree(self.out, ignore_errors=True))
        (self.out / "outside.md").write_text("# Outside\n\n## Facts\n", encoding="utf-8")

    def test_write_file_outside_the_root_is_refused(self):
        self.project()
        for target in ("../" + self.out.name + "/outside.md", str(self.out / "outside.md")):
            with self.subTest(target=target):
                r = self.cli("write", "fact", "--text", "a fact", "--source", "test", "--file", target, ok=2)
                self.assertIn("project root", r.stderr)
        self.assertEqual((self.out / "outside.md").read_text(encoding="utf-8"), "# Outside\n\n## Facts\n")

    def test_write_through_a_link_out_of_the_root_is_refused(self):
        self.project()
        os.symlink(self.out / "outside.md", self.root / "linked.md")
        r = self.cli("write", "fact", "--text", "a fact", "--source", "test", "--file", "linked.md", ok=2)
        self.assertIn("outside the project root", r.stderr)
        self.assertEqual((self.out / "outside.md").read_text(encoding="utf-8"), "# Outside\n\n## Facts\n")

    def test_a_memory_folder_that_links_out_is_refused(self):
        os.symlink(self.out, self.root / ".memory", target_is_directory=True)
        r = self.cli("init", ok=2)
        self.assertIn("outside the project root", r.stderr)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["outside.md"])

    def test_a_split_of_a_file_outside_is_refused(self):
        self.project()
        r = self.cli("split", "volume", "plan", "--file", "../" + self.out.name + "/outside.md", ok=2)
        self.assertIn("project root", r.stderr)


class RedactTests(Base):
    def test_event_notes_and_failure_kinds_are_redacted(self):
        self.project()
        self.cli("id", "take", "D", "--note", "key sk-" + "A1b2C3d4E5f6G7h8I9j0 for ops@example.com")
        row = self.events()[-1]
        self.assertNotIn("A1b2C3d4", json.dumps(row))
        self.assertNotIn("ops@example.com", json.dumps(row))
        self.cli("write", "failure", "--kind", "ops@example.com", "--observed", "x", "--expected", "y")
        self.assertNotIn("ops@example.com", self.read("FAILURES.md"))

    def test_an_index_path_with_personal_data_is_refused(self):
        self.project()
        r = self.cli("write", "index", "--path", "notes/ops@example.com.md", "--text", "a note", ok=2)
        self.assertIn("plain name", r.stderr)

    def test_the_server_and_the_cli_redact_alike(self):
        spec = importlib.util.spec_from_file_location("mcp_for_redact_test", MCP)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        import memory_governance as mg
        self.assertEqual([(rx.pattern, r) for rx, r in mg.REDACT_RULES], [(rx.pattern, r) for rx, r in mod.REDACT_RULES])
        for word in ("risk-assessment-checklist", "task-scheduler-runner-v2", "price per token: $0.30", "23:21:05"):
            self.assertEqual(mg.redact(word), word)


class DoctorTests(Base):
    def test_doctor_says_when_the_weekly_scripts_found_something(self):
        self.project()
        self.write("scripts/health_check.py", "import sys\nprint('3 findings')\nsys.exit(1)\n")
        r = self.cli("doctor", ok=None)
        self.assertIn("HEALTH exit=1", r.stdout)
        if r.returncode == 0:
            self.assertIn("DOCTOR OK · weekly checks found something: HEALTH", r.stdout)

    def test_skip_scripts_runs_none_of_them(self):
        self.project()
        marker = self.root / "ran.txt"
        self.write("scripts/health_check.py", "open(%r, 'w').write('x')\n" % str(marker))
        r = self.cli("doctor", "--skip-scripts", ok=None)
        self.assertIn("HEALTH skipped", r.stdout)
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
