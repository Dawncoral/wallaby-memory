"""The running process must decide whether new code is safe *before* preflight."""
import hashlib
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
MODULES = ("extras/memory-mcp/wallaby_memory_mcp.py", "extras/skill-forge/mcp/wallaby_skill_forge_mcp.py")


class ReloadTrustTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "repo"
        self.code = self.project / "scripts/server.py"
        self.code.parent.mkdir(parents=True)
        self.code.write_bytes(b"old")
        env = mock.patch.dict(os.environ, HOME=tmp.name, USERPROFILE=tmp.name, TEST_HOT_RELOAD_DEV="0")
        env.start()
        self.addCleanup(env.stop)

    def candidate(self, module, releases=()):
        self.code.write_bytes(b"old")
        hot = module["HotReload"]([self.code], "1", prefix="TEST", project=self.project, releases=releases)
        hot.SETTLE = 0
        self.code.write_bytes(b"print(123)")
        return hot

    def test_unknown_bytes_never_reach_preflight_or_exec(self):
        for name in MODULES:
            module = runpy.run_path(str(ROOT / name))
            hot = self.candidate(module)
            with mock.patch.object(hot, "enabled", return_value=True), mock.patch.object(hot, "_try_start") as start, \
                    mock.patch("os.execve") as replace:
                hot.check()
                self.assertIn("reconnect", hot.take_note())
                start.assert_not_called()
                replace.assert_not_called()
                self.assertEqual(hot.take_note(), "")
            self.assertFalse((self.home / ".wallaby-memory").exists())

    def test_hash_prefix_and_project_owned_trust_are_insufficient(self):
        mod = runpy.run_path(str(ROOT / MODULES[0]))
        digest = hashlib.sha256(b"print(123)").hexdigest()
        hot = self.candidate(mod, {digest[:16]})
        with mock.patch.dict(os.environ, HOME=str(self.project), USERPROFILE=str(self.project)):
            with self.assertRaises(OSError):
                mod["reload_record"](self.code, self.project, create=True)
            with mock.patch.object(hot, "enabled", return_value=True), mock.patch.object(hot, "_try_start") as start:
                hot.check()
                start.assert_not_called()
        self.assertEqual(self.candidate(mod, {digest})._approved_bytes(), b"print(123)")

    @unittest.skipUnless(os.name == "posix", "in-place reload needs POSIX")
    def test_recheck_after_preflight_and_snapshot_bytes(self):
        mod = runpy.run_path(str(ROOT / MODULES[0]))
        hot = self.candidate(mod, {hashlib.sha256(b"print(123)").hexdigest()})

        def swap(snapshot):
            self.code.write_bytes(b"changed after check")
            snapshot.seek(0)
            self.assertEqual(snapshot.read(), b"print(123)")
            return ""

        with mock.patch.object(hot, "_try_start", side_effect=swap) as start, mock.patch("os.execve") as replace:
            hot.check()
            start.assert_called_once()
            replace.assert_not_called()
            self.assertIn("reconnect", hot.take_note())

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_linked_or_shared_record_is_not_a_grant(self):
        mod = runpy.run_path(str(ROOT / MODULES[0]))
        hot = self.candidate(mod)
        record = mod["reload_record"](self.code, self.project, create=True)
        record.write_text(hashlib.sha256(self.code.read_bytes()).hexdigest() + "\n", encoding="ascii")
        record.chmod(0o600)
        self.assertEqual(hot._approved_bytes(), self.code.read_bytes())
        record.chmod(0o666)
        with self.assertRaises(OSError):
            hot._approved_bytes()
        saved = record.with_suffix(".saved")
        record.rename(saved)
        saved.chmod(0o600)
        record.symlink_to(saved)
        with self.assertRaises(OSError):
            hot._approved_bytes()
