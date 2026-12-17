"""Exercise the two installed writers through independent Python processes."""
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
CLI = HERE / "memory_governance.py"
MCP = HERE.parent / "memory-mcp" / "wallaby_memory_mcp.py"
WRITER = """
import os, runpy, sys, time
from pathlib import Path
module = runpy.run_path(sys.argv[1])
root = Path(sys.argv[2])
lock = module["Memory"](str(root)).locked() if "Memory" in module else module["write_lock"](root)
print("ready", flush=True)
sys.stdin.readline()
with lock:
    # A stale timestamp must never allow a second live writer in.
    os.utime(lock.path, (1_600_000_000, 1_600_000_000))
    with (root / "critical").open("x") as flag:
        flag.write(str(os.getpid()))
    time.sleep(0.3)
    (root / "critical").unlink()
"""


class LockTests(unittest.TestCase):
    def test_event_lock_failure_after_a_write_is_reported_without_replaying_the_edit(self):
        import contextlib
        import io
        cli = runpy.run_path(str(CLI))
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(err):
            root = Path(folder)
            (root / ".memory").mkdir()
            (root / "LOG.md").write_text("saved", encoding="utf-8")
            with mock.patch.object(cli["FileLock"], "__enter__", side_effect=cli["LockError"]("busy")):
                self.assertEqual(cli["record_files"](root, "write.log", ["LOG.md"]), [])
            self.assertEqual((root / "LOG.md").read_text(encoding="utf-8"), "saved")
        self.assertIn("WARNING event not recorded for LOG.md: busy", err.getvalue())

    def test_windows_adapter_nonblocking_locks_one_byte(self):
        cli = runpy.run_path(str(CLI))
        msvcrt = mock.Mock()
        with mock.patch.dict(sys.modules, msvcrt=msvcrt), mock.patch.object(os, "name", "nt"):
            cli["FileLock"]._lock(456)
        msvcrt.locking.assert_called_once_with(456, msvcrt.LK_NBLCK, 1)

    def test_cli_and_mcp_race_on_an_old_inode(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".memory/write.lock"
            path.parent.mkdir()
            path.write_bytes(b"old")
            os.utime(path, (1_600_000_000, 1_600_000_000))
            initial = path.stat()
            procs = [subprocess.Popen([sys.executable, "-c", WRITER, str(script), folder],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True) for script in (CLI, MCP)]
            try:
                for proc in procs:
                    self.assertEqual(proc.stdout.readline().strip(), "ready")
                for proc in procs:
                    proc.stdin.write("go\n")
                    proc.stdin.flush()
                for proc in procs:
                    _, err = proc.communicate(timeout=15)
                    self.assertEqual(proc.returncode, 0, err)
            finally:
                for proc in procs:
                    if proc.poll() is None:
                        proc.kill()
                        proc.communicate()
            self.assertTrue(os.path.samestat(initial, path.stat()))
            self.assertEqual(path.read_bytes(), b"old")

    def test_crash_releases_the_kernel_lock_and_tmpdir_does_not_choose_it(self):
        cli, mcp = runpy.run_path(str(CLI)), runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, HOME=folder, USERPROFILE=folder):
            root = Path(folder) / "project"
            root.mkdir()
            mem = mcp["Memory"](str(root))
            lock = mem.locked(wait=0)
            self.assertEqual(lock.path.parent, Path.home() / ".wallaby-memory")
            self.assertEqual(lock.path, cli["write_lock"](root).path)
            with lock:
                with self.assertRaises(cli["LockError"]):
                    with cli["write_lock"](root, wait=0):
                        self.fail("two owners")
            with subprocess.Popen([sys.executable, "-c",
                                   "import os,runpy,sys; lock=runpy.run_path(sys.argv[1])['write_lock'](sys.argv[2]); "
                                   "lock.__enter__(); os._exit(7)", str(CLI), str(root)]) as proc:
                self.assertEqual(proc.wait(timeout=10), 7)
            with mem.locked(wait=0):
                self.assertTrue(lock.path.exists())
            self.assertEqual(list(root.iterdir()), [])

    @unittest.skipIf(os.name == "nt", "POSIX symlinks")
    def test_linked_lock_never_followed(self):
        cli = runpy.run_path(str(CLI))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".memory").mkdir()
            (root / ".memory/write.lock").symlink_to(root / "outside")
            with self.assertRaises(cli["LockError"]):
                with cli["write_lock"](root):
                    self.fail("linked lock accepted")
            self.assertFalse((root / "outside").exists())
