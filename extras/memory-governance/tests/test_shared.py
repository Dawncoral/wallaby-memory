"""The distribution consists of independent scripts, even outside a checkout."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "extras"))
import embed  # noqa: E402


class SharedTests(unittest.TestCase):
    def test_check_rejects_drift_and_sync_restores_one_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "server.py"
            script = ROOT / embed.MCP
            shutil.copyfile(script, path)
            original = path.read_text(encoding="utf-8")

            def run(action):
                return subprocess.run([sys.executable, str(ROOT / "extras/embed.py"), action,
                                       "--target", "memory_text=" + str(path)], capture_output=True)

            self.assertEqual(run("check").returncode, 0)
            edited = original.replace("NOW_IDLE_DAYS = 30", "NOW_IDLE_DAYS = 2")
            path.write_text(edited, encoding="utf-8")
            self.assertNotEqual(run("check").returncode, 0)
            self.assertEqual(path.read_text(encoding="utf-8"), edited)
            self.assertEqual(run("sync").returncode, 0)
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            self.assertEqual(run("check").returncode, 0)
            for bad in (original.replace("# >>> memory_text", "# removed"), original + original, ""):
                path.write_text(bad, encoding="utf-8")
                self.assertNotEqual(run("sync").returncode, 0)
                self.assertEqual(path.read_text(encoding="utf-8"), bad)

    def test_installer_updates_does_not_load_a_neighbour(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / embed.CLI
            path.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / embed.CLI, path)
            env = dict(os.environ, HOME=folder, USERPROFILE=folder, WALLABY_MEMORY_NO_NETWORK="1")
            result = subprocess.run([sys.executable, str(path), "updates", "status"],
                                    capture_output=True, text=True, cwd=folder, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Automatic release checks", result.stdout)

    def test_headers_comments_and_indented_fences(self):
        import runpy
        cli, mcp = [runpy.run_path(str(ROOT / p)) for p in (embed.GOV, embed.MCP)]
        for name in ("LOG_HEADER", "PROPOSALS_HEADER", "NOW_IN_FLIGHT", "NOW_IDLE_DAYS"):
            self.assertEqual(cli[name], mcp[name])
        self.assertEqual(cli["TOPIC_MARK"], mcp["TOPIC_MARK"])
        self.assertEqual(cli["DATED_LINE"].pattern, mcp["DATED_LINE"].pattern)
        self.assertNotIn("LINE_RE", mcp)
        health = runpy.run_path(str(ROOT / "templates/health_check.py"))
        for mod in (cli, mcp, health):
            refs = r"`INDEX/a.md` `INDEX/a.md` `INDEX/../bad.md` `INDEX/..\bad.md`"
            self.assertEqual(mod["index_part_refs"](refs), ["INDEX/a.md"])
        for mod in (cli, mcp):
            lines = ["<!--", "# Example", "-->", "  ~~~", "# Code", "  ~~~", "## Actual"]
            self.assertEqual(mod["_headings"](lines), [(6, 2, "Actual")])
            self.assertEqual(mod["est_tokens"]("进行中 test"), 4)
