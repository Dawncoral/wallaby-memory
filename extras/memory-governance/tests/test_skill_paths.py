"""Skill Forge reads inside skill roots only and serializes feedback from multiple clients."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

FORGE = Path(__file__).resolve().parents[2] / "skill-forge/mcp/wallaby_skill_forge_mcp.py"


class SkillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.skills = self.home / "skills"
        self.extra = self.home / "extra"
        env = mock.patch.dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name, SKILL_FORGE_DIRS=str(self.extra))
        env.start()
        self.addCleanup(env.stop)
        spec = importlib.util.spec_from_file_location("forge_for_tests", str(FORGE))
        self.forge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.forge)
        self.forge.DEFAULT_SKILL_DIRS = [str(self.skills)]
        for directory, name in ((self.skills, "local"), (self.extra, "custom"), (self.home, "outside")):
            (directory / name).mkdir(parents=True)
            (directory / name / "SKILL.md").write_text("Private fixture " + name, encoding="utf-8")

    def optimize(self, value):
        return self.forge.tool_optimize({"skill": str(value)})

    def test_default_and_explicit_roots_by_name_and_path(self):
        for directory, name in ((self.skills, "local"), (self.extra, "custom")):
            for value in (name, directory / name / "SKILL.md"):
                self.assertIn("Private fixture " + name, self.optimize(value))

    def test_outside_absolute_parent_and_non_skill_files_are_refused(self):
        other = self.skills / "local/other.txt"
        other.write_text("other file", encoding="utf-8")
        for path in (self.home / "outside/SKILL.md", self.skills / "../outside/SKILL.md",
                     "../outside", other, self.skills / "local"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.optimize(path)
        pasted = self.forge.tool_optimize({"skill": "outside", "content": "pasted value"})
        self.assertIn("pasted value", pasted)
        self.assertNotIn("Private fixture outside", pasted)

    @unittest.skipIf(os.name == "nt", "POSIX link setup")
    def test_links_do_not_expand_the_search_scope(self):
        outside = self.home / "outside"
        (self.skills / "alias").symlink_to(outside, target_is_directory=True)
        (self.extra / "SKILL.md").symlink_to(outside / "SKILL.md")
        (self.extra / "hard").mkdir()
        os.link(outside / "SKILL.md", self.extra / "hard/SKILL.md")
        for name in ("alias", self.skills / "alias/SKILL.md", self.extra / "SKILL.md", "hard"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.optimize(name)

    def test_feedback_waits_for_the_shared_lock_and_concurrent_appends_are_whole(self):
        mod = self.forge
        ledger = Path(mod.LEDGER_PATH)
        lock = mod.FileLock(str(ledger) + ".lock")
        with lock, mock.patch.object(mod, "FileLock", return_value=mod.FileLock(lock.path, wait=0)):
            with self.assertRaises(mod.LockError):
                mod.ledger_append("demo", "s", "f")
            self.assertFalse(ledger.exists())
        code = ("import sys,runpy; write=runpy.run_path(sys.argv[1])['ledger_append']; "
                "[write('demo', sys.argv[2]+'-'+str(i), 'line one\\nline two') for i in range(15)]")
        procs = [subprocess.Popen([sys.executable, "-c", code, str(FORGE), str(i)]) for i in range(4)]
        for proc in procs:
            self.assertEqual(proc.wait(timeout=20), 0)
        entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entries), 60)
        self.assertEqual({entry["scene"] for entry in entries}, {f"{i}-{j}" for i in range(4) for j in range(15)})
