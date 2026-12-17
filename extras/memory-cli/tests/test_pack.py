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

UV, UVX, NPM, TAR, NODE = (shutil.which(t) for t in ("uv", "uvx", "npm", "tar", "node"))  # npm.cmd on Windows
HAVE = all((UV, UVX, NPM, TAR))


class OfflineBackendTests(unittest.TestCase):
    """1.5.5: an empty uv cache with a uv whose bundled backend is outside the pin is not a broken package."""

    def build(self, *replies):
        calls, real = [], subprocess.run
        replies = list(replies)

        def fake(cmd, **kw):
            calls.append(cmd)
            code, err = replies.pop(0)
            return subprocess.CompletedProcess(cmd, code, "", err)
        subprocess.run = fake
        try:
            pack.build_python("uv", Path("out"), Path("py"))
            return calls, None
        except SystemExit as e:
            return calls, e.code
        finally:
            subprocess.run = real

    def test_a_cache_miss_is_fetched_once_with_the_network(self):
        calls, code = self.build((2, "uv-build was not found in the cache"), (0, ""))
        self.assertIsNone(code)
        self.assertIn("--offline", calls[0])
        self.assertNotIn("--offline", calls[1])

    def test_no_backend_and_no_network_exits_3(self):
        calls, code = self.build((2, "not found in the cache"), (2, "network unreachable"))
        self.assertEqual(code, 3)
        self.assertEqual(len(calls), 2)

    def test_any_other_failure_is_not_retried(self):
        calls, code = self.build((1, "pyproject.toml: invalid"),)
        self.assertIn("invalid", code)
        self.assertEqual(len(calls), 1)


@unittest.skipUnless(HAVE, "uv, npm and tar are needed")
class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wm-pack-test-"))
        cls.out = cls.tmp / "dist"
        r = subprocess.run([sys.executable, str(CLI_DIR / "pack.py"), "--out", str(cls.out)],
                           capture_output=True, text=True, timeout=300)
        if r.returncode == 3 and not os.environ.get("CI"):
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise unittest.SkipTest("uv cannot build offline here and could not fetch its build backend: " + r.stderr[-300:])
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

    @unittest.skipUnless(NODE, "node is needed")
    def test_the_npm_tarball_is_a_deepseek_harness_bundle_whose_row_starts_the_server(self):
        manifest = json.loads(subprocess.run([TAR, "xzOf", str(self.tgz), "package/package.json"],
                                             capture_output=True, text=True).stdout)
        self.assertEqual(manifest["dsh"], {"bundle": {"patch": "./dsh.cordis.yml"}})
        self.assertIn("dsh-plugin", manifest["keywords"])
        zh = json.loads(subprocess.run([TAR, "xzOf", str(self.tgz), "package/locale/zh.json"],
                                       capture_output=True, text=True, encoding="utf-8").stdout)
        self.assertTrue(zh["meta"]["title"] and zh["meta"]["description"])
        patch = subprocess.run([TAR, "xzOf", str(self.tgz), "package/dsh.cordis.yml"],
                               capture_output=True, text=True).stdout
        self.assertIn("name: '@deepseek-ai/dsh-mcp-client'", patch)
        self.assertIn("serverName: wallaby-memory", patch)
        # `dsh plugin add` installs the package into a profile folder; do the same with npm.
        profile = Path(tempfile.mkdtemp(prefix="profile-", dir=str(self.tmp)))
        env = dict(os.environ, npm_config_update_notifier="false")
        r = subprocess.run([NPM, "install", "--offline", "--no-audit", "--no-fund", "--prefix", str(profile),
                            str(self.tgz)], capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        # Evaluate the row's !!js values the way the Cordis loader does: `with (ctx) eval(expr)`, where
        # ctx.baseUrl is the profile folder's URL.
        exprs = [line.split("!!js ", 1)[1].strip() for line in patch.splitlines() if "!!js " in line]
        self.assertEqual(len(exprs), 3, msg=patch)                    # command, the launcher path, cwd
        # An ES module, like the loader, so `require` is not in scope there either.
        js = ("import {pathToFileURL} from 'node:url';"
              "const evaluate = new Function('ctx', 'expr', 'with (ctx) { return eval(expr) }');"
              "const ctx = {baseUrl: pathToFileURL(process.argv[1] + '/').href};"
              "console.log(JSON.stringify(JSON.parse(process.argv[2]).map((e) => evaluate(ctx, e))));")
        project = self.project()
        r = subprocess.run([NODE, "--input-type=module", "-e", js, str(profile), json.dumps(exprs)], capture_output=True, text=True,
                           timeout=60, cwd=str(project))
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        command, launcher, cwd = json.loads(r.stdout)
        self.assertEqual(Path(launcher).resolve(),
                         (profile / "node_modules/wallaby-memory/bin/wallaby-memory.js").resolve())
        self.assertEqual(Path(cwd).resolve(), project.resolve())
        # The command the row builds answers an MCP handshake.
        server = subprocess.Popen([command, launcher, "serve"], cwd=cwd, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"}}}) + "\n")
            server.stdin.flush()
            reply = json.loads(server.stdout.readline())
        finally:
            server.stdin.close()
            server.wait(timeout=30)
            server.stdout.close()
            server.stderr.close()
        self.assertEqual(reply["result"]["serverInfo"]["name"], "wallaby-memory-mcp")


if __name__ == "__main__":
    unittest.main()
