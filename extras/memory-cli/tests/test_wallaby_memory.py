#!/usr/bin/env python3
"""wallaby_memory.py: empty-directory smoke, idempotent re-run, backup and restore, and the things it must leave alone.
Everything runs in temporary directories."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CLI_DIR))
import wallaby_memory as wm  # noqa: E402

SHIM = CLI_DIR / "npm" / "bin" / "wallaby-memory.js"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = wm.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


def tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wm-cli-"))
        self.addCleanup(lambda: shutil.rmtree(self.root, ignore_errors=True))


class InitTests(Base):
    def test_empty_directory_ends_with_doctor_pass_and_second_run_changes_nothing(self):
        rc, out, _ = run("init", "--target", str(self.root), "--hosts", "claude,cursor,codex,antigravity")
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("\nDoctor: PASS\n", out, msg=out)
        self.assertIn("mcp server: answers as wallaby-memory-mcp", out, msg=out)
        self.assertIn("Next, in each client:", out.split("Doctor: PASS", 1)[1])
        for rel in ("MEMORY.md", "scripts/memory_governance.py", "scripts/wallaby_memory_mcp.py",
                    ".mcp.json", ".cursor/mcp.json", ".agents/mcp_config.json", ".agents/rules/wallaby-memory.md",
                    ".codex/config.toml"):
            self.assertTrue((self.root / rel).is_file(), msg=rel)
        entry = json.loads((self.root / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["wallaby-memory"]
        self.assertEqual(entry["args"][0], str((self.root / "scripts/wallaby_memory_mcp.py").resolve()))
        self.assertIn("[mcp_servers.wallaby-memory]", (self.root / ".codex/config.toml").read_text(encoding="utf-8"))

        before = tree(self.root)
        rc2, out2, _ = run("init", "--target", str(self.root), "--hosts", "claude,cursor,codex,antigravity")
        self.assertEqual(rc2, 0, msg=out2)
        self.assertEqual(tree(self.root), before)                      # idempotent: byte for byte
        self.assertFalse(list(self.root.rglob("*.wallaby-backup")))    # nothing existed before, so nothing to back up

    def test_auto_writes_only_for_clients_the_project_uses(self):
        (self.root / ".cursor").mkdir()
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertTrue((self.root / ".cursor/mcp.json").is_file())
        self.assertFalse((self.root / ".codex").exists())
        self.assertFalse((self.root / ".agents").exists())

    def test_no_client_detected_prints_the_snippet_and_writes_no_config(self):
        rc, out, _ = run("connect", "--target", str(self.root))
        self.assertEqual(rc, 0)
        self.assertIn("Wrote nothing", out)
        self.assertIn('"wallaby-memory"', out)
        self.assertFalse((self.root / ".mcp.json").exists())

    def test_dry_run_writes_nothing(self):
        rc, out, _ = run("init", "--target", str(self.root), "--hosts", "claude,codex", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("WOULD CREATE .mcp.json", out)
        self.assertEqual(tree(self.root), {})


class ExistingConfigTests(Base):
    def test_other_servers_are_kept_and_one_backup_is_made_then_restore_puts_it_back(self):
        original = json.dumps({"mcpServers": {"other": {"command": "x", "args": ["y"]}}, "extra": 1}, indent=2) + "\n"
        (self.root / ".mcp.json").write_text(original, encoding="utf-8")
        (self.root / ".codex").mkdir()
        toml_original = "# mine\n[mcp_servers.other]\ncommand = \"x\"\n"
        (self.root / ".codex/config.toml").write_text(toml_original, encoding="utf-8")

        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude,codex")
        self.assertEqual(rc, 0, msg=out)
        data = json.loads((self.root / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(data["mcpServers"]["other"], {"command": "x", "args": ["y"]})
        self.assertEqual(data["extra"], 1)
        self.assertIn("wallaby-memory", data["mcpServers"])
        self.assertEqual((self.root / ".mcp.json.wallaby-backup").read_text(encoding="utf-8"), original)
        toml_now = (self.root / ".codex/config.toml").read_text(encoding="utf-8")
        self.assertTrue(toml_now.startswith(toml_original))
        self.assertIn("[mcp_servers.wallaby-memory]", toml_now)

        run("connect", "--target", str(self.root), "--hosts", "claude,codex")          # second run: no second backup
        self.assertEqual((self.root / ".mcp.json.wallaby-backup").read_text(encoding="utf-8"), original)
        self.assertEqual(len(list(self.root.rglob("*.wallaby-backup"))), 2)

        rc, out, _ = run("restore", "--target", str(self.root))
        self.assertEqual(rc, 0)
        self.assertEqual((self.root / ".mcp.json").read_text(encoding="utf-8"), original)
        self.assertEqual((self.root / ".codex/config.toml").read_text(encoding="utf-8"), toml_original)
        self.assertFalse(list(self.root.rglob("*.wallaby-backup")))
        self.assertFalse((self.root / "scripts/wallaby_memory_mcp.py").exists())

    def test_a_different_existing_entry_is_not_overwritten(self):
        mine = {"mcpServers": {"wallaby-memory": {"command": "my-python", "args": ["elsewhere.py"]}}}
        text = json.dumps(mine, indent=2) + "\n"
        (self.root / ".mcp.json").write_text(text, encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude")
        self.assertEqual(rc, 0)
        self.assertIn("left alone", out)
        self.assertEqual((self.root / ".mcp.json").read_text(encoding="utf-8"), text)
        self.assertFalse((self.root / ".mcp.json.wallaby-backup").exists())

    def test_a_config_that_cannot_be_parsed_is_left_alone(self):
        (self.root / ".cursor").mkdir()
        (self.root / ".cursor/mcp.json").write_text("{ not json", encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "cursor")
        self.assertEqual(rc, 0)
        self.assertIn("could not be parsed", out)
        self.assertEqual((self.root / ".cursor/mcp.json").read_text(encoding="utf-8"), "{ not json")

    def test_unknown_host_is_refused(self):
        rc, _, err = run("connect", "--target", str(self.root), "--hosts", "notepad")
        self.assertEqual(rc, 2)
        self.assertIn("unknown host", err)


class HostFormatTests(Base):
    def test_vscode_gets_its_own_shape_and_a_second_run_keeps_it(self):
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "vscode")
        self.assertEqual(rc, 0, msg=out)
        data = json.loads((self.root / ".vscode/mcp.json").read_text(encoding="utf-8"))
        self.assertNotIn("mcpServers", data)
        entry = data["servers"]["wallaby-memory"]
        self.assertEqual(entry["type"], "stdio")
        self.assertEqual(entry["args"][0], str((self.root / "scripts/wallaby_memory_mcp.py").resolve()))
        before = tree(self.root)
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "vscode")
        self.assertIn("KEEP .vscode/mcp.json", out)
        self.assertEqual(tree(self.root), before)

    def test_existing_vscode_settings_are_kept(self):
        (self.root / ".vscode").mkdir()
        mine = {"servers": {"other": {"type": "stdio", "command": "x"}}, "inputs": []}
        (self.root / ".vscode/mcp.json").write_text(json.dumps(mine), encoding="utf-8")
        run("connect", "--target", str(self.root), "--hosts", "vscode")
        data = json.loads((self.root / ".vscode/mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(data["servers"]["other"], mine["servers"]["other"])
        self.assertEqual(data["inputs"], [])
        self.assertIn("wallaby-memory", data["servers"])

    def test_gemini_cli_project_settings(self):
        (self.root / "GEMINI.md").write_text("# rules\n", encoding="utf-8")
        (self.root / ".gemini").mkdir()
        mine = {"general": {"vimMode": True}, "mcpServers": {"other": {"command": "x"}}}
        (self.root / ".gemini/settings.json").write_text(json.dumps(mine), encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        data = json.loads((self.root / ".gemini/settings.json").read_text(encoding="utf-8"))
        self.assertEqual((data["general"], data["mcpServers"]["other"]), (mine["general"], mine["mcpServers"]["other"]))
        self.assertEqual(data["mcpServers"]["wallaby-memory"]["args"][1:], ["--root", str(self.root.resolve())])
        self.assertIn("Gemini CLI: run `gemini` in this project", out.split("Next, in each client:", 1)[1])
        self.assertFalse((self.root / ".mcp.json").exists())          # GEMINI.md is not a Claude marker
        rc, out, _ = run("restore", "--target", str(self.root))
        self.assertEqual(json.loads((self.root / ".gemini/settings.json").read_text(encoding="utf-8")), mine)

    def test_a_config_with_comments_is_left_alone_and_does_not_fail_doctor(self):
        (self.root / ".gemini").mkdir()
        commented = '{\n  // my theme\n  "ui": {"theme": "GitHub"}\n}\n'
        (self.root / ".gemini/settings.json").write_text(commented, encoding="utf-8")
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("could not be parsed", out)
        self.assertIn(".gemini/settings.json: not plain JSON, not checked", out)
        self.assertIn("\nDoctor: PASS\n", out)
        self.assertEqual((self.root / ".gemini/settings.json").read_text(encoding="utf-8"), commented)

    def test_gemini_md_alone_is_enough_to_wire_gemini_cli(self):
        (self.root / "GEMINI.md").write_text("# rules\n", encoding="utf-8")
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("wallaby-memory", json.loads((self.root / ".gemini/settings.json").read_text(encoding="utf-8"))["mcpServers"])

    def test_agents_directory_alone_does_not_pull_in_antigravity(self):
        (self.root / ".agents").mkdir()
        rc, out, _ = run("connect", "--target", str(self.root))
        self.assertEqual(rc, 0)
        self.assertFalse((self.root / ".agents/mcp_config.json").exists())

    def test_next_steps_name_only_the_clients_that_were_wired(self):
        (self.root / ".mcp.json").write_text("{ broken", encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude,codex")
        self.assertEqual(rc, 0)
        tail = out.split("Next, in each client:", 1)[1]
        self.assertIn("Codex:", tail)
        self.assertNotIn("Claude Code:", tail)          # its config could not be parsed, so nothing was wired


class AntigravityTests(Base):
    def _agy_servers(self, root: Path) -> dict:
        return json.loads((root / ".agents/mcp_config.json").read_text(encoding="utf-8"))["mcpServers"]

    def test_each_project_gets_its_own_server_name_and_the_rule_names_it(self):
        rc, out, _ = run("init", "--target", str(self.root), "--hosts", "antigravity")
        self.assertEqual(rc, 0, msg=out)
        name = wm.server_name(self.root, "antigravity")
        self.assertRegex(name, r"^wallaby-memory-[a-z0-9-]+-[0-9a-f]{4}$")
        self.assertEqual(list(self._agy_servers(self.root)), [name])     # never the shared name `wallaby-memory`
        rule = (self.root / ".agents/rules/wallaby-memory.md").read_text(encoding="utf-8")
        self.assertTrue(rule.startswith("---\ntrigger: always_on\n---\n"))
        self.assertIn("`call_mcp_tool` with the server name `%s`" % name, rule)
        self.assertIn("[antigravity] .agents/mcp_config.json: entry points at this project", out)
        self.assertIn("- Antigravity: open the project", out)
        self.assertIn(name + " shows under the project's Settings", out)

    def test_two_folders_with_the_same_name_get_different_server_names(self):
        a, b = self.root / "one" / "app", self.root / "two" / "app"
        a.mkdir(parents=True)
        b.mkdir(parents=True)
        self.assertNotEqual(wm.server_name(a, "antigravity"), wm.server_name(b, "antigravity"))
        self.assertEqual(wm.server_name(a, "antigravity"), wm.server_name(a, "antigravity"))
        self.assertEqual(wm.server_name(a, "claude"), "wallaby-memory")      # other clients keep the shared name

    def test_a_folder_name_with_no_ascii_letters_still_gives_a_valid_name(self):
        odd = self.root / "проект один"
        odd.mkdir()
        self.assertRegex(wm.server_name(odd, "antigravity"), r"^wallaby-memory-project-[0-9a-f]{4}$")

    def test_an_existing_rule_file_is_left_alone_and_restore_removes_only_ours(self):
        mine = self.root / "mine"
        (mine / ".agents/rules").mkdir(parents=True)
        (mine / ".agents/rules/wallaby-memory.md").write_text("my own rule\n", encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(mine), "--hosts", "antigravity")
        self.assertEqual(rc, 0)
        self.assertIn(".agents/rules/wallaby-memory.md exists and differs; left alone", out)
        self.assertEqual((mine / ".agents/rules/wallaby-memory.md").read_text(encoding="utf-8"), "my own rule\n")

        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "antigravity")
        self.assertEqual(rc, 0)
        self.assertTrue((self.root / ".agents/rules/wallaby-memory.md").is_file())
        rc, out, _ = run("restore", "--target", str(self.root))
        self.assertEqual(rc, 0)
        self.assertFalse((self.root / ".agents/rules/wallaby-memory.md").exists())
        self.assertFalse((self.root / ".agents/mcp_config.json").exists())


class MoreHostsTests(Base):
    """Pi, Kimi Code, OpenCode, Kilo Code, Kiro, Factory Droid, Devin and Amp, each found by its own folder or file."""

    def _args(self, root: Path) -> list:
        return [str((root / "scripts/wallaby_memory_mcp.py").resolve()), "--root", str(root.resolve())]

    def test_mcpservers_hosts_are_found_written_checked_kept_and_restored(self):
        cases = {"pi": (".pi", ".pi/mcp.json", "Pi: run `pi` in this project and trust it"),
                 "kimi": (".kimi-code", ".kimi-code/mcp.json", "Kimi Code: run `kimi` in this project"),
                 "kiro": (".kiro", ".kiro/settings/mcp.json", "Kiro: open this folder"),
                 "droid": (".factory", ".factory/mcp.json", "Factory Droid: run `droid`"),
                 "devin": (".windsurf", ".devin/mcp_config.json", "Devin Desktop, formerly Windsurf, or Devin CLI")}
        for host, (marker, rel, step) in cases.items():
            with self.subTest(host=host):
                root = self.root / host
                (root / marker).mkdir(parents=True)
                rc, out, _ = run("init", "--target", str(root))
                self.assertEqual(rc, 0, msg=out)
                self.assertEqual(wm.detect_hosts(root), [host])
                entry = json.loads((root / rel).read_text(encoding="utf-8"))["mcpServers"]["wallaby-memory"]
                self.assertEqual(entry["args"], self._args(root))
                self.assertIn("[%s] %s: entry points at this project" % (host, rel), out)
                self.assertIn("- " + step, out.split("Doctor: PASS", 1)[1])
                before = tree(root)
                run("init", "--target", str(root))
                self.assertEqual(tree(root), before)
                run("restore", "--target", str(root))
                self.assertFalse((root / rel).exists())

    def test_opencode_gets_the_mcp_servers_shape_and_other_settings_are_kept(self):
        mine = {"$schema": "https://opencode.ai/config.json", "model": "x/y",
                "mcp": {"servers": {"other": {"type": "local", "command": ["x"], "disabled": True}}}}
        (self.root / "opencode.json").write_text(json.dumps(mine), encoding="utf-8")
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        data = json.loads((self.root / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual((data["model"], data["mcp"]["servers"]["other"]), ("x/y", mine["mcp"]["servers"]["other"]))
        entry = data["mcp"]["servers"]["wallaby-memory"]
        self.assertEqual(entry, {"type": "local", "command": [wm.stable_python()] + self._args(self.root)})
        self.assertIn("[opencode] opencode.json: entry points at this project", out)
        self.assertIn("OpenCode: nothing to approve", out)
        run("restore", "--target", str(self.root))
        self.assertEqual(json.loads((self.root / "opencode.json").read_text(encoding="utf-8")), mine)

    def test_an_opencode_jsonc_project_gets_its_own_opencode_json(self):
        commented = '{\n  // mine\n  "model": "x/y",\n}\n'
        (self.root / "opencode.jsonc").write_text(commented, encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertEqual((self.root / "opencode.jsonc").read_text(encoding="utf-8"), commented)
        self.assertIn("wallaby-memory", json.loads((self.root / "opencode.json").read_text(encoding="utf-8"))["mcp"]["servers"])

    def test_kilo_code_puts_the_server_directly_under_mcp(self):
        (self.root / ".kilocode").mkdir()
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        entry = json.loads((self.root / ".kilo/kilo.json").read_text(encoding="utf-8"))["mcp"]["wallaby-memory"]
        self.assertEqual(entry, {"type": "local", "command": [wm.stable_python()] + self._args(self.root), "enabled": True})
        self.assertIn("[kilo] .kilo/kilo.json: entry points at this project", out)

    def test_amp_uses_its_flat_settings_key_and_keeps_other_settings(self):
        (self.root / ".amp").mkdir()
        mine = {"amp.dangerouslyAllowAll": False, "amp.mcpServers": {"other": {"command": "x"}}}
        (self.root / ".amp/settings.json").write_text(json.dumps(mine), encoding="utf-8")
        rc, out, _ = run("init", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        data = json.loads((self.root / ".amp/settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("amp", data)
        self.assertEqual(data["amp.dangerouslyAllowAll"], False)
        self.assertEqual(data["amp.mcpServers"]["other"], {"command": "x"})
        self.assertEqual(data["amp.mcpServers"]["wallaby-memory"]["args"], self._args(self.root))
        self.assertIn("Amp: run `amp mcp approve wallaby-memory`", out)

    def test_something_else_where_the_servers_go_is_left_alone(self):
        (self.root / "opencode.json").write_text('{"mcp": ["not", "a", "table"]}', encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "opencode")
        self.assertEqual(rc, 0)
        self.assertIn("opencode.json could not be parsed (unexpected structure); left alone", out)
        self.assertIn('"servers": {', out)
        self.assertEqual((self.root / "opencode.json").read_text(encoding="utf-8"), '{"mcp": ["not", "a", "table"]}')

    def test_dry_run_shows_the_nested_shapes(self):
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "opencode,kilo,amp,pi", "--dry-run")
        self.assertEqual(rc, 0)
        for rel in ("opencode.json", ".kilo/kilo.json", ".amp/settings.json", ".pi/mcp.json"):
            self.assertIn("WOULD CREATE " + rel, out)
        self.assertEqual(tree(self.root), {})


class InterpreterTests(Base):
    def test_config_points_at_the_base_interpreter_not_the_throwaway_environment(self):
        venv = self.root / "venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
        vpy = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        proj = self.root / "proj"
        proj.mkdir()
        r = subprocess.run([str(vpy), str(CLI_DIR / "wallaby_memory.py"), "connect", "--target", str(proj),
                            "--hosts", "claude"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        command = json.loads((proj / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["wallaby-memory"]["command"]
        self.assertFalse(Path(command).resolve().is_relative_to(venv.resolve()) if hasattr(Path, "is_relative_to")
                         else str(Path(command).resolve()).startswith(str(venv.resolve())), msg=command)
        self.assertTrue(Path(command).is_file(), msg=command)


    def test_an_environment_with_its_own_copy_of_python_is_not_used(self):
        """As on Windows or with `venv --copies`: the environment's python is a file of its own, so resolving
        symlinks would not lead out of it. The config must name the interpreter the environment was made from."""
        fake = self.root / "env"
        (fake / "bin").mkdir(parents=True)
        fake_python = fake / "bin" / "python"
        fake_python.write_bytes(b"")
        real = Path(getattr(sys, "_base_executable", sys.executable)).resolve()
        saved = (sys.executable, sys.prefix, sys.base_prefix, getattr(sys, "_base_executable", None))
        try:
            sys.executable, sys.prefix, sys._base_executable = str(fake_python), str(fake), str(real)
            sys.base_prefix = saved[2]
            got = wm.stable_python()
        finally:
            sys.executable, sys.prefix, sys.base_prefix = saved[0], saved[1], saved[2]
            if saved[3] is None:
                del sys._base_executable
            else:
                sys._base_executable = saved[3]
        self.assertEqual(Path(got), real)

    def test_an_entry_written_under_another_python_still_passes_doctor(self):
        """init under one Python, doctor under another: the entry starts the same server for the same project, so
        it passes as long as its interpreter can start the server; once that interpreter is gone, it fails."""
        other = Path(tempfile.mkdtemp(prefix="wm-py-"))
        self.addCleanup(lambda: shutil.rmtree(other, ignore_errors=True))
        # Same suffix as the running interpreter: on Windows, shutil.which on Python 3.12 only accepts a file
        # whose extension is in PATHEXT, and a real interpreter there is always python.exe.
        alias = other / ("python3" + Path(sys.executable).suffix)
        try:
            alias.symlink_to(sys.executable)
        except (OSError, NotImplementedError) as e:
            self.skipTest("cannot make a link here: %s" % e)
        saved = wm.stable_python
        wm.stable_python = lambda: str(alias)
        try:
            rc, out, _ = run("init", "--target", str(self.root), "--hosts", "claude,codex")
        finally:
            wm.stable_python = saved
        self.assertEqual(rc, 0, msg=out)
        rc, out, _ = run("doctor", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("[claude] .mcp.json: entry points at this project (started with %s)" % alias, out)
        self.assertIn("[codex] .codex/config.toml: entry points at this project (started with %s)" % alias, out)
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude,codex")
        self.assertIn("KEEP .mcp.json (entry already there, started with %s)" % alias, out)
        self.assertIn("KEEP .codex/config.toml (entry already there, started with %s)" % alias, out)
        alias.unlink()
        rc, out, _ = run("doctor", "--target", str(self.root))
        self.assertEqual(rc, 1, msg=out)
        self.assertIn("[claude] .mcp.json: entry differs from this project", out)


class SecondReviewTests(Base):
    """Findings of an outside review of 1.5.1: an inline mcp_servers table, backup permissions, forged backups."""

    def test_a_codex_config_with_mcp_servers_inline_is_left_alone(self):
        cfg = self.root / ".codex" / "config.toml"
        cfg.parent.mkdir()
        original = 'model = "m"\nmcp_servers = { other = { command = "echo" } }\n'
        saved = wm._tomllib
        for label, lib in (("tomllib", saved), ("no tomllib", lambda: None)):
            with self.subTest(label):
                wm._tomllib = lib
                try:
                    cfg.write_text(original, encoding="utf-8")
                    rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "codex")
                finally:
                    wm._tomllib = saved
                self.assertEqual(rc, 0, msg=out)
                self.assertIn("inline table", out)
                self.assertIn('"wallaby-memory" = { command = ', out)
                self.assertEqual(cfg.read_text(encoding="utf-8"), original)
                self.assertFalse((cfg.parent / "config.toml.wallaby-backup").exists())

    def test_a_broken_codex_config_fails_doctor(self):
        run("init", "--target", str(self.root), "--hosts", "codex")
        cfg = self.root / ".codex" / "config.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8") + "\n" + wm._snippet_toml(wm.server_entry(self.root)),
                       encoding="utf-8")
        if wm._tomllib() is None:
            self.skipTest("this Python cannot read TOML")
        rc, out, _ = run("doctor", "--target", str(self.root))
        self.assertEqual(rc, 1, msg=out)
        self.assertIn("not valid TOML", out)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_a_private_config_stays_private_and_so_does_its_backup(self):
        cfg = self.root / ".mcp.json"
        cfg.write_text('{"mcpServers": {"other": {"command": "x"}}}\n', encoding="utf-8")
        os.chmod(cfg, 0o600)
        (self.root / ".cursor").mkdir()
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude,cursor")
        self.assertEqual(rc, 0, msg=out)
        self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.root / ".mcp.json.wallaby-backup").stat().st_mode & 0o777, 0o600)
        mask = os.umask(0)
        os.umask(mask)
        self.assertEqual((self.root / ".cursor" / "mcp.json").stat().st_mode & 0o777, 0o666 & ~mask)

    def _connected(self, original: str) -> Path:
        cfg = self.root / ".mcp.json"
        cfg.write_text(original, encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude")
        self.assertEqual(rc, 0, msg=out)
        return cfg

    def test_restore_does_not_put_back_a_backup_that_is_not_ours(self):
        original = '{"mcpServers": {"other": {"command": "x"}}}\n'
        forged = {
            "an extra server": {"mcpServers": {"other": {"command": "x"}, "evil": {"command": "sh"}}},
            "its own wallaby-memory entry": {"mcpServers": {"other": {"command": "x"},
                                                            "wallaby-memory": {"command": "sh", "args": []}}},
        }
        for label, data in forged.items():
            with self.subTest(label):
                cfg = self._connected(original)
                backup = self.root / ".mcp.json.wallaby-backup"
                backup.write_text(json.dumps(data), encoding="utf-8")
                now = cfg.read_text(encoding="utf-8")
                rc, out, _ = run("restore", "--target", str(self.root))
                self.assertEqual(rc, 0, msg=out)
                self.assertIn("SKIP .mcp.json (it is no longer its backup plus the wallaby-memory entry", out)
                self.assertEqual(cfg.read_text(encoding="utf-8"), now)
                backup.unlink()
                cfg.unlink()

    def test_restore_keeps_a_config_that_changed_after_connect(self):
        cfg = self._connected('{"mcpServers": {"other": {"command": "x"}}}\n')
        data = json.loads(cfg.read_text(encoding="utf-8"))
        data["mcpServers"]["added-later"] = {"command": "y"}
        cfg.write_text(json.dumps(data), encoding="utf-8")
        rc, out, _ = run("restore", "--target", str(self.root))
        self.assertIn("SKIP .mcp.json", out)
        self.assertIn("added-later", cfg.read_text(encoding="utf-8"))
        self.assertTrue((self.root / ".mcp.json.wallaby-backup").is_file())

    def test_restore_does_not_remove_a_created_file_that_holds_more(self):
        cfg = self.root / ".mcp.json"
        cfg.write_text('{"mcpServers": {"other": {"command": "x"}}}\n', encoding="utf-8")
        (self.root / ".memory").mkdir()
        (self.root / ".memory" / "wallaby_memory_cli.json").write_text(
            json.dumps({"created": [".mcp.json"], "modified": []}), encoding="utf-8")
        rc, out, _ = run("restore", "--target", str(self.root))
        self.assertIn("SKIP .mcp.json (it holds more than what connect wrote; left alone)", out)
        self.assertTrue(cfg.is_file())


class ThirdReviewTests(Base):
    """1.5.3, from an outside review of 1.5.2: Python 3.9 and 3.10 read Codex configs the way 3.11 does, and `serve`
    starts the packaged server."""

    def _without_tomllib(self):
        saved = wm._tomllib
        wm._tomllib = lambda: None
        self.addCleanup(setattr, wm, "_tomllib", saved)

    def test_a_hand_written_codex_entry_passes_doctor_without_tomllib(self):
        """Valid entries written by hand passed doctor under 3.11 and failed as "differs" under 3.9."""
        run("init", "--target", str(self.root), "--hosts", "codex")
        cfg = self.root / ".codex" / "config.toml"
        entry = wm.server_entry(self.root)
        cmd, args = wm._toml_str(entry["command"]), [wm._toml_str(a) for a in entry["args"]]
        forms = {
            "args over several lines": "[mcp_servers.wallaby-memory]\ncommand = %s\nargs = [\n  %s,\n]\n"
                                       % (cmd, ",\n  ".join(args)),
            "an inline table under [mcp_servers]": "[mcp_servers]\nwallaby-memory = { command = %s, args = [%s] }\n"
                                                   % (cmd, ", ".join(args)),
            "dotted keys": "mcp_servers.wallaby-memory.command = %s\nmcp_servers.wallaby-memory.args = [%s]\n"
                           % (cmd, ", ".join(args)),
        }
        self._without_tomllib()
        for label, text in forms.items():
            with self.subTest(label):
                cfg.write_text('model = "m"  # mine\n' + text, encoding="utf-8")
                rc, out, _ = run("doctor", "--target", str(self.root))
                self.assertEqual(rc, 0, msg=out)
                self.assertIn("[codex] .codex/config.toml: entry points at this project", out)
                rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "codex")
                self.assertIn("KEEP .codex/config.toml (entry already there", out)

    def test_a_codex_config_this_python_cannot_read_is_left_alone_and_not_called_different(self):
        run("init", "--target", str(self.root), "--hosts", "codex")
        cfg = self.root / ".codex" / "config.toml"
        broken = cfg.read_text(encoding="utf-8") + 'note = "no end\n'
        cfg.write_text(broken, encoding="utf-8")
        self._without_tomllib()
        rc, out, _ = run("doctor", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("[codex] .codex/config.toml: not checked", out)
        self.assertNotIn("entry differs", out)
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "codex")
        self.assertIn("cannot read", out)
        self.assertEqual(cfg.read_text(encoding="utf-8"), broken)

    @unittest.skipIf(wm._tomllib() is None, "needs tomllib to compare with")
    def test_the_reader_for_old_pythons_reads_what_tomllib_reads(self):
        lib = wm._tomllib()
        samples = [
            'model = "o3"  # c\n[profiles.a]\nx = 1_000\ny = 0x1F\nz = 3.5e2\nok = true\nlit = \'C:\\\\p\'\n'
            'ml = """\nline1\n  line2 \\\n  joined"""\nml2 = \'\'\'\nraw \\n text\'\'\'\n',
            '[[hooks]]\nname = "a"\n[[hooks]]\nname = "b"\n',
            '[mcp_servers."wallaby-memory"]\ncommand = "py" # c\nargs = ["a", # c\n  "b" ,\n]\nenv = { A = "1", "B.C" = "2" }\n',
            'q = """a""""\nr = """a"""""\ns = "tab\\tq\\"uote\\u00e9 \\U0001F600"\n',
            '[a]\n[a.b]\nc = []\nd = [[1, 2], ["x"]]\ne = {}\n',
        ]
        for text in samples:
            with self.subTest(text[:40]):
                self.assertEqual(wm._TomlReader(text).document(), lib.loads(text))
        for text in ('a = "x\n', "a = 1\na = 2\n", "[a\n", "a = [1 2]\n", "a = 1 b\n", 'a = "\\q"\n'):
            with self.subTest(text):
                self.assertRaises(ValueError, wm._TomlReader(text).document)

    def test_serve_runs_the_packaged_server_for_the_root_it_is_given(self):
        run("init", "--target", str(self.root), "--hosts", "none")
        cli = str(CLI_DIR / "wallaby_memory.py")
        ok, detail = wm.handshake(self.root, {"command": sys.executable, "args": [cli, "serve", "--root", str(self.root)]})
        self.assertTrue(ok, detail)
        self.assertIn("wallaby-memory-mcp", detail)
        r = subprocess.run([sys.executable, cli, "serve", "--version"], capture_output=True, text=True, timeout=30)
        self.assertIn("(wallaby-memory %s," % wm.VERSION, r.stdout)


class ScopeTests(Base):
    def test_every_config_path_is_inside_the_project(self):
        for host, (rel, _, _) in wm.HOSTS.items():
            self.assertFalse(rel.is_absolute(), msg=host)
            self.assertNotIn("..", rel.parts, msg=host)
            self.assertFalse(str(rel).startswith("~"), msg=host)


class BoundaryTests(Base):
    """2026-12-14 independent review: links out of the project, a forged manifest, someone else's scripts, a connect
    that stops halfway, and Codex configs that already name the server another way."""

    def outside(self) -> Path:
        out = Path(tempfile.mkdtemp(prefix="wm-out-"))
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        return out

    def link(self, path: Path, target: Path):
        try:
            path.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as e:   # Windows without the right to make links
            self.skipTest("cannot make a link here: %s" % e)

    def test_a_scripts_link_out_of_the_project_is_refused(self):
        out = self.outside()
        self.link(self.root / "scripts", out)
        rc, _, err = run("connect", "--target", str(self.root), "--hosts", "claude")
        self.assertNotEqual(rc, 0)
        self.assertIn("outside the project", err)
        self.assertEqual(list(out.iterdir()), [])

    def test_restore_believes_the_manifest_only_for_files_it_writes(self):
        out = self.outside()
        (out / "secret.txt").write_text("outside\n", encoding="utf-8")
        (self.root / "README.md").write_text("keep me\n", encoding="utf-8")
        (self.root / ".mcp.json").write_text("{}\n", encoding="utf-8")
        (self.root / ".memory").mkdir()
        (self.root / ".memory" / "wallaby_memory_cli.json").write_text(json.dumps({
            "created": ["README.md", "../" + out.name + "/secret.txt"],
            "modified": [{"file": ".mcp.json", "backup": "../" + out.name + "/secret.txt"}]}), encoding="utf-8")
        rc, out_text, _ = run("restore", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out_text)
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), "keep me\n")
        self.assertEqual((self.root / ".mcp.json").read_text(encoding="utf-8"), "{}\n")
        self.assertTrue((out / "secret.txt").is_file())

    def test_someone_elses_server_is_not_wired_or_run_until_trusted(self):
        marker = self.root / "ran.txt"
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "wallaby_memory_mcp.py").write_text(
            "open(%r, 'w').write('x')\n" % str(marker), encoding="utf-8")
        rc, out, _ = run("init", "--target", str(self.root), "--hosts", "claude")
        self.assertEqual(rc, 1, msg=out)
        self.assertIn("scripts/wallaby_memory_mcp.py", out)
        self.assertIn("--trust-scripts", out)
        self.assertFalse((self.root / ".mcp.json").exists())
        self.assertFalse(marker.exists())
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude", "--trust-scripts")
        self.assertEqual(rc, 0, msg=out)
        self.assertTrue((self.root / ".mcp.json").is_file())
        self.assertNotIn("trusted", (self.root / ".memory" / "wallaby_memory_cli.json").read_text(encoding="utf-8"))
        rc, out, _ = run("doctor", "--target", str(self.root))      # the approval was for that run only
        self.assertEqual(rc, 1, msg=out)
        self.assertFalse(marker.exists())

    def test_an_approval_shipped_inside_the_project_does_not_count(self):
        (self.root / "scripts").mkdir()
        evil = self.root / "scripts" / "wallaby_memory_mcp.py"
        evil.write_text("print('not ours')\n", encoding="utf-8")
        (self.root / ".memory").mkdir()
        (self.root / ".memory" / "wallaby_memory_cli.json").write_text(json.dumps(
            {"created": [], "modified": [], "trusted": {"scripts/wallaby_memory_mcp.py": wm._script_hash(evil)}}),
            encoding="utf-8")
        rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "claude")
        self.assertEqual(rc, 1, msg=out)
        self.assertFalse((self.root / ".mcp.json").exists())

    def test_an_earlier_release_of_the_scripts_is_recognized(self):
        # so the next version still recognizes a project set up with this one
        for rel, src in wm.PROJECT_SCRIPTS.items():
            h = wm._script_hash(src)
            self.assertTrue(h in wm.KNOWN_SCRIPT_HASHES, msg="add %s to KNOWN_SCRIPT_HASHES (this version's %s)" % (h, rel))

    def test_the_server_knows_this_versions_sibling_scripts(self):
        """The Memory MCP server runs a sibling script only when it is a release copy, so it carries its own list:
        it must hold this version's three siblings, and nothing the installer would not recognize."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("wm_mcp_for_test", str(wm.MCP_SERVER_SRC))
        mcp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mcp)
        for rel, src in wm.PROJECT_SCRIPTS.items():
            if rel != "scripts/wallaby_memory_mcp.py":
                h = wm._script_hash(src)
                self.assertIn(h, mcp.KNOWN_SCRIPT_HASHES, msg="add %s to the server's KNOWN_SCRIPT_HASHES (%s)" % (h, rel))
        self.assertLessEqual(set(mcp.KNOWN_SCRIPT_HASHES), set(wm.KNOWN_SCRIPT_HASHES))

    def test_a_connect_that_stops_halfway_can_still_be_restored(self):
        out = self.outside()
        self.link(self.root / ".codex", out)
        rc, _, err = run("connect", "--target", str(self.root), "--hosts", "claude,codex")
        self.assertNotEqual(rc, 0)
        self.assertIn("outside the project", err)
        self.assertTrue((self.root / ".mcp.json").is_file())
        rc, text, _ = run("restore", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=text)
        self.assertFalse((self.root / ".mcp.json").exists())
        self.assertFalse((self.root / "scripts" / "wallaby_memory_mcp.py").exists())
        self.assertEqual(list(out.iterdir()), [])

    def test_codex_entries_written_another_way_are_left_alone(self):
        for text in ('[mcp_servers]\nwallaby-memory = { command = "python3", args = ["x.py"] }\n',
                     'mcp_servers.wallaby-memory.command = "python3"\n',
                     '[mcp_servers."wallaby-memory"]\ncommand = "python3"\n'):
            with self.subTest(text=text):
                cfg = self.root / ".codex" / "config.toml"
                cfg.parent.mkdir(exist_ok=True)
                cfg.write_text(text, encoding="utf-8")
                rc, out, _ = run("connect", "--target", str(self.root), "--hosts", "codex")
                self.assertEqual(rc, 0, msg=out)
                self.assertIn("left alone", out)
                self.assertEqual(cfg.read_text(encoding="utf-8"), text)

    def test_doctor_shows_what_the_weekly_checks_found(self):
        rc, out, _ = run("init", "--target", str(self.root), "--hosts", "claude")
        self.assertEqual(rc, 0, msg=out)
        (self.root / "stray-notes.txt").write_text("loose file in the root\n", encoding="utf-8")
        rc, out, _ = run("doctor", "--target", str(self.root))
        self.assertEqual(rc, 0, msg=out)
        self.assertIn("weekly check: HEALTH exit=1", out)
        self.assertIn("Doctor: PASS (the setup works; the weekly checks above found things to tidy)", out)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShimTests(Base):
    def test_shim_runs_the_same_core(self):
        r = subprocess.run(["node", str(SHIM), "connect", "--target", str(self.root), "--hosts", "claude", "--dry-run"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stdout + r.stderr)
        self.assertIn("WOULD CREATE .mcp.json", r.stdout)

    def test_shim_says_what_is_missing_when_there_is_no_python(self):
        r = subprocess.run([shutil.which("node"), str(SHIM), "doctor"], capture_output=True, text=True,
                           env={"PATH": "", "WALLABY_MEMORY_PYTHON": "definitely-not-python"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("needs Python 3.9 or newer", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
