#!/usr/bin/env python3
"""pack.py end to end: build the wheel and the npm tarball offline, install each into a fresh project with
`uvx` / `npx` exactly as a user would, and check the result. Skipped when uv or npm is missing."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

CLI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CLI_DIR))
import pack  # noqa: E402

UV, UVX, NPM, TAR = (shutil.which(t) for t in ("uv", "uvx", "npm", "tar"))      # full paths: npm.cmd on Windows
HAVE = all((UV, UVX, NPM, TAR))


@unittest.skipUnless(HAVE, "uv, npm and tar are needed")
class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wm-pack-test-"))
        cls.out = cls.tmp / "dist"
        r = subprocess.run([sys.executable, str(CLI_DIR / "pack.py"), "--out", str(cls.out)],
                           capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stdout + r.stderr
        ver = pack.version()
        cls.wheel = cls.out / ("wallaby_memory-%s-py3-none-any.whl" % ver)
        cls.tgz = cls.out / ("wallaby-memory-%s.tgz" % ver)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def project(self, *markers):
        root = Path(tempfile.mkdtemp(prefix="proj-", dir=str(self.tmp)))
        for m in markers:
            (root / m).mkdir()
        return root

    def test_both_packages_carry_the_same_tree(self):
        with zipfile.ZipFile(self.wheel) as z:
            names = set(z.namelist())
            entry = z.read(next(n for n in names if n.endswith("entry_points.txt"))).decode()
        for rel in pack.TREE:
            self.assertIn("wallaby_memory/tree/" + rel, names)
        self.assertIn("wallaby-memory = wallaby_memory:main", entry)
        listing = subprocess.run([TAR, "tzf", str(self.tgz)], capture_output=True, text=True).stdout.split()
        for rel in pack.TREE:
            self.assertIn("package/core/" + rel, listing)
        manifest = json.loads(subprocess.run([TAR, "xzOf", str(self.tgz), "package/package.json"],
                                             capture_output=True, text=True).stdout)
        self.assertNotIn("private", manifest)                    # removed for the release, RELEASING.md step 3
        self.assertEqual(manifest["version"], json.loads((CLI_DIR / "npm/package.json").read_text(encoding="utf-8"))["version"])

    def test_uvx_install_passes_and_the_config_does_not_point_into_the_uv_cache(self):
        root = self.project(".cursor")
        r = subprocess.run([UVX, "--offline", "--from", str(self.wheel), "wallaby-memory", "init",
                            "--target", str(root)], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("\nDoctor: PASS\n", r.stdout)
        command = json.loads((root / ".cursor/mcp.json").read_text(encoding="utf-8"))["mcpServers"]["wallaby-memory"]["command"]
        cache = subprocess.run([UV, "cache", "dir"], capture_output=True, text=True).stdout.strip()
        self.assertTrue(Path(command).is_file(), msg=command)
        self.assertFalse(str(Path(command).resolve()).startswith(str(Path(cache).resolve())), msg=command)

    def test_npx_install_passes_and_a_second_run_writes_nothing(self):
        root = self.project(".codex")
        cmd = [NPM, "exec", "--offline", "--yes", "--package=" + str(self.tgz), "--", "wallaby-memory", "init",
               "--target", str(root)]
        env = dict(os.environ, npm_config_update_notifier="false")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("\nDoctor: PASS\n", r.stdout)
        self.assertIn("[mcp_servers.wallaby-memory]", (root / ".codex/config.toml").read_text(encoding="utf-8"))
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        r2 = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(r2.returncode, 0, msg=r2.stdout + r2.stderr)
        after = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
