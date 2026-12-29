#!/usr/bin/env python3
"""Tests for the 1.4.3 write path: write, events, id, route --record with verify, the audit baseline, and upgrades.

Every test builds a synthetic project in a temporary directory; nothing touches a real project.
Run: python3 -m unittest tests.test_stream   (from extras/memory-governance/)
"""
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[0] / "memory_governance.py"
sys.path.insert(0, str(CLI.parent))
import memory_governance as mg  # noqa: E402
REPO = HERE.parents[2]
TEMPLATES = REPO / "templates"
OLD_CLI_PATH = "extras/memory-governance/memory_governance.py"
PUBLISHED = {"1.4.0": "168335a", "1.4.2": "cc08db9", "1.4.3": "7e13bca", "1.4.4": "bfbc366"}   # the commits those releases were cut from
DAY = "2026-11-10"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="memory-stream-test-")
        self.root = Path(self.tmp.name)
        # Uninitialized fixtures keep their write locks outside the project.
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("WALLABY_MEMORY_")
                    and k not in mg.AGENT_ENV_NAMES and k not in ("OPENCODE", "CURSOR_AGENT", "GEMINI_WORKSPACE_DIR")
                    and not k.endswith(("_AI_SHELL_ID", "_AGENT_NAME", "_SESSION_ID", "_CONVERSATION_ID"))}
        # A developer's editor must not supply a parent for the environment-only fixtures.
        self.env.update(HOME=home.name, USERPROFILE=home.name, WALLABY_MEMORY_PROCESS_DETECTION="0")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, ok=True, env=None, cli=CLI):
        r = subprocess.run([sys.executable, str(cli), "--target", str(self.root), *args], text=True, capture_output=True,
                           env=dict(self.env, **(env or {})))
        if ok is True:
            self.assertEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        elif ok is not None:
            self.assertEqual(r.returncode, ok, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def js(self, *args, ok=True, env=None):
        return json.loads(self.cli(*args, "--json", ok=ok, env=env).stdout)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return p

    def read(self, rel):
        with open(self.root / rel, encoding="utf-8", newline="") as f:
            return f.read()

    def events(self):
        p = self.root / ".memory" / "events.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []

    def receipts(self):
        return [json.loads(x) for x in self.read(".memory/receipts.jsonl").splitlines() if x.strip()]

    def project(self, init=True):
        """The shipped templates, as a fresh install leaves them."""
        for name in ("NOW.md", "INDEX.md", "LOG.md", "MAP.md", "CAPABILITIES.md", "FAILURES.md"):
            self.write(name, (TEMPLATES / name).read_text(encoding="utf-8"))
        self.write("MEMORY.md", (REPO / "templates" / "v1" / "MEMORY.md").read_text(encoding="utf-8"))
        self.write("README.md", "# Demo\n\nWeekly check: `scripts/health_check.py`.\n")
        self.write("scripts/health_check.py", "print('ok')\n")
        if init:
            self.cli("init")
        return self.root

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in sorted(self.root.rglob("*")) if p.is_file()}


class EventTests(Base):
    def test_write_without_memory_dir_changes_one_file_and_creates_nothing_else(self):
        self.project(init=False)
        before = set(self.snapshot())
        out = self.js("write", "log", "Shipped the pricing page", "--date", DAY)
        self.assertEqual(out["events"], [])
        self.assertIn("event log off", out["note"])
        self.assertIn(f"- [{DAY}] Shipped the pricing page", self.read("LOG.md"))
        self.assertEqual(set(self.snapshot()), before)

    def test_each_write_is_one_event_with_actor_hash_and_chain(self):
        self.project()
        self.cli("write", "log", "first", "--date", DAY, "--actor", "claude-code")
        self.cli("write", "log", "second", "--date", DAY, env={"WALLABY_MEMORY_ACTOR": "kimi; rm -rf"})
        self.cli("write", "log", "third", "--date", DAY)
        rows = self.events()
        self.assertEqual([r["seq"] for r in rows], [1, 2, 3])
        self.assertEqual([r["actor"] for r in rows], ["claude", "kimirm-rf", "cli"])
        self.assertEqual([r.get("via") for r in rows], ["claude-code", None, None])
        self.assertEqual(rows[2]["sha256"], sha(self.root / "LOG.md"))
        self.assertEqual(rows[0]["prev"], "")
        lines = (self.root / ".memory/events.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(rows[1]["prev"], hashlib.sha256(lines[0].encode("utf-8")).hexdigest()[:16])
        self.assertEqual(self.cli("events", "verify").stdout.strip().splitlines()[-1], "EVENTS OK")

    def test_since_is_a_cursor(self):
        self.project()
        for word in ("one", "two", "three"):
            self.cli("write", "log", word, "--date", DAY)
        out = self.js("events", "list", "--since", "1")
        self.assertEqual([e["seq"] for e in out["events"]], [2, 3])
        self.assertNotIn("_raw", out["events"][0])
        self.assertEqual(self.js("events", "list", "--since", "3")["events"], [])

    def test_hand_edit_is_reported_then_adopted_and_never_fails_doctor(self):
        self.project()
        self.cli("write", "log", "one", "--date", DAY)
        with open(self.root / "LOG.md", "a", encoding="utf-8") as f:
            f.write("- [2026-11-10] typed by hand\n")
        st = self.js("events", "verify")
        self.assertEqual([(o["file"], o["state"]) for o in st["outside"]], [("LOG.md", "changed")])
        doctor = self.cli("doctor")
        self.assertIn("1 logged file(s) changed outside the write command: LOG.md", doctor.stdout)
        self.cli("events", "adopt", "--actor", "owner", "--note", "edited in the editor")
        self.assertEqual(self.js("events", "verify")["outside"], [])
        self.assertEqual((self.events()[-1]["event"], self.events()[-1]["actor"]), ("adopt", "owner"))
        self.assertIn("Nothing to adopt", self.cli("events", "adopt").stdout)

    def test_edited_or_removed_event_line_breaks_the_chain(self):
        self.project()
        for word in ("one", "two", "three"):
            self.cli("write", "log", word, "--date", DAY)
        path = self.root / ".memory/events.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
        r = self.cli("events", "verify", ok=1)
        self.assertIn("EVENTS BROKEN", r.stdout)
        self.assertIn("broken:", self.cli("doctor", ok=1).stdout)
        self.assertIn("broken", self.cli("events", "adopt", ok=2).stderr)

    def test_splits_and_map_sync_are_logged_so_they_do_not_look_like_hand_edits(self):
        self.project()
        log = "# LOG.md\n\n## 2026-11\n\n- [2026-11-02] nov\n\n## 2026-10\n\n- [2026-10-02] oct\n"
        self.write("LOG.md", log)
        self.cli("write", "log", "tracked", "--date", DAY)
        self.cli("map", "sync")
        self.cli("write", "map", "billing", "--keywords", "price, invoice", "--area", "Product and operations")
        tx = self.js("split", "volume", "auto", "--today", DAY, "--threshold", "10")[0]["tx"]
        self.assertEqual(self.js("events", "verify")["outside"], [])
        self.cli("split", "volume", "rollback", "--tx", tx)
        self.assertEqual(self.js("events", "verify")["outside"], [])
        kinds = {r["event"] for r in self.events()}
        self.assertTrue({"write.log", "map.sync", "split.volume", "split.volume.rollback"} <= kinds, kinds)


class AgentTests(Base):
    """One agent, one name, with nothing to set up: client names and AI_AGENT values map to the agent, the name it came in as stays in via."""

    def test_a_client_name_is_logged_under_its_agent(self):
        self.project()
        self.cli("write", "log", "by mcp", "--date", DAY, "--actor", "Claude-Code")
        self.cli("write", "log", "by script", "--date", DAY, "--actor", "claude")
        self.cli("write", "log", "someone new", "--date", DAY, "--actor", "my-bot")
        rows = self.events()
        self.assertEqual([(r["actor"], r.get("via")) for r in rows],
                         [("claude", "Claude-Code"), ("claude", None), ("my-bot", None)])
        who = self.js("events", "who")
        self.assertEqual([(a["agent"], a["events"]) for a in who["agents"]], [("claude", 2), ("my-bot", 1)])
        self.assertEqual(who["agents"][0]["came_as"], {"Claude-Code": 1, "claude": 1})
        self.assertEqual(who["unknown"], ["my-bot"])
        self.assertIn("NOTE not a known agent name: my-bot", self.cli("events", "who").stdout)
        self.assertEqual(self.cli("events", "verify").stdout.strip().splitlines()[-1], "EVENTS OK")

    def test_the_agent_is_read_from_the_environment_of_the_command(self):
        self.project()
        self.cli("write", "log", "agent shell", "--date", DAY, env={"AI_AGENT": "claude-code_2-1-347_agent"})
        self.cli("write", "log", "own variable", "--date", DAY, env={"CODEX_THREAD_ID": "t-1"})
        self.cli("write", "log", "unknown agent", "--date", DAY, env={"AI_AGENT": "devin@1"})
        self.cli("write", "log", "by hand", "--date", DAY)
        self.cli("write", "log", "named wins", "--date", DAY, "--actor", "kimi-code", env={"AI_AGENT": "claude-code"})
        self.cli("write", "log", "setting wins", "--date", DAY, env={"WALLABY_MEMORY_ACTOR": "ops", "CLAUDECODE": "1"})
        self.cli("write", "log", "mcp door", "--date", DAY, "--actor", "claude-code")
        rows = self.events()
        self.assertEqual([(r["actor"], r.get("via")) for r in rows],
                         [("claude", "claude-code_2-1-347_agent"), ("codex", None), ("devin", "devin@1"), ("cli", None),
                          ("kimi", "kimi-code"), ("ops", None), ("claude", "claude-code")])
        who = self.js("events", "who")
        self.assertEqual(who["agents"][0]["agent"], "claude")
        self.assertEqual(who["agents"][0]["came_as"], {"claude-code_2-1-347_agent": 1, "claude-code": 1})
        self.assertEqual(who["unknown"], ["devin", "ops"])
        listed = self.js("events", "list", "--actor", "claude-code")["events"]
        self.assertEqual([e["seq"] for e in listed], [1, 7])
        self.assertEqual(self.cli("events", "verify").stdout.strip().splitlines()[-1], "EVENTS OK")

    def test_detection_reads_names_only(self):
        self.assertIsNone(mg.detect_agent({}))
        self.assertIsNone(mg.detect_agent({"AI_AGENT": " gemini-cli ", "CLAUDECODE": "1"}))
        self.assertEqual(mg.detect_agent({"AI_AGENT": " gemini-cli ", "GEMINI_CLI": "1"}), "gemini-cli")
        self.assertEqual(mg.detect_agent({"AI_AGENT": "user@example.org", "CLAUDECODE": "1"}), "claude")
        self.assertIsNone(mg.detect_agent({"AI_AGENT": "codex-cli", "CODEX_THREAD_ID": "id",
                                           "XONE_AI_SHELL_ID": "a", "XTWO_AI_SHELL_ID": "b"}))
        self.assertEqual(mg.detect_agent({"CLAUDECODE": "1"}), "claude")
        self.assertEqual([mg.agent_name(n) for n in ("gemini-cli", "Cursor-CLI", "gpt_4o", "", None)],
                         ["gemini", "cursor", "gpt_4o", "", None])


class HostTests(Base):
    def identity(self, chain, env=None, **kwargs):
        parents = [(i + 100, s) for i, s in enumerate(chain)] + [(0, "")]
        with mock.patch.dict(os.environ, env or {}, clear=True), mock.patch.object(os, "getppid", return_value=42), \
                mock.patch.object(mg, "_parent_executable", side_effect=parents):
            result = mg.actor_identity(**kwargs)
            result.update(mg.actor_fields(result["actor"]))
            return result

    def test_nearest_host_beats_inherited_environment(self):
        outer = "/Applications/Cursor.app/Contents/MacOS/Electron"
        inner = "/opt/bin/opencode"
        env = {"CLAUDECODE": "1", "CODEX_THREAD_ID": "private"}
        self.assertEqual(self.identity(["/bin/sh", inner, outer], env),
                         {"actor": "opencode", "source": "process"})
        self.assertEqual(self.identity([outer, inner], env),
                         {"actor": "cursor", "source": "process", "via": "cursor-desktop"})
        self.assertEqual(self.identity([r"C:\Apps\WorkBuddy.exe"])["actor"], "WorkBuddy")
        self.assertEqual(self.identity(["/bin/codebuddy", "/Applications/WorkBuddy.app/Contents/MacOS/WorkBuddy"])["actor"],
                         "CodeBuddy")
        self.assertEqual(self.identity(["/bin/kimi-code", "/Applications/Kimi.app/Contents/MacOS/Kimi"]),
                         {"actor": "kimi", "source": "process", "via": "kimi-desktop"})
        self.assertEqual(self.identity(["/bin/kimi-code", inner, "/Applications/Kimi.app/Contents/MacOS/Kimi"])["via"],
                         "kimi-code")

    def test_executor_mcp_needs_host_evidence(self):
        self.assertEqual(self.identity(["/opt/bin/opencode"], client="Executor-MCP/1.0"),
                         {"actor": "opencode", "source": "process"})
        env = {"CODEBUDDY_SESSION_ID": "private", "WALLABY_MEMORY_PROCESS_DETECTION": "0"}
        self.assertEqual(self.identity([], env, client="executor-mcp"),
                         {"actor": "WorkBuddy", "source": "host_env"})
        self.assertIsNone(self.identity([], client="executor-mcp")["actor"])
        self.assertEqual(self.identity([], env, client="new-editor")["actor"], "new-editor")

    def test_probe_and_server_names_do_not_create_actors(self):
        self.assertIsNone(self.identity([], client="mcp-test-client")["actor"])
        env = {"GEMINI_CLI": "1"}
        self.assertEqual(self.identity([], env, client="mcp-test-client"),
                         {"actor": "gemini", "source": "host_env"})
        for client in ("grok-shell-check-public", "grok-shell-wallaby-memory"):
            self.assertEqual(self.identity([], env, client=client), {"actor": "grok", "source": "clientInfo"})
        self.assertEqual(self.identity([], env, client="other-shell-demo")["actor"], "other-shell-demo")

    def test_mcp_status_and_governance_event_agree_with_a_generic_handshake(self):
        self.project()
        server = runpy.run_path(str(REPO / "extras/memory-mcp/wallaby_memory_mcp.py"))
        mem = server["Memory"](str(self.root))
        env = dict(self.env, WALLABY_MEMORY_NO_NETWORK="1", WALLABY_MEMORY_PROCESS_DETECTION="1",
                   CODEX_THREAD_ID="private", CLAUDECODE="1")
        exe = "/Applications/WorkBuddy.app/Contents/MacOS/WorkBuddy"
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getppid", return_value=42), \
                mock.patch.dict(server["writer_identity"].__globals__, CLIENT="executor-mcp",
                                _parent_executable=lambda pid: (1, exe)):
            status = json.loads(server["t_status"](mem, {})[0])["identity"]
            self.assertEqual(status, {"actor": "WorkBuddy", "via": "workbuddy-desktop", "source": "process"})
            result, error = server["cli_write"](mem, ["log", "Checked"])
            self.assertIsNone(error)
            self.assertTrue(result)
        event = self.events()[-1]
        for key in ("actor", "via"):
            self.assertEqual(event[key], status[key])
        for detail in ("private", exe):
            self.assertNotIn(detail, json.dumps(event))

    def test_explicit_writer_and_handshake_skip_parent_lookup(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
                mg, "_parent_executable", side_effect=AssertionError("unexpected lookup")):
            self.assertEqual(mg.actor_identity(client="new-editor"), {"actor": "new-editor", "source": "clientInfo"})
            os.environ["WALLABY_MEMORY_ACTOR"] = "ops"
            self.assertEqual(mg.actor_identity(client="new-editor")["actor"], "ops")
            self.assertEqual(mg.actor_identity("alice", client="new-editor")["actor"], "alice")
            del os.environ["WALLABY_MEMORY_ACTOR"]
            os.environ.update(WALLABY_MEMORY_PROCESS_DETECTION="0", CLAUDECODE="1")
            self.assertEqual(mg.actor_identity(), {"actor": "claude", "source": "host_env"})

    def test_nested_service_and_unknown_editor(self):
        tail = "/Contents/Helpers/Browser.app/Contents/XPCServices/AgentRuntime.xpc/Contents/MacOS/AgentRuntime"
        path = "/Applications/DoubaoWork.app" + tail
        self.assertEqual(self.identity([path], {"DOUBAO_OFFICE_AGENT_NAME": "doubao_moa"}),
                         {"actor": "Doubao", "source": "process", "via": "DoubaoWork"})
        self.assertEqual(self.identity(["/Applications/Polar Desk.app" + tail])["actor"], "Polar-Desk")
        self.assertEqual(self.identity(["/Applications/OrbitWork.app/Contents/MacOS/OrbitWork"],
                                       {"ORBIT_OFFICE_AGENT_NAME": "orbit_123"})["actor"], "Orbit")
        self.assertEqual(self.identity(["/Applications/Orbital.app/Contents/MacOS/Orbital"],
                                       {"ORBIT_OFFICE_AGENT_NAME": "orbit_123"})["source"], "host_env")

    @unittest.skipIf(os.name == "nt", "macOS app paths need a POSIX filesystem")
    def test_ide_requires_both_builtin_signals_in_the_running_bundle(self):
        with mock.patch.object(Path, "home", return_value=self.root.resolve()):
            contents = self.root.resolve() / "Applications/Snow Editor.app/Contents"
            exe = str(contents / "MacOS/Electron")
            extensions = contents / "Resources/app/extensions"
            (extensions / "snow-mcp").mkdir(parents=True)
            self.assertIsNone(self.identity([exe])["actor"])
            (extensions / "snow-agent-host").mkdir()
            self.assertEqual(self.identity([exe])["actor"], "Snow-Editor")
            self.assertIsNone(self.identity([str(self.root / "other/Electron")])["actor"])

    def test_no_actor_from_noise_or_path_components(self):
        for path in ("/usr/bin/ssh-agent", "/usr/bin/gpg-agent", "/tmp/opencode/bin/python",
                     "/Applications/Text.app/Contents/MacOS/Electron", "/usr/bin/node",
                     "/Applications/Notes.app/Contents/Helpers/WorkBuddy.app/Contents/MacOS/Electron"):
            self.assertIsNone(self.identity([path])["actor"], path)
        for client in ("cli", "sdk", "mcp-client", "/home/user/test", r"C:\private\user", "person@example.org"):
            self.assertIsNone(self.identity([], client=client)["actor"], client)
        for name in ("SSH", "GPG", "USER", "SYSTEM", "TERM", "BUILD", "RUNNER"):
            self.assertIsNone(self.identity([], {name + "_AGENT": "1", name + "_SESSION_ID": "x"})["actor"])
        self.assertEqual(self.identity([], client="new-editor/2.3")["actor"], "new-editor")

    def test_unavailable_parent_and_ambiguous_signals(self):
        env = {"ORBIT_AGENT": "true", "ORBIT_SESSION_ID": "private"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getppid", return_value=42), \
                mock.patch.object(mg, "_parent_executable", side_effect=PermissionError):
            self.assertEqual(mg.actor_identity(), {"actor": "Orbit", "source": "host_env"})
            os.environ["CLAUDECODE"] = "1"
            self.assertIsNone(mg.actor_identity()["actor"])
        for env in ({"ORBIT_AGENT": "1"}, {"ORBIT_SESSION_ID": "private"},
                    {"ORBIT_AGENT": "false", "ORBIT_SESSION_ID": "private"}):
            self.assertIsNone(self.identity([], env)["actor"])

    def test_new_environment_signals_never_log_values(self):
        self.project()
        for env, actor in [
            ({"ORBIT_AGENT": "1", "ORBIT_SESSION_ID": "private"}, "Orbit"),
            ({"ORBIT_MODEL_ID": "private", "ORBIT_CONVERSATION_ID": "private"}, "Orbit"),
            ({"FINCHAGENT_SESSION_ID": "private"}, "Finchagent"),
            ({"AI_AGENT": "Orbit/2.3.1"}, "Orbit"),
            ({"GEMINI_WORKSPACE_DIR": "private"}, "gemini"),
            ({"CODEBUDDY_SESSION_ID": "private", "AI_AGENT": "CodeBuddy"}, "CodeBuddy"),
        ]:
            self.cli("write", "log", "Checked", env=env)
            self.assertEqual(self.events()[-1]["actor"], actor)
        self.assertNotIn("private", self.read(".memory/events.jsonl"))

    def test_cycle_and_depth_limit(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(os, "getppid", return_value=42):
            with mock.patch.object(mg, "_parent_executable", return_value=(42, "/bin/sh")) as get:
                self.assertIsNone(mg.actor_identity()["actor"])
                self.assertEqual(get.call_count, 1)
            with mock.patch.object(mg, "_parent_executable", side_effect=lambda pid: (pid + 1, "sh")) as get:
                self.assertIsNone(mg.actor_identity()["actor"])
                self.assertLessEqual(get.call_count, 16)

    @unittest.skipUnless(sys.platform in ("win32", "darwin", "linux"), "no native reader")
    def test_native_reader_for_this_interpreter(self):
        parent, path = mg._parent_executable(os.getpid())
        self.assertEqual(parent, os.getppid())
        # Apple's python3 launcher starts the interpreter inside Python.app.
        candidates = [Path(sys.executable)]
        if sys.platform == "darwin":
            candidates.append(Path(sys.base_prefix) / "Resources/Python.app/Contents/MacOS/Python")
        self.assertTrue(any(p.is_file() and p.samefile(path) for p in candidates), path)


class DocumentTests(Base):
    def setUp(self):
        super().setUp()
        self.project()
        self.path = "docs/plan.md"
        self.plan = self.write(self.path, "First draft\n")
        self.cli("write", "index", "Release plan", "--path", self.path, env={"WALLABY_MEMORY_MODEL": "indexer"})
        self.index = self.read("INDEX.md")

    def row(self, *args):
        return self.js("lookup", "--registry", "docs", "--query", self.path, *args)["rows"][0]

    def test_registration_is_not_authorship_and_reading_never_fills_a_missing_model(self):
        self.assertIsNone(self.row()["generation"])
        self.cli("write", "log", "Drafted", "--files", self.path)
        snap = self.snapshot()
        out = self.js("lookup", "--registry", "docs", "--query", "release plan", "--detail",
                      env={"WALLABY_MEMORY_MODEL": "reader", "WALLABY_MEMORY_REASONING_EFFORT": "high"})
        self.assertEqual(out["total"], 1)
        self.assertIsNone(out["rows"][0]["generation"])
        self.assertEqual(out["rows"][0]["generation_history"], [])
        self.assertEqual(snap, self.snapshot())

    def test_host_markers_and_new_clients_never_record_session_ids(self):
        before = self.snapshot()
        self.assertEqual(self.js("events", "whoami"), {"actor": None, "source": None})
        self.assertEqual(self.js("events", "whoami", env={"AI_AGENT": "person@example.org"})["actor"], None)
        self.assertEqual(self.snapshot(), before)
        for env, expected in [
            ({"OPENCODE": "1"}, "opencode"),
            ({"CURSOR_AGENT": "true"}, "cursor"),
            ({"TRAE_AI_SHELL_ID": "sensitive-session"}, "Trae"),
            ({"DOUBAO_OFFICE_AGENT_NAME": "doubao_moa"}, "Doubao"),
            ({"CODEX_SESSION_ID": "sensitive-session", "CODEX_THREAD_ID": "sensitive-session"}, "codex"),
            ({"NEWEDITOR_SESSION_ID": "sensitive-session", "NEWEDITOR_CONVERSATION_ID": "sensitive-session"}, "Neweditor"),
            ({"NEXTEDIT_SESSION_ID": "sensitive-session", "NEXTEDIT_CURRENT_MODEL_ID": "delta"}, "Nextedit"),
            ({"NEXTEDIT_SESSION_ID": "sensitive-session"}, "cli"),
            ({"NEXTEDIT_AGENT_NAME": "unrelated"}, "cli"),
            ({"OPENCODE": "1", "CURSOR_AGENT": "1"}, "cli"),
            ({"AI_AGENT": "my-runner", "OPENCODE": "1"}, "cli"),
            ({"AI_AGENT": "codex-cli", "CODEX_THREAD_ID": "x", "CODEX_CI": "1"}, "codex"),
            ({"AI_AGENT": "codex-cli", "OPENCODE": "1", "WALLABY_MEMORY_ACTOR": "kimi-code"}, "kimi"),
            ({"CLAUDECODE": "1", "TRAE_AI_SHELL_ID": "sensitive-session"}, "cli"),
        ]:
            self.cli("write", "log", "Checked", env=env)
            self.assertEqual(self.events()[-1]["actor"], expected)
        env = {"CODEBUDDY_SESSION_ID": "sensitive-session", "CODEBUDDY_CURRENT_MODEL_ID": "client/model"}
        self.assertEqual(self.js("events", "whoami", env=env), {"actor": "WorkBuddy", "source": "host_env"})
        self.cli("write", "log", "Drafted", "--files", self.path, env=env)
        report = self.row()["generation"]
        self.assertEqual((report["actor"], report["model_source"], report["model"]), ("WorkBuddy", "host_env", "client/model"))
        self.assertNotIn("sensitive-session", self.read(".memory/events.jsonl"))
        self.cli("write", "log", "Different client", "--files", self.path, "--actor", "other", env=env)
        self.assertNotIn("doc_generation", self.events()[-1])

    def test_history_ignores_unrelated_fields_and_broken_links(self):
        self.cli("write", "log", "Drafted", "--files", self.path, "--model", "alpha")
        rows = self.events()
        rows[-1]["doc_generation"][0]["prompt"] = "omit-this"
        rows[-1]["doc_generation"].append({"path": [42]})
        self.write(".memory/events.jsonl", "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
        self.assertNotIn("omit-this", json.dumps(self.row()))
        self.assertEqual(self.row()["generation"]["model"], "alpha")
        self.write(".memory/events.jsonl", self.read(".memory/events.jsonl").replace("Release plan", "Edited plan"))
        self.assertIsNone(self.row()["generation"])
        self.assertIn("events verify", self.js("lookup", "--registry", "docs")["history_warning"])

    def test_oversize_history_cannot_masquerade_as_an_unreported_revision(self):
        self.write(".memory/events.jsonl", "x" * (8 * 1024 * 1024 + 1))
        out = self.js("lookup", "--registry", "docs", "--query", self.path)
        self.assertIsNone(out["rows"][0]["generation"])
        self.assertIn("size", out["history_warning"])

    @unittest.skipIf(os.name == "nt", "POSIX link setup")
    def test_read_does_not_follow_a_linked_index_or_event_log(self):
        self.cli("write", "log", "Drafted", "--files", self.path, "--model", "alpha")
        events = self.root / ".memory/events.jsonl"
        events.rename(self.root / "moved.jsonl")
        events.symlink_to(self.root / "moved.jsonl")
        self.assertIsNone(self.row()["generation"])
        index = self.root / "INDEX.md"
        index.rename(self.root / "moved.md")
        index.symlink_to(self.root / "moved.md")
        self.assertEqual(self.js("lookup", "--registry", "docs")["total"], 0)

    def test_each_revision_keeps_its_first_report_across_retries_and_edits(self):
        env = {"AI_AGENT": "test-editor", "WALLABY_MEMORY_MODEL": "example/alpha-1",
               "WALLABY_MEMORY_REASONING_EFFORT": "high"}
        self.cli("write", "log", "Drafted", "--files", self.path + ",scripts/run.py," + self.path, env=env)
        self.assertEqual(len(self.events()[-1]["doc_generation"]), 1)
        first = self.row()["generation"]
        self.assertEqual((first["actor"], first["model"], first["reasoning_effort"]),
                         ("test-editor", "example/alpha-1", "high"))
        self.assertEqual((first["sha256"], first["model_source"]), (sha(self.plan), "reported_env"))
        self.cli("write", "log", "Reviewed", "--files", self.path, "--model", "reviewer", env=env)
        self.assertEqual(self.row()["generation"], first)
        self.assertNotIn("generation_history", self.row())
        self.write(self.path, "Revised\n")
        self.assertIsNone(self.row()["generation"])
        self.cli("write", "log", "Revised", "--files", self.path, "--model", "beta", "--actor", "other", env=env)
        current = self.row("--detail")
        self.assertEqual(current["generation_history"], [first])
        second = current["generation"]
        self.assertEqual((second["actor"], second["model"], second["model_source"]), ("other", "beta", "reported"))
        self.assertIsNone(second["reasoning_effort"])
        self.assertIsNone(second["effort_source"])
        self.assertEqual(self.read("INDEX.md"), self.index)
        self.assertEqual(self.read(self.path), "Revised\n")
        self.assertNotIn("alpha-1", self.read("LOG.md"))
        self.assertIn("EVENTS OK", self.cli("events", "verify").stdout)

    def test_close_and_batch_keep_the_last_five_other_versions(self):
        self.cli("write", "now", "Review the draft", "--pointer", self.path)
        self.cli("write", "close", "Final copy", "--match", "Review the draft", "--pointer", self.path, "--files", self.path,
                 "--model", "alpha", "--reasoning-effort", "low")
        self.assertEqual(self.row()["generation"]["reasoning_effort"], "low")
        for i in range(7):
            self.write(self.path, "version %d" % i)
            self.write("batch.jsonl", json.dumps({"face": "log", "text": "Revision %d" % i,
                                                  "files": [self.path], "model": "draft-%d" % i}))
            self.cli("write", "batch", "--file", str(self.root / "batch.jsonl"))
        row = self.row("--detail")
        self.assertEqual(row["generation"]["model"], "draft-6")
        self.assertEqual([x["model"] for x in row["generation_history"]], ["draft-%d" % i for i in range(5, 0, -1)])

    def test_only_delivered_documents_with_valid_metadata(self):
        for flags, env in [
            (["--dry-run"], {"WALLABY_MEMORY_MODEL": "unused"}),
            ([], {"WALLABY_MEMORY_MODEL": "unused", "WALLABY_MEMORY_PROVENANCE": "0"}),
            (["--model", "auto"], {}), (["--model", "sk-" + "A" * 30], {}),
            (["--model", "model\nprompt"], {}), (["--model", "user@example.org"], {}),
            (["--model", "x" * 100], {}), (["--reasoning-effort", "high"], {}),
        ]:
            self.cli("write", "log", "Testing", "--files", self.path, *flags, env=env)
        self.cli("write", "now", "New task", "--pointer", self.path, "--files", self.path,
                 env={"WALLABY_MEMORY_MODEL": "unused"})
        self.write("docs/unlisted.md", "Outside the index")
        self.cli("write", "log", "Unlisted", "--files", "docs/unlisted.md", "--model", "unused")
        self.assertFalse(any("doc_generation" in r for r in self.events()))
        self.assertIsNone(self.row()["generation"])

    def test_an_unsafe_or_missing_document_cannot_stop_a_log_write(self):
        names = ["docs/missing.md", "docs/private-key.md", "docs/.hidden.md", "docs/auth_token.md",
                 "docs/large.md", "docs/linked.md", "docs/hard.md", "docs/examples.md"]
        for path in names[1:4]:
            self.write(path, "skip me")
        self.write(names[4], "a" * (8 * 1024 * 1024 + 1))
        if os.name != "nt":
            (self.root / names[5]).symlink_to(self.plan)
            os.link(self.root / names[1], self.root / names[6])
        for path in names[:-1]:
            self.cli("write", "index", "Example", "--path", path)
        self.write(names[-1], "code sample")
        self.write("INDEX.md", self.read("INDEX.md") + "\n```md\n- `docs/examples.md` | example\n```\n")
        self.cli("write", "log", "Reviewed documents", "--files", ",".join(names), "--model", "alpha")
        self.assertNotIn("doc_generation", self.events()[-1])
        self.assertIn("Reviewed documents", self.read("LOG.md"))
        self.assertEqual(self.js("lookup", "--registry", "docs", "--query", "examples.md")["total"], 0)


class IdTests(Base):
    def test_take_starts_above_every_number_already_written(self):
        self.project()
        self.write("LOG.md", "# LOG.md\n\n## 2026-11\n\n- [2026-11-01] D-007 · keep prices in USD\n")
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-008")
        self.assertEqual(self.cli("id", "take", "D", "--note", "currency").stdout.strip(), "D-009")
        with open(self.root / "LOG.md", "a", encoding="utf-8") as f:
            f.write("- [2026-11-02] D-040 · written by hand\n")
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-041")
        taken = [r for r in self.events() if r["event"] == "id.take"]
        self.assertEqual([r["ref"] for r in taken], ["D-008", "D-009", "D-041"])
        self.assertEqual(taken[1]["summary"], "currency")

    def test_examples_inside_comments_and_code_fences_are_not_counted(self):
        self.project()   # templates/FAILURES.md shows `### F-001` inside a code fence
        out = self.js("write", "failure", "--observed", "answered from an old note", "--expected", "read MEMORY.md first", "--date", DAY)
        self.assertEqual(out["id"], "F-001")

    def test_receipts_and_contradictions_share_the_counter(self):
        self.project()
        self.cli("impact", "--event", "document", "--terms", "no-such-term", "--record")
        self.cli("impact", "--event", "document", "--terms", "no-such-term-2", "--record")
        self.cli("contradict", "add", "--old", "a", "--new", "b", "--evidence", "c")
        self.assertEqual([r["receipt"] for r in self.receipts()], ["R-000001", "R-000002"])
        ids = [c["id"] for c in json.loads(self.read(".memory/contradictions.json"))["contradictions"]]
        self.assertEqual(ids, ["C-001", "C-002"])
        series = json.loads(self.read(".memory/ids.json"))["series"]
        self.assertEqual((series["R"]["next"], series["C"]["next"]), (3, 3))

    def test_custom_series_and_series_names(self):
        self.project()
        self.assertEqual(self.cli("id", "take", "TASK").stdout.strip(), "TASK-001")
        self.assertEqual(self.cli("id", "take", "task").stdout.strip(), "TASK-002")
        for bad in ("TOOLONG", "D1", ""):
            self.assertEqual(self.cli("id", "take", bad, ok=2).returncode, 2)
        self.assertIn("TASK  next TASK-003", self.cli("id", "list").stdout)

    def test_parallel_takes_never_collide(self):
        self.project()
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = list(pool.map(lambda _: self.cli("id", "take", "D").stdout.strip(), range(16)))
        self.assertEqual(sorted(got), [f"D-{n:03d}" for n in range(1, 17)])

    def test_a_new_id_typed_into_the_text_is_refused(self):
        """1.5.5: a new ID reaches a file only through --take or --id, so two agents counting for themselves cannot
        write the same number, and a number someone took cannot be typed by another agent first."""
        self.project()
        self.assertEqual(self.js("write", "log", "keep prices in USD", "--take", "D", "--date", DAY)["id"], "D-001")
        before = self.snapshot()
        err = self.cli("write", "log", "D-002 · use Postgres", "--date", DAY, ok=2).stderr
        self.assertIn("D-002 was never taken", err)
        self.assertIn("--take D", err)
        self.assertEqual(self.cli("write", "log", "D-009 · x", "--take", "D", "--date", DAY, ok=2).returncode, 2)
        self.assertEqual(self.cli("write", "fact", "D-005: use Postgres", "--source", "a.md", ok=2).returncode, 2)
        self.assertEqual(self.snapshot(), before)
        # an ID already written is a reference; IDs later in the text and series nobody set up are not checked
        self.cli("write", "log", "D-001 · still USD", "--date", DAY)
        self.cli("write", "log", "chose USD, see D-001", "--date", DAY)
        self.cli("write", "log", "PR-12 · merged", "--date", DAY)
        # F is built in: F-1 at the front names a failure entry that does not exist
        self.cli("write", "log", "F-1 race in the build", "--date", DAY, ok=2)

    def test_an_id_from_id_take_is_written_with_id(self):
        self.project()
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-001")
        err = self.cli("write", "log", "D-001 · use Postgres", "--date", DAY, ok=2).stderr
        self.assertIn("pass it as --id D-001", err)
        out = self.js("write", "log", "use Postgres", "--id", "d-001", "--date", DAY, "--dry-run")
        self.assertEqual((out["id"], out["files"][0]["added"][0]["text"]), ("D-001", f"- [{DAY}] D-001 · use Postgres"))
        self.assertEqual(self.js("write", "log", "use Postgres", "--id", "D-001", "--date", DAY)["id"], "D-001")
        self.assertIn("is already written in LOG.md", self.cli("write", "log", "again", "--id", "D-001", ok=2).stderr)
        self.assertIn("was never taken", self.cli("write", "log", "x", "--id", "D-002", ok=2).stderr)
        self.assertIn("not both", self.cli("write", "log", "x", "--id", "D-002", "--take", "D", ok=2).stderr)
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-002")
        self.assertIn("leave D-002 out", self.cli("write", "log", "D-002 · x", "--id", "D-002", ok=2).stderr)
        with self.assertRaisesRegex(mg.GovernanceError, "--id goes with"):   # batch lines reach write_entry directly
            mg.write_entry(self.root, "failure", {"observed": "a", "expected": "b", "id": "D-002"})
        self.assertEqual(self.js("write", "propose", "ship weekly", "--source", "a.md", "--take", "D")["id"], "D-003")

    def test_audit_notes_an_id_written_above_the_counter(self):
        self.project()
        self.cli("id", "take", "D")
        self.assertNotIn("typed by hand", self.cli("id", "audit").stdout)
        with open(self.root / "LOG.md", "a", encoding="utf-8") as f:
            f.write("- [2026-11-02] D-040 · written by hand\n")
        out = self.cli("id", "audit")
        self.assertEqual(out.returncode, 0)
        self.assertIn("typed by hand rather than taken (the next take skips past it): D-040", out.stdout)
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-041")
        self.assertNotIn("typed by hand", self.cli("id", "audit").stdout)

    def test_without_memory_dir_ids_typed_by_hand_are_left_alone(self):
        self.project()
        shutil.rmtree(self.root / ".memory")
        self.cli("write", "log", "D-007 · no ID system here", "--date", DAY)
        self.assertIn("--id needs .memory/", self.cli("write", "log", "x", "--id", "D-001", ok=2).stderr)

    def test_a_lock_left_by_a_dead_run_is_reused(self):
        self.project()
        lock = self.root / ".memory" / "ids.lock"
        lock.write_text("", encoding="utf-8")
        old = time.time() - 600
        os.utime(lock, (old, old))
        self.assertEqual(self.cli("id", "take", "D").stdout.strip(), "D-001")
        self.assertTrue(lock.is_file())
        self.assertEqual(int(lock.stat().st_mtime), int(old))

    def test_audit_reports_an_id_defined_twice(self):
        self.project()
        data = json.loads(self.read(".memory/contradictions.json"))
        data["contradictions"].append(dict(data["contradictions"][0]))
        self.write(".memory/contradictions.json", json.dumps(data))
        r = self.cli("id", "audit", ok=1)
        self.assertIn("DUPLICATE duplicate C-001", r.stdout)
        self.assertIn("IDS duplicate C-001", self.cli("doctor", ok=1).stdout)


class KeyTests(Base):
    """1.5.5: key run hands a key to one command in its environment, never prints it, and records the use first."""
    PLANTED = "sk-test-" + "A1b2C3d4E5f6G7h8I9j0"
    SHOW = "import os, sys; v = os.environ.get(sys.argv[1], ''); print('length', len(v)); sys.exit(int(sys.argv[2]))"

    def setUp(self):
        super().setUp()
        self.project()
        self.write(".credentials/openai.txt", self.PLANTED + "\n")

    def git(self, *args):
        if not shutil.which("git"):
            self.skipTest("git is not installed")
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def test_run_hands_the_key_to_the_command_and_records_the_use(self):
        self.git("init", "-q")
        self.write(".gitignore", ".credentials/\n")
        r = self.cli("key", "run", "openai.txt", "--env", "OPENAI_API_KEY", "--purpose", "price check", "--est", "$0.01",
                     "--actor", "codex", "--", sys.executable, "-c", self.SHOW, "OPENAI_API_KEY", "3", ok=3)
        self.assertIn("length 28", r.stdout)
        self.assertNotIn(self.PLANTED, r.stdout + r.stderr)
        use = [e for e in self.events() if e["event"] == "key.use"]
        self.assertEqual([(e["ref"], e["summary"], e["actor"], e["env"], e["est"]) for e in use],
                         [("openai.txt", "price check", "codex", "OPENAI_API_KEY", "$0.01")])
        self.assertNotIn(self.PLANTED, self.read(".memory/events.jsonl"))
        self.assertIn("openai.txt  by codex  for: price check  est: $0.01", self.cli("key", "log").stdout)
        r = self.cli("key", "run", "openai.txt", "--purpose", "default name", "--", sys.executable, "-c", self.SHOW,
                     "OPENAI", "0")
        self.assertIn("length 28", r.stdout)
        self.assertEqual(self.js("key", "list")["names"], ["openai.txt"])
        self.assertNotIn(self.PLANTED, self.cli("key", "list").stdout)
        self.assertEqual(self.js("events", "verify")["outside"], [])

    def test_run_refuses_before_anything_is_recorded(self):
        self.git("init", "-q")
        before = len(self.events())
        cmd = ["--", sys.executable, "-c", "print('ran')"]
        self.assertIn("not ignored by git", self.cli("key", "run", "openai.txt", "--purpose", "x", *cmd, ok=2).stderr)
        self.write(".gitignore", ".credentials/\n")
        self.assertIn("--purpose", self.cli("key", "run", "openai.txt", *cmd, ok=2).stderr)
        self.assertIn("command after --", self.cli("key", "run", "openai.txt", "--purpose", "x", ok=2).stderr)
        self.assertIn("no key named", self.cli("key", "run", "missing.txt", "--purpose", "x", *cmd, ok=2).stderr)
        self.assertIn("file name", self.cli("key", "run", "../NOW.md", "--purpose", "x", *cmd, ok=2).stderr)
        self.assertIn("environment variable", self.cli("key", "run", "openai.txt", "--env", "1X", "--purpose", "x", *cmd,
                                                       ok=2).stderr)
        self.write(".credentials/empty.txt", "\n")
        self.assertIn("is empty", self.cli("key", "run", "empty.txt", "--purpose", "x", *cmd, ok=2).stderr)
        self.assertEqual(len(self.events()), before)
        self.git("add", "-f", ".credentials/openai.txt")
        self.assertIn("tracked by git", self.cli("key", "run", "openai.txt", "--purpose", "x", *cmd, ok=2).stderr)
        shutil.rmtree(self.root / ".memory")
        self.assertIn("needs .memory/", self.cli("key", "run", "openai.txt", "--purpose", "x", *cmd, ok=2).stderr)

    def test_a_folder_outside_the_project_and_the_default_names(self):
        import memory_governance as mg_
        self.assertEqual([mg_.key_env_name(n) for n in ("openai.txt", "stripe-live.key", "1password", ".env")],
                         ["OPENAI", "STRIPE_LIVE", "KEY_1PASSWORD", "ENV"])
        outside = tempfile.TemporaryDirectory(prefix="memory-keys-")
        self.addCleanup(outside.cleanup)
        Path(outside.name, "deepseek").write_text(self.PLANTED, encoding="utf-8")
        r = self.cli("key", "run", "deepseek", "--purpose", "eval", "--", sys.executable, "-c", self.SHOW, "DEEPSEEK", "0",
                     env={"WALLABY_MEMORY_KEYS": outside.name})
        self.assertIn("length 28", r.stdout)


class LockTests(unittest.TestCase):
    """Opening a busy lock can transiently fail with PermissionError on Windows."""

    def test_windows_waits_until_the_same_lock_is_accessible(self):
        real_open, calls = os.open, []

        def busy_then_free(path, flags, *rest):
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError(13, "Permission denied", path)
            return real_open(path, flags, *rest)

        with tempfile.TemporaryDirectory() as d:
            lock = mg.FileLock(Path(d) / "ids.lock")
            with mock.patch.object(mg, "WINDOWS", True), mock.patch.object(mg.os, "open", busy_then_free), \
                    mock.patch.object(mg.time, "sleep") as sleep:
                with lock:
                    self.assertTrue(lock.path.exists())
            self.assertEqual(len(calls), 2)
            sleep.assert_called_once_with(0.1)
            self.assertTrue(lock.path.is_file())
            with mg.FileLock(lock.path, wait=0):
                self.assertTrue(lock.path.is_file())
            self.assertEqual(lock.path.read_bytes(), b"")

    def test_elsewhere_a_permission_error_is_reported_at_once(self):
        def denied(path, flags, *rest):
            raise PermissionError(13, "Permission denied", path)

        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(mg, "WINDOWS", False), mock.patch.object(mg.os, "open", denied), \
                    mock.patch.object(mg.time, "sleep") as sleep:
                with self.assertRaises(PermissionError):
                    with mg.FileLock(Path(d) / "ids.lock"):
                        pass
            sleep.assert_not_called()


class WriteTests(Base):
    def test_log_puts_a_new_month_on_top_and_the_newest_entry_first(self):
        self.project()   # templates/LOG.md holds one month, 2026-09
        self.cli("write", "log", "older", "--date", "2026-11-09")
        self.cli("write", "log", "newer", "--date", DAY, "--source", "docs/a.md")
        text = self.read("LOG.md")
        self.assertLess(text.index("## 2026-11"), text.index("## 2026-09"))
        self.assertLess(text.index("newer — docs/a.md"), text.index("older"))
        self.assertIn("\n## 2026-11\n\n- [2026-11-10] newer", text)

    def test_log_in_an_oldest_first_file_appends(self):
        self.project()
        self.write("LOG.md", "# LOG.md\n\n## 2026-09\n\n- [2026-09-01] a\n\n## 2026-10\n\n- [2026-10-01] b\n")
        self.cli("write", "log", "c", "--date", "2026-10-05")
        self.cli("write", "log", "d", "--date", "2026-11-01")
        text = self.read("LOG.md")
        self.assertLess(text.index("- [2026-10-01] b"), text.index("- [2026-10-05] c"))
        self.assertLess(text.index("## 2026-10"), text.index("## 2026-11"))
        self.assertTrue(text.endswith("- [2026-11-01] d\n"))

    def test_log_is_created_with_its_header_and_refuses_a_closed_volume(self):
        self.project()
        (self.root / "LOG.md").unlink()
        self.cli("write", "log", "first ever", "--date", DAY)
        self.assertTrue(self.read("LOG.md").startswith("# LOG.md — dated log\n"))
        self.write("LOG.md", "# LOG.md\n\n## 2026-11\n\n- [2026-11-02] nov\n\n## 2026-10\n\n- [2026-10-02] oct\n")
        self.cli("split", "volume", "auto", "--today", DAY, "--threshold", "10")
        before = self.read("LOG.md")
        r = self.cli("write", "log", "late entry", "--date", "2026-10-20", ok=2)
        self.assertIn("closed volume", r.stderr)
        self.assertEqual(self.read("LOG.md"), before)

    def test_now_then_close_moves_the_item_in_one_action(self):
        self.project()
        self.cli("write", "now", "Pricing page rewrite", "--pointer", "docs/pricing.md", "--date", "2026-11-08")
        self.cli("write", "now", "Checkout redesign", "--pointer", "docs/checkout.md", "--date", "2026-11-09")
        self.write("docs/pricing.md", "# Pricing\n")
        r = self.cli("write", "close", "x", "--match", "re", "--pointer", "docs/pricing.md", ok=2)   # two lines match
        self.assertIn("2 line(s) in flight match", r.stderr)
        r = self.cli("write", "close", "x", "--match", "nothing like this", "--pointer", "docs/pricing.md", ok=2)
        self.assertIn("Pricing page rewrite", r.stderr)
        before = self.read("NOW.md")
        out = self.js("write", "close", "Pricing page live", "--match", "pricing page", "--pointer", "docs/pricing.md", "--date", DAY)
        self.assertEqual([f["file"] for f in out["files"]], ["LOG.md", "NOW.md"])
        now = self.read("NOW.md")
        flight = now[now.index("## In flight"):now.index("## Recently touched")]
        self.assertNotIn("Pricing page rewrite", flight)
        self.assertIn("Checkout redesign", flight)
        self.assertIn(f"- [{DAY}] Pricing page live → LOG.md", now[now.index("## Recently touched"):])
        self.assertIn(f"- [{DAY}] Pricing page live — docs/pricing.md", self.read("LOG.md"))
        self.assertEqual(len(out["events"]), 2)
        self.assertNotEqual(now, before)

    def test_close_needs_evidence_that_can_be_checked(self):
        """1.5.5: a NOW.md line is closed only with evidence a person can check, and the check runs when it is written."""
        self.project()
        self.cli("write", "now", "Pricing page rewrite", "--pointer", "docs/pricing.md", "--date", "2026-11-08")
        before = self.read("NOW.md")
        for pointer in ("", "looks done to me", "docs/missing.md", "deadbeef1", "F-404", "../outside.md"):
            r = self.cli("write", "close", "Pricing page live", "--match", "pricing", "--pointer", pointer, ok=2)
            self.assertIn("close needs evidence", r.stderr, pointer)
        self.assertEqual(self.read("NOW.md"), before)
        self.write("docs/pricing.md", "# Pricing\n")
        for pointer in ("docs/pricing.md", "`docs/pricing.md#L1`", "https://example.com/pr/1", 'user: "ship it"',
                        "「可以上线了」"):
            self.cli("write", "now", "Item " + pointer, "--pointer", "docs/pricing.md", "--date", DAY)
            out = self.js("write", "close", "done", "--match", "Item " + pointer, "--pointer", pointer, "--date", DAY)
            self.assertEqual([f["file"] for f in out["files"]], ["LOG.md", "NOW.md"], pointer)

    def test_now_and_close_use_chinese_headings(self):
        self.project()
        self.write("NOW.md", "# NOW.md\n\n## 进行中\n\n## 最近\n")
        self.write("docs/p.md", "# P\n")
        self.cli("write", "now", "定价页改版", "--pointer", "docs/p.md", "--date", DAY)
        now = self.read("NOW.md")
        self.assertLess(now.index("定价页改版"), now.index("## 最近"))
        self.assertNotIn("## In flight", now)
        self.cli("write", "close", "定价页上线", "--match", "定价页", "--pointer", "docs/p.md", "--date", DAY)
        now = self.read("NOW.md")
        self.assertNotIn("定价页改版", now.split("## 最近")[0])
        self.assertIn(f"- [{DAY}] 定价页上线 → LOG.md", now.split("## 最近")[1])

    def test_now_and_close_drop_recently_touched_lines_idle_past_30_days(self):
        """1.5.5: NOW.md's header says anything idle for 30 days leaves at the next update; the write now does it.
        In flight is never trimmed, and examples inside comments stay."""
        self.project()
        self.write("docs/a.md", "# A\n")
        self.write("NOW.md", "# NOW.md\n\n## In flight\n\n- [2026-09-01] Old open item; details: docs/a.md\n\n"
                             "## Recently touched\n\n<!-- - [2026-01-05] Example → ops/README.md -->\n"
                             "- [2026-11-01] Fresh → LOG.md\n- [2026-10-11] Exactly 30 days → LOG.md\n"
                             "- [2026-10-10] Stale → LOG.md\n- [2026-09-20] Hand-written pointer; details: docs/a.md\n")
        out = self.js("write", "now", "New item", "--pointer", "docs/a.md", "--date", DAY)
        self.assertEqual(out["files"][0]["removed"], ["- [2026-10-10] Stale → LOG.md",
                                                      "- [2026-09-20] Hand-written pointer; details: docs/a.md"])
        now = self.read("NOW.md")
        for kept in ("Old open item", "Example → ops", "Fresh → LOG.md", "Exactly 30 days"):
            self.assertIn(kept, now)
        self.cli("write", "close", "Old item done", "--match", "Old open item", "--pointer", "docs/a.md", "--date", "2026-11-20")
        now = self.read("NOW.md")
        self.assertNotIn("Exactly 30 days", now)
        self.assertIn("- [2026-11-20] Old item done → LOG.md", now)
        self.assertIn("Fresh → LOG.md", now)
        self.assertEqual(self.js("events", "verify")["outside"], [])

    def test_now_adds_the_section_when_the_file_has_none(self):
        self.project()
        self.write("NOW.md", "# NOW.md\n\nfree text\n")
        self.cli("write", "now", "Item", "--pointer", "a.md", "--date", DAY)
        self.assertTrue(self.read("NOW.md").endswith(f"\n## In flight\n\n- [{DAY}] Item; details: a.md\n"))
        r = self.cli("write", "now", "Item", "--pointer", "a.md", "--section", "Backlog", ok=2)
        self.assertIn('no heading matches "Backlog"', r.stderr)

    def test_propose_promote_and_reject_empty_the_queue(self):
        self.project()
        self.cli("write", "propose", "Prices are quoted in USD", "--source", "docs/pricing.md", "--origin", "task-42; rm", "--date", DAY)
        self.cli("write", "propose", "Gateway key is sk-exampleabcdefghijklmnop1234 for a@b.com", "--source", "ops/deploy.md", "--date", DAY)
        queue = self.read("PROPOSALS.md")
        self.assertIn("(proposed · from task-42rm)", queue)
        self.assertIn("[REDACTED_KEY]", queue)
        self.assertNotIn("sk-example", queue)
        self.assertIn("already in PROPOSALS.md", self.js("write", "propose", "prices are quoted in usd", "--source", "x")["skipped"])
        self.assertEqual(self.cli("write", "propose", "no source", ok=2).returncode, 2)
        r = self.cli("write", "promote", "--match", "quoted in usd", ok=2)
        self.assertIn("name one with --section", r.stderr)
        self.assertEqual(self.read("PROPOSALS.md"), queue)
        self.cli("write", "promote", "--match", "quoted in usd", "--section", "Active")
        self.assertIn(f"- [{DAY}] Prices are quoted in USD — source: docs/pricing.md\n", self.read("MEMORY.md"))
        self.assertNotIn("(proposed", self.read("MEMORY.md"))
        self.cli("write", "reject", "--match", "gateway", "--reason", "holds a key", "--date", DAY)
        self.assertNotIn("- [", self.read("PROPOSALS.md"))
        self.assertIn("Rejected proposal: Gateway key is [REDACTED_KEY]", self.read("LOG.md"))
        self.assertIn("already in MEMORY.md", self.js("write", "propose", "Prices are quoted in USD", "--source", "x")["skipped"])

    def test_fact_goes_under_its_section_and_follows_a_topic_split(self):
        self.project()
        self.assertEqual(self.cli("write", "fact", "No source given", "--section", "Active", ok=2).returncode, 2)
        self.cli("write", "fact", "Deploys need a committed tree", "--source", "AGENTS.md", "--section", "Standby", "--date", DAY)
        text = self.read("MEMORY.md")
        standby = text[text.index("## Standby"):text.index("## Dormant")]
        self.assertIn(f"- [{DAY}] Deploys need a committed tree — source: AGENTS.md", standby)
        self.assertIn("already in MEMORY.md", self.js("write", "fact", "deploys need a committed tree", "--source", "x", "--section", "Standby")["skipped"])
        plan = self.js("split", "topic", "propose", "--file", "MEMORY.md", "--section", "Standby", "--today", DAY)[0]
        self.cli("split", "topic", "apply", "--plan-sha", plan["plan_sha"], "--confirm", "--file", "MEMORY.md",
                 "--section", "Standby", "--today", DAY)
        r = self.cli("write", "fact", "Another", "--source", "x", "--section", "Standby", ok=2)
        self.assertIn(f"write there with --file {plan['target']}", r.stderr)
        self.cli("write", "fact", "Another", "--source", "x", "--file", plan["target"], "--date", DAY)
        self.assertIn(f"- [{DAY}] Another — source: x", self.read(plan["target"]))
        self.assertEqual(self.js("split", "stub", "check")["stub"], [])

    def test_index_adds_updates_and_refuses_duplicates(self):
        self.project()
        self.cli("write", "index", "Pricing spec", "--path", "./docs/pricing.md")
        self.assertIn("| `scripts/health_check.py` |", self.read("INDEX.md"))
        self.assertIn("\n| `docs/pricing.md` | Pricing spec |\n", self.read("INDEX.md"))
        r = self.cli("write", "index", "again", "--path", "docs/pricing.md", ok=2)
        self.assertIn("already registered at INDEX.md:", r.stderr)
        self.cli("write", "index", "Pricing spec, second edition", "--path", "docs/pricing.md", "--update")
        text = self.read("INDEX.md")
        self.assertEqual(text.count("docs/pricing.md"), 1)
        self.assertIn("| `docs/pricing.md` | Pricing spec, second edition |", text)
        self.assertEqual(self.cli("write", "index", "a | b", "--path", "x.md", ok=2).returncode, 2)

    def test_index_picks_the_table_of_the_same_directory_and_handles_lists(self):
        self.project()
        self.write("INDEX.md", "# INDEX.md\n\n## docs/\n\n| File | What it is |\n|---|---|\n| `docs/a.md` | A |\n\n"
                               "## ops/\n\n| File | What it is |\n|---|---|\n| `ops/b.md` | B |\n")
        self.cli("write", "index", "C", "--path", "ops/c.md")
        text = self.read("INDEX.md")
        self.assertLess(text.index("ops/b.md"), text.index("ops/c.md"))
        self.assertLess(text.index("docs/a.md"), text.index("## ops/"))
        self.cli("write", "index", "D", "--path", "new/d.md", "--section", "docs")
        self.assertLess(self.read("INDEX.md").index("new/d.md"), self.read("INDEX.md").index("## ops/"))
        self.write("INDEX.md", "# INDEX.md\n\n- `README.md` | Overview\n")
        self.cli("write", "index", "Notes", "--path", "docs/notes.md")
        self.assertTrue(self.read("INDEX.md").endswith("- `README.md` | Overview\n- `docs/notes.md` | Notes\n"))

    def test_capability_and_map_rows_go_above_the_placeholder(self):
        self.project()
        self.write("scripts/backup.py", "print('b')\n")
        self.cli("write", "capability", "backup.py", "--entry", "scripts/backup.py", "--form", "Script",
                 "--triggers", "backup, snapshot", "--call", "`python3 scripts/backup.py`")
        caps = self.read("CAPABILITIES.md")
        row = "| `backup.py` | Script | `scripts/backup.py` | backup, snapshot | incubating | `python3 scripts/backup.py` |"
        self.assertIn(row, caps)
        self.assertLess(caps.index(row), caps.index("| `<capability>`"))
        self.assertIn("already registered", self.cli("write", "capability", "backup.py", "--entry", "x.py", ok=2).stderr)
        self.assertEqual(self.js("audit")["missing"], [])
        r = self.cli("write", "map", "billing", "--keywords", "price, invoice", ok=2)
        self.assertIn('name one with --area: "Memory and instructions", "Product and operations"', r.stderr)
        self.cli("write", "map", "billing", "--keywords", "price, invoice", "--job", "Charges customers",
                 "--details", "docs/pricing.md", "--area", "Product and operations")
        text = self.read("MAP.md")
        row = "| `billing` | Charges customers | price, invoice | `docs/pricing.md` |"
        self.assertLess(text.index(row), text.index("| `<component>`"))
        self.assertEqual(self.js("lookup", "--registry", "map", "--query", "invoice")["rows"][0]["component"], "billing")

    def test_failure_entries_take_ids_and_stay_newest_first(self):
        self.project()
        for n, kind in enumerate(("stale", "invented"), 1):
            out = self.js("write", "failure", "--kind", kind, "--trigger", "asked for the live version",
                          "--observed", f"wrong answer {n}", "--expected", "read MEMORY.md first", "--date", DAY)
            self.assertEqual(out["id"], f"F-00{n}")
        text = self.read("FAILURES.md")
        self.assertLess(text.index("### F-002 · 2026-11-10 · invented"), text.index("### F-001 · 2026-11-10 · stale"))
        self.assertLess(text.index("### F-001"), text.index("<!-- Add new entries above this line."))
        self.assertIn("- **Observed**: wrong answer 2\n- **Expected**: read MEMORY.md first\n- **Status**: open\n", text)
        self.assertNotIn("**Fix**", text[text.index("### F-002"):text.index("### F-001")])
        self.assertEqual(self.cli("write", "failure", "--observed", "only one side", ok=2).returncode, 2)

    def test_existing_bytes_survive_crlf_files_and_missing_final_newlines(self):
        self.project()
        log = "# LOG.md\r\n\r\n## 2026-11\r\n\r\n- [2026-11-01] one\r\n\r\n## 2026-10\r\n\r\n- [2026-10-01] zero"
        self.write("LOG.md", log)
        self.cli("write", "log", "two", "--date", DAY)
        text = self.read("LOG.md")
        self.assertIn("- [2026-11-10] two\r\n- [2026-11-01] one\r\n", text)
        self.assertEqual(text.replace("- [2026-11-10] two\r\n", ""), log)
        self.cli("write", "log", "minus one", "--date", "2026-09-01")   # appended after a line with no newline
        self.assertTrue(self.read("LOG.md").endswith("- [2026-10-01] zero\r\n\r\n## 2026-09\r\n\r\n- [2026-09-01] minus one\r\n"))

    def test_dry_run_writes_nothing_and_takes_no_id(self):
        self.project()
        before = self.snapshot()
        out = self.js("write", "log", "maybe", "--take", "D", "--dry-run", "--date", DAY)
        self.assertEqual((out["id"], out["dry_run"], out["events"]), ("D-?", True, []))
        self.assertEqual(out["files"][0]["added"][0]["text"], f"- [{DAY}] D-? · maybe")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.js("write", "log", "now for real", "--take", "D", "--date", DAY)["id"], "D-001")

    def test_a_refused_write_takes_no_id(self):
        self.project()
        self.cli("write", "now", "Item", "--pointer", "a.md", "--take", "D", "--section", "No such heading", ok=2)
        self.assertEqual(self.js("write", "log", "x", "--take", "D", "--date", DAY)["id"], "D-001")

    def test_text_that_starts_with_a_dash_and_batches(self):
        self.project()
        self.cli("write", "log", "--text=-5% conversion after the change", "--date", DAY)
        self.assertIn(f"- [{DAY}] -5% conversion after the change", self.read("LOG.md"))
        batch = self.write("ops.jsonl", "\n".join([
            json.dumps({"face": "log", "text": "batched one", "date": DAY}),
            json.dumps({"face": "index", "text": "Pricing spec", "path": "docs/pricing.md"}),
            json.dumps({"face": "now", "text": "no pointer"}),
            json.dumps({"face": "log", "text": "never reached", "date": DAY})]) + "\n")
        r = self.cli("write", "batch", "--file", str(batch), ok=2)
        self.assertIn("batch line 3 (now)", r.stderr)
        self.assertIn("2 entry(ies) before it were written", r.stderr)
        self.assertIn("batched one", self.read("LOG.md"))
        self.assertIn("docs/pricing.md", self.read("INDEX.md"))
        self.assertNotIn("never reached", self.read("LOG.md"))


class LoopTests(Base):
    def premises(self, level):
        return {"version": 1, "premises": [
            {"id": "P-001", "level": level, "assertion": "Pricing names one plan.", "detection": "text check",
             "failure_signal": {"type": "text_contains", "path": "docs/pricing.md", "value": "starter"},
             "status": "active", "depends_on": ["docs/pricing.md"]},
            {"id": "P-002", "level": "P1", "assertion": "An unrelated file exists.", "detection": "file check",
             "failure_signal": {"type": "file_missing", "path": "never-there.md"}, "status": "active",
             "depends_on": ["unrelated/**"]}]}

    def test_a_rename_takes_two_commands(self):
        self.project()
        self.write("docs/pricing.md", "# Pricing\n\nThe old-plan name appears here.\n")
        self.write("scripts/restore.py", "print('r')\n")
        self.write(".memory/premises.json", json.dumps(self.premises("P1")))
        card = self.js("route", "rename old-plan to starter and add a restore script", "--paths", "scripts/restore.py",
                       "docs/pricing.md", "--terms", "old-plan", "--actor", "claude-code")
        rid = card["receipt"]["id"]
        self.assertEqual((rid, card["receipt"]["matches"], card["tier"]), ("R-000001", 1, "heavy"))
        self.assertTrue(any(f"verify --receipt {rid}" in n for n in card["next"]))
        self.assertNotIn("_full", card)
        receipt = self.receipts()[0]
        self.assertEqual((receipt["source"], receipt["register"], receipt["paths"]),
                         ("route", ["scripts/restore.py"], ["scripts/restore.py", "docs/pricing.md"]))
        self.assertEqual(receipt["premises"], [{"id": "P-001", "scope": "matched"}])

        r = self.cli("verify", ok=1)
        self.assertIn(f"NOT VERIFIED {rid}: 1 unresolved and 0 unread file(s), 2 other finding(s)", r.stdout)
        self.assertIn("PREMISE P-001 P1 FAILING", r.stdout)
        self.assertIn("REGISTER scripts/restore.py is not in CAPABILITIES.md", r.stdout)

        self.write("docs/pricing.md", "# Pricing\n\nThe starter name appears here.\n")
        self.cli("write", "capability", "restore.py", "--entry", "scripts/restore.py", "--triggers", "restore, recover")
        out = self.cli("verify", "--actor", "claude-code").stdout
        self.assertIn(f"VERIFIED {rid}: zero unresolved matches", out)
        self.assertIn("REVIEW unchanged since the receipt was opened: MAP.md, INDEX.md", out)
        self.assertEqual(self.receipts()[-1]["status"], "verified")
        self.assertIn("already verified", self.cli("verify", "--receipt", rid).stdout)
        self.assertEqual(self.cli("verify").stdout.strip(), "No pending receipts.")
        kinds = [(e["event"], e.get("ref"), e["actor"]) for e in self.events() if e["event"].startswith("receipt")]
        self.assertEqual(kinds, [("receipt.open", rid, "claude"), ("receipt.verify", rid, "claude")])
        doctor = self.cli("doctor", ok=1).stdout       # red only for P-002, which this change never touched
        self.assertIn("RECEIPTS pending=0", doctor)
        self.assertIn("P-002 P1 FAILING", doctor)

    def test_a_p2_premise_warns_and_an_unmatched_one_is_left_alone(self):
        self.project()
        self.write("docs/pricing.md", "# Pricing\n\nNo plan name here.\n")
        self.write(".memory/premises.json", json.dumps(self.premises("P2")))
        self.cli("route", "change the pricing rules", "--paths", "docs/pricing.md", "--record")
        out = self.cli("verify").stdout
        self.assertIn("PREMISE P-001 P2 FAILING", out)
        self.assertNotIn("P-002", out)
        self.assertIn("VERIFIED R-000001: no old terms to scan", out)

    def test_a_light_change_opens_no_receipt(self):
        self.project()
        card = self.js("route", "fix a typo in the handbook", "--paths", "README.md", "--record")
        self.assertEqual((card["tier"], card["receipt"]), ("light", None))
        self.assertIn("not needed", card["receipt_note"])
        self.assertEqual(self.receipts(), [])
        self.assertIn("RECEIPT not needed: the tier is light", self.cli("route", "fix a typo in the handbook", "--paths", "README.md", "--record").stdout)

    def test_verify_asks_which_receipt_when_several_are_pending(self):
        self.project()
        self.cli("route", "add a billing feature", "--record")
        self.cli("route", "add a refund feature", "--record")
        r = self.cli("verify", ok=2)
        self.assertIn("2 receipts are pending; name one with --receipt", r.stderr)
        self.assertIn("R-000002 add a refund feature", r.stdout)
        self.cli("verify", "--receipt", "R-000002")
        self.cli("verify")

    def test_record_needs_the_governance_files_and_impact_receipts_work_as_before(self):
        self.write("README.md", "# x\n")
        r = self.cli("route", "add a billing feature", "--record", ok=2)
        self.assertIn("run init first", r.stderr)
        self.project()
        self.write("docs/a.md", "the old-name is here\n")
        self.cli("impact", "--event", "file_move", "--terms", "old-name", "--record")
        self.assertEqual(self.cli("verify", "--receipt", "R-000001", ok=1).returncode, 1)
        self.write("docs/a.md", "the new-name is here\n")
        self.assertIn("VERIFIED R-000001: zero unresolved matches", self.cli("verify", "--receipt", "R-000001").stdout)


class AuditBaselineTests(Base):
    def test_files_that_predate_the_pack_are_a_baseline_and_new_ones_are_findings(self):
        self.project(init=False)
        for n in range(5):
            self.write(f"scripts/legacy_{n}.py", "pass\n")
        out = self.cli("init").stdout
        self.assertIn("AUDIT baseline: 5 script, skill or workflow file(s) are not in CAPABILITIES.md yet", out)
        doctor = self.cli("doctor").stdout
        self.assertIn("AUDIT missing=0", doctor)
        self.assertIn("AUDIT baseline: 5 file(s) were unregistered before the first audit", doctor)
        self.assertIn("DOCTOR OK", doctor)
        self.write("scripts/fresh.py", "pass\n")
        rep = self.js("audit", ok=1)
        self.assertEqual([f["item"] for f in rep["missing"]], ["scripts/fresh.py"])
        self.assertEqual(len(rep["baselined"]), 5)
        self.cli("write", "capability", "legacy_0.py", "--entry", "scripts/legacy_0.py")
        (self.root / "scripts/legacy_1.py").unlink()
        self.assertEqual(len(self.js("audit", ok=1)["baselined"]), 3)
        self.assertIn("AUDIT baseline reset: 4 unregistered file(s)", self.cli("audit", "--rebaseline").stdout)
        self.assertEqual(self.js("audit")["total"], 0)

    def test_the_baseline_waits_for_capabilities_md(self):
        self.write("README.md", "# x\n")
        self.write("scripts/tool.py", "pass\n")
        self.cli("init")
        self.assertFalse((self.root / ".memory/audit_baseline.json").exists())
        self.cli("doctor", ok=None)
        self.assertFalse((self.root / ".memory/audit_baseline.json").exists())
        self.write("CAPABILITIES.md", (TEMPLATES / "CAPABILITIES.md").read_text(encoding="utf-8").replace(
            "| `health_check.py` | Script | `scripts/health_check.py` | tidy up, stale files, index drift | active "
            "| `python3 scripts/health_check.py`; findings with exit code 1 |\n", ""))
        rep = self.js("audit")
        self.assertEqual((rep["missing"], rep["baselined"]), ([], ["scripts/tool.py"]))
        self.assertEqual(self.cli("audit", "--rebaseline").returncode, 0)


class UpgradeTests(Base):
    """A project built by a published CLI must come through an upgrade with every byte it had."""

    def old_cli(self, version):
        r = subprocess.run(["git", "-C", str(REPO), "show", f"{PUBLISHED[version]}:{OLD_CLI_PATH}"], capture_output=True)
        if r.returncode != 0 or f'VERSION = "{version}"'.encode() not in r.stdout:
            self.skipTest(f"the {version} CLI is not in this checkout's git history")
        path = Path(self.tmp.name).parent / f"mg-{version}-{os.getpid()}.py"
        path.write_bytes(r.stdout)
        self.addCleanup(lambda: path.exists() and path.unlink())
        return path

    def build_with(self, old):
        self.project(init=False)
        self.write("docs/a.md", "old-name lives here\n")
        self.cli("init", cli=old)
        installed = self.root / "scripts" / "memory_governance.py"
        self.cli("impact", "--event", "file_move", "--terms", "old-name", "--record", cli=installed)
        self.cli("impact", "--event", "document", "--terms", "another-term", "--record", cli=installed)
        self.cli("contradict", "add", "--old", "INDEX.md is optional", "--new", "INDEX.md is updated on every add",
                 "--evidence", "DECISION-42", cli=installed)
        return installed

    def check_upgrade(self, version):
        installed = self.build_with(self.old_cli(version))
        before = self.snapshot()
        old_receipts = [r["receipt"] for r in self.receipts()]
        self.assertEqual(old_receipts, ["R-000001", "R-000001"])   # 1.4.0 to 1.4.2 repeated the first ID

        out = self.cli("upgrade", "--source", str(CLI)).stdout     # the dry run changes nothing
        self.assertIn("DRY RUN", out)
        self.assertEqual(self.snapshot(), before)
        self.cli("upgrade", "--source", str(CLI), "--apply")
        after = self.snapshot()
        changed = sorted(k for k in after if after[k] != before.get(k))
        self.assertEqual(changed, [f".memory/backups/memory_governance_{version}.py", ".memory/upgrade.lock",
                                   "scripts/memory_governance.py"])
        self.assertEqual(after[".memory/upgrade.lock"], b"")
        self.assertEqual(after[f".memory/backups/memory_governance_{version}.py"], before["scripts/memory_governance.py"])
        self.assertEqual(sorted(set(before) - set(after)), [])

        # the new commands work on the old data and only ever add to it
        self.assertIn("DOCTOR", self.cli("doctor", ok=None, cli=installed).stdout)
        self.cli("impact", "--event", "document", "--terms", "third-term", "--record", cli=installed)
        self.cli("contradict", "add", "--old", "x", "--new", "y", "--evidence", "z", cli=installed)
        self.cli("write", "log", "Upgraded the governance CLI", "--date", DAY, cli=installed)
        self.assertEqual(self.cli("id", "take", "D", cli=installed).stdout.strip(), "D-001")
        self.assertIn("EVENTS OK", self.cli("events", "verify", cli=installed).stdout)
        note = self.cli("id", "audit", cli=installed).stdout
        self.assertIn("1 receipt ID(s) were issued more than once by 1.4.0 to 1.4.2 and stay as they are: R-000001", note)

        final = self.snapshot()
        self.assertTrue(final[".memory/receipts.jsonl"].startswith(before[".memory/receipts.jsonl"]))
        self.assertEqual([r["receipt"] for r in self.receipts()], ["R-000001", "R-000001", "R-000002"])
        old_c = json.loads(before[".memory/contradictions.json"])["contradictions"]
        new_c = json.loads(final[".memory/contradictions.json"])["contradictions"]
        self.assertEqual(new_c[:len(old_c)], old_c)
        self.assertEqual([c["id"] for c in new_c], ["C-001", "C-002", "C-003"])
        untouched = [k for k in before if k not in (".memory/receipts.jsonl", ".memory/contradictions.json", "LOG.md",
                                                    "scripts/memory_governance.py")]
        self.assertEqual([k for k in untouched if final[k] != before[k]], [])
        self.assertIn(before["LOG.md"].decode("utf-8").split("## 2026-09")[1], final["LOG.md"].decode("utf-8"))
        added = sorted(set(final) - set(before))
        self.assertEqual(added, [".memory/audit_baseline.json", f".memory/backups/memory_governance_{version}.py",
                                 ".memory/events.jsonl", ".memory/events.jsonl.lock", ".memory/ids.json",
                                 ".memory/ids.lock", ".memory/receipts.jsonl.lock", ".memory/rules_baseline.json",
                                 ".memory/upgrade.lock", ".memory/write.lock"])

    def test_upgrade_from_published_1_4_2(self):
        self.check_upgrade("1.4.2")

    def test_upgrade_from_published_1_4_0(self):
        self.check_upgrade("1.4.0")

    def test_upgrade_from_published_1_4_3(self):
        self.check_recent_upgrade("1.4.3")

    def test_upgrade_from_published_1_4_4(self):
        self.check_recent_upgrade("1.4.4")

    def check_recent_upgrade(self, version):
        old = self.old_cli(version)
        self.project(init=False)
        self.cli("init", cli=old)
        installed = self.root / "scripts" / "memory_governance.py"
        self.cli("write", "log", "Built with 1.4.3", "--source", "test", "--date", DAY, cli=installed)
        self.cli("route", "rename old-name to new-name", "--paths", "NOW.md", "--terms", "old-name", "--record", cli=installed)
        self.assertEqual(self.cli("id", "take", "D", cli=installed).stdout.strip(), "D-001")
        before = self.snapshot()
        self.assertIn("DRY RUN", self.cli("upgrade", "--source", str(CLI)).stdout)
        self.assertEqual(self.snapshot(), before)
        self.cli("upgrade", "--source", str(CLI), "--apply")
        after = self.snapshot()
        changed = sorted(k for k in after if after[k] != before.get(k))
        self.assertEqual(changed, [f".memory/backups/memory_governance_{version}.py", ".memory/upgrade.lock",
                                   "scripts/memory_governance.py"])
        self.assertEqual(after[".memory/upgrade.lock"], b"")
        self.assertEqual(after[f".memory/backups/memory_governance_{version}.py"], before["scripts/memory_governance.py"])
        # the current commands work on the older data, and the old records stay as they were
        self.assertIn("DOCTOR", self.cli("doctor", ok=None, cli=installed).stdout)
        self.assertIn("no PROFILE.md", self.cli("profile", "check", cli=installed).stdout)
        self.assertIn("no goals", json.loads(self.cli("lookup", "--registry", "goal", "--json", cli=installed).stdout)["note"])
        self.assertEqual(self.cli("id", "take", "D", cli=installed).stdout.strip(), "D-002")
        self.assertIn("EVENTS OK", self.cli("events", "verify", cli=installed).stdout)

    def test_upgrade_keeps_the_doctor_result_for_files_that_are_not_ours(self):
        old = self.old_cli("1.4.3")
        self.project(init=False)
        self.write("PROFILE.md", "# My profile\n\nI like tea.\n")                    # a file of the user's own
        self.write("LOG.md", self.read("LOG.md") + "- [2026-11-01] Hit the Q4 goal: G2 milestone\n")
        self.cli("init", cli=old)
        installed = self.root / "scripts" / "memory_governance.py"
        before = self.cli("doctor", ok=None, cli=installed).returncode
        self.cli("upgrade", "--source", str(CLI), "--apply")
        self.assertEqual(self.cli("doctor", ok=None, cli=installed).returncode, before)

    def test_old_data_shapes_are_read_as_they_are(self):
        """The same check without git: the files below are what 1.4.0 to 1.4.2 left on disk."""
        self.project(init=False)
        self.write(".memory/impact.json", json.dumps({"version": 1, "events": {
            "document": {"surfaces": ["INDEX.md"], "premise_review": False, "contradiction_review": False}}}))
        self.write(".memory/premises.json", json.dumps({"version": 1, "premises": [
            {"id": "P-001", "level": "P2", "assertion": "README exists.", "detection": "check",
             "failure_signal": {"type": "file_missing", "path": "README.md"}, "status": "active"}]}))
        self.write(".memory/contradictions.json", json.dumps({"version": 1, "contradictions": [
            {"id": "C-001", "old": "a", "new": "b", "evidence": "c", "status": "resolved", "history": []},
            {"id": "C-007", "old": "d", "new": "e", "evidence": "f", "status": "resolved", "history": []}]}))
        old_rows = ('{"type": "impact", "receipt": "R-000001", "event": "document", "terms": ["x-term"], "matches": [], '
                    '"truncated": false, "skipped": [], "surfaces": ["INDEX.md"], "status": "pending", "ts": "2026-10-30T00:00:00+00:00"}\n'
                    '{"type": "verification", "receipt": "R-000001", "status": "verified", "evidence": "zero unresolved matches", '
                    '"ts": "2026-10-30T00:01:00+00:00"}\n'
                    '{"type": "impact", "receipt": "R-000001", "event": "document", "terms": ["y-term"], "matches": [], '
                    '"truncated": false, "skipped": [], "surfaces": ["INDEX.md"], "status": "pending", "ts": "2026-10-31T00:00:00+00:00"}\n')
        self.write(".memory/receipts.jsonl", old_rows)
        before = self.snapshot()
        self.assertIn("DOCTOR OK", self.cli("doctor").stdout)
        self.cli("contradict", "add", "--old", "g", "--new", "h", "--evidence", "i")
        self.cli("impact", "--event", "document", "--terms", "z-term", "--record")
        ids = [c["id"] for c in json.loads(self.read(".memory/contradictions.json"))["contradictions"]]
        self.assertEqual(ids, ["C-001", "C-007", "C-008"])
        self.assertTrue(self.read(".memory/receipts.jsonl").startswith(old_rows))
        self.assertEqual(self.receipts()[-1]["receipt"], "R-000002")
        after = self.snapshot()
        same = [k for k in before if k not in (".memory/contradictions.json", ".memory/receipts.jsonl")]
        self.assertEqual([k for k in same if after[k] != before[k]], [])


if __name__ == "__main__":
    unittest.main()
