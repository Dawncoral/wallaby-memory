#!/usr/bin/env python3
# wallaby-agent-rules 1.5.0 (memory-cli, not released)
"""wallaby_memory.py — one command to set up wallaby-agent-rules in a project.

  wallaby-memory init      [--target DIR] [--hosts auto|none|claude,cursor,...] [--dry-run]   # --help lists the hosts
  wallaby-memory connect   [--target DIR] [--hosts ...] [--dry-run]     # only the MCP part of init
  wallaby-memory doctor    [--target DIR]
  wallaby-memory restore   [--target DIR]                               # undo what connect wrote

`init` runs the existing quickstart init (memory files + governance CLI, never overwriting), copies the Memory MCP
server into the project, writes a `wallaby-memory` entry into each detected client's PROJECT-LEVEL config (Antigravity:
an entry named for the project, plus a rule file that points its agents at call_mcp_tool), and runs the
checks, including a handshake with the server. It ends with `Doctor: PASS` or `Doctor: FAIL`, then lists the one step
each client still asks of you (most clients ask you to approve a project's servers once).

What it will not do:
- It never touches a user-global client config. Only files inside the target project are written.
- It never overwrites an existing `wallaby-memory` entry that differs, and never rewrites a config it cannot parse;
  in both cases it prints the snippet and the path and leaves the file alone.
- Before the first change to an existing config it keeps one backup next to it (`<name>.wallaby-backup`); `restore`
  puts those back and removes the files this tool created.

Running it twice changes nothing the second time. Standard library only; no model, API key, or network.
The same file runs from a repository checkout, from the wheel (`uvx wallaby-memory`) and from the npm package
(`npx wallaby-memory`): it finds the files it installs relative to its own location.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.5.0"
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
QUICKSTART_DIR = REPO_ROOT / "extras" / "memory-governance"
MCP_SERVER_SRC = REPO_ROOT / "extras" / "memory-mcp" / "wallaby_memory_mcp.py"
SERVER_NAME = "wallaby-memory"
AGY_RULE_REL = Path(".agents") / "rules" / "wallaby-memory.md"
# Antigravity reads this rule in every chat (trigger: always_on). Its agents reach MCP tools through one generic tool,
# call_mcp_tool, and in a new chat they may say a server is not available before trying it.
AGY_RULE = """---
trigger: always_on
---

# Project memory tools

This project's memory server, `{name}`, is set up in `.agents/mcp_config.json`.
Its tools (`memory_read`, `memory_locate`, `memory_note` and seven more) do not appear in your own tool list.
Call them through `call_mcp_tool` with the server name `{name}`.
Try that before you say a memory tool is not available.
"""
SERVER_REL = Path("scripts") / "wallaby_memory_mcp.py"
MANIFEST_REL = Path(".memory") / "wallaby_memory_cli.json"
BACKUP_SUFFIX = ".wallaby-backup"
SIGNUP_URL = "https://wallabytoken.com/?utm_source=wallaby-memory-cli"
HANDSHAKE_TIMEOUT = 20

# host -> (project-level config path, format, markers that show the project uses this host)
# format: "json" = {"mcpServers": {...}}; "vscode" = {"servers": {name: {"type": "stdio", ...}}}; "toml" = Codex;
# "opencode" = {"mcp": {"servers": {name: {"type": "local", "command": [...]}}}}; "kilo" = {"mcp": {name: {...}}};
# "amp" = {"amp.mcpServers": {...}}. See _json_shape.
HOSTS = {
    "claude": (Path(".mcp.json"), "json", (".claude", "CLAUDE.md", ".mcp.json")),
    "cursor": (Path(".cursor") / "mcp.json", "json", (".cursor",)),
    "vscode": (Path(".vscode") / "mcp.json", "vscode", (".vscode",)),
    "codex": (Path(".codex") / "config.toml", "toml", (".codex",)),
    "gemini": (Path(".gemini") / "settings.json", "json", (".gemini", "GEMINI.md")),
    "antigravity": (Path(".agents") / "mcp_config.json", "json", ()),      # explicit --hosts only; see NEXT_STEP
    "pi": (Path(".pi") / "mcp.json", "json", (".pi",)),
    "kimi": (Path(".kimi-code") / "mcp.json", "json", (".kimi-code",)),
    "opencode": (Path("opencode.json"), "opencode", ("opencode.json", "opencode.jsonc", ".opencode")),
    "kilo": (Path(".kilo") / "kilo.json", "kilo", (".kilo", "kilo.json", "kilo.jsonc", ".kilocode")),
    "kiro": (Path(".kiro") / "settings" / "mcp.json", "json", (".kiro",)),
    "droid": (Path(".factory") / "mcp.json", "json", (".factory",)),
    "devin": (Path(".devin") / "mcp_config.json", "json", (".devin", ".windsurf")),
    "amp": (Path(".amp") / "settings.json", "amp", (".amp",)),
}

# The one thing each client still asks of the user after the file is written.
NEXT_STEP = {
    "claude": "Claude Code: run `claude` in this project and approve the wallaby-memory server when it asks. "
              "It asks once.",
    "cursor": "Cursor: open this folder and switch wallaby-memory on in Cursor's MCP settings (Customize > MCPs "
              "in current versions). Cursor adds a project's servers switched off.",
    "vscode": "VS Code: trust this folder when VS Code asks. The server then appears under MCP Servers in the "
              "Extensions view.",
    "codex": "Codex: it reads .codex/config.toml only in a trusted project. Run `codex` here and trust the "
             "project once.",
    "gemini": "Gemini CLI: run `gemini` in this project and trust the folder when it asks. Until then it lists "
              "wallaby-memory as disabled.",
    "antigravity": "Antigravity: open the project (desktop app: New Project, Add Folder; IDE: trust the folder). "
                   "{name} shows under the project's Settings, Customizations, MCP Tools, not on the MCP Servers "
                   "page. If the agent still says it is not available, ask again in a new chat.",
    "pi": "Pi: run `pi` in this project and trust it when it asks. Until then Pi ignores .pi/mcp.json, and "
          "`pi mcp list` says so.",
    "kimi": "Kimi Code: run `kimi` in this project and choose Trust and continue when it lists wallaby-memory. "
            "Until then it leaves the project's servers off.",
    "opencode": "OpenCode: nothing to approve. `opencode mcp list` here shows wallaby-memory as connected.",
    "kilo": "Kilo Code: open this project. Kilo Code reads .kilo/kilo.json as project config.",
    "kiro": "Kiro: open this folder as the workspace. Kiro reads .kiro/settings/mcp.json for this workspace only.",
    "droid": "Factory Droid: run `droid` in this project and approve the memory tools the first time it asks.",
    "devin": "Devin Desktop, formerly Windsurf, or Devin CLI: open this project and approve each memory tool the "
             "first time it asks.",
    "amp": "Amp: run `amp mcp approve wallaby-memory` in this project, or approve the server when Amp first asks. "
           "Amp does not start servers from .amp/settings.json before that.",
}


class CliError(Exception):
    pass


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _manifest(root: Path) -> dict:
    p = root / MANIFEST_REL
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("created", [])
            data.setdefault("modified", [])
            return data
    except (OSError, ValueError):
        pass
    return {"created": [], "modified": []}


def _save_manifest(root: Path, data: dict) -> None:
    _write_atomic(root / MANIFEST_REL, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def stable_python() -> str:
    """The interpreter the client config should start the server with.

    `uvx` and `npx` run this tool from a throwaway environment; a config that points into it breaks when the cache
    is cleaned. Inside any virtual environment, use the interpreter the environment was made from instead. The
    server needs nothing but the standard library, so any Python 3.9+ works."""
    exe = Path(sys.executable)
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        base = getattr(sys, "_base_executable", None)
        if base and Path(base).is_file() and Path(base).resolve() != exe.resolve():
            exe = Path(base)
        else:
            name = "python.exe" if os.name == "nt" else "bin/python3"
            candidate = Path(sys.base_prefix) / name
            if candidate.is_file():
                exe = candidate
    return str(exe.resolve())


def server_entry(root: Path) -> dict:
    return {"command": stable_python(),
            "args": [str((root / SERVER_REL).resolve()), "--root", str(root.resolve())]}


def server_name(root: Path, host: str) -> str:
    """The name the entry goes under. Antigravity's desktop app runs one server per name for all open projects, so a
    second project with a `wallaby-memory` entry would read the first project's memory. Its entry gets a name of its
    own: the folder name plus four hex digits of the path, so two folders called `app` still differ."""
    if host != "antigravity":
        return SERVER_NAME
    path = str(root.resolve())
    slug = re.sub(r"[^a-z0-9]+", "-", root.resolve().name.lower()).strip("-")[:24].strip("-") or "project"
    return "%s-%s-%s" % (SERVER_NAME, slug, hashlib.sha1(path.encode("utf-8")).hexdigest()[:4])


def detect_hosts(root: Path) -> list[str]:
    return [h for h, (_, _, markers) in HOSTS.items() if any((root / m).exists() for m in markers)]


def pick_hosts(root: Path, spec: str) -> list[str]:
    spec = (spec or "auto").strip().lower()
    if spec == "auto":
        return detect_hosts(root)
    if spec == "none":
        return []
    names = [x.strip() for x in spec.split(",") if x.strip()]
    unknown = [n for n in names if n not in HOSTS]
    if unknown:
        raise CliError("unknown host: %s (known: %s)" % (", ".join(unknown), ", ".join(HOSTS)))
    return names


def install_server(root: Path, dry_run: bool, manifest: dict) -> str:
    """Copy the MCP server into the project so the config can point at a path that stays put."""
    dst = root / SERVER_REL
    if not MCP_SERVER_SRC.is_file():
        raise CliError("the Memory MCP server is missing from this install: %s" % MCP_SERVER_SRC)
    if dst.is_file():
        same = dst.read_bytes() == MCP_SERVER_SRC.read_bytes()
        return "KEEP %s%s" % (SERVER_REL.as_posix(), "" if same else " (differs from this version; left as is)")
    if dst.exists() or dst.is_symlink():
        raise CliError("%s exists and is not a regular file" % SERVER_REL.as_posix())
    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MCP_SERVER_SRC, dst)
        if SERVER_REL.as_posix() not in manifest["created"]:
            manifest["created"].append(SERVER_REL.as_posix())
    return "%s %s" % ("WOULD CREATE" if dry_run else "CREATE", SERVER_REL.as_posix())


def _json_shape(fmt: str, entry: dict) -> tuple[tuple[str, ...], dict]:
    """(keys from the top of the file to the table of servers, server entry) as this client's JSON config expects them.
    OpenCode documents `mcp.servers` and marks server names directly under `mcp` as deprecated; Kilo Code's docs still
    put them directly under `mcp`. Amp's settings file uses the flat key `amp.mcpServers`."""
    if fmt == "vscode":
        return ("servers",), dict({"type": "stdio"}, **entry)
    if fmt == "opencode":
        return ("mcp", "servers"), {"type": "local", "command": [entry["command"]] + entry["args"]}
    if fmt == "kilo":
        return ("mcp",), {"type": "local", "command": [entry["command"]] + entry["args"], "enabled": True}
    if fmt == "amp":
        return ("amp.mcpServers",), entry
    return ("mcpServers",), entry


def _server_table(data, keys: tuple[str, ...]) -> dict:
    """The object that holds the servers, created on the way if missing. Raises ValueError if something else is there."""
    node = data
    for key in keys:
        if not isinstance(node, dict):
            raise ValueError("unexpected structure")
        node = node.setdefault(key, {})
    if not isinstance(node, dict):
        raise ValueError("unexpected structure")
    return node


def _snippet_json(entry: dict, fmt: str = "json", name: str = SERVER_NAME) -> str:
    keys, value = _json_shape(fmt, entry)
    obj = {name: value}
    for key in reversed(keys):
        obj = {key: obj}
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)      # a JSON string is a valid TOML basic string


def _snippet_toml(entry: dict) -> str:
    return "[mcp_servers.%s]\ncommand = %s\nargs = [%s]\n" % (
        SERVER_NAME, _toml_str(entry["command"]), ", ".join(_toml_str(a) for a in entry["args"]))


def _snippet(entry: dict, fmt: str, name: str = SERVER_NAME) -> str:
    return _snippet_toml(entry) if fmt == "toml" else _snippet_json(entry, fmt, name)


def _backup_once(root: Path, path: Path, manifest: dict) -> None:
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    rel = path.relative_to(root).as_posix()
    if not backup.exists():
        shutil.copyfile(path, backup)
    if not any(m.get("file") == rel for m in manifest["modified"]):
        manifest["modified"].append({"file": rel, "backup": backup.relative_to(root).as_posix()})


def write_host(root: Path, host: str, entry: dict, dry_run: bool, manifest: dict) -> tuple[str, str]:
    """Returns (status, message). status: created | added | unchanged | skipped."""
    rel, fmt, _ = HOSTS[host]
    name = server_name(root, host)
    path = root / rel
    if not _inside(root, path):
        raise CliError("refusing to write outside the project: %s" % path)
    if path.is_symlink():
        return "skipped", "%s is a symlink; left alone. Add this yourself:\n%s" % (rel.as_posix(), _snippet(entry, fmt, name))
    would = "WOULD " if dry_run else ""
    if fmt != "toml":
        keys, value = _json_shape(fmt, entry)
        if not path.exists():
            if not dry_run:
                _write_atomic(path, _snippet_json(entry, fmt, name) + "\n")
                manifest["created"].append(rel.as_posix())
            return "created", "%sCREATE %s" % (would, rel.as_posix())
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            servers = _server_table(data, keys)
        except (OSError, ValueError) as e:
            return "skipped", "%s could not be parsed (%s); left alone. Add this yourself:\n%s" % (
                rel.as_posix(), e, _snippet_json(entry, fmt, name))
        if name in servers:
            if servers[name] == value:
                return "unchanged", "KEEP %s (entry already there)" % rel.as_posix()
            return "skipped", "%s already has a different %s entry; left alone. This version would write:\n%s" % (
                rel.as_posix(), name, _snippet_json(entry, fmt, name))
        if not dry_run:
            _backup_once(root, path, manifest)
            servers[name] = value
            _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        return "added", "%sADD entry to %s (backup: %s%s)" % (would, rel.as_posix(), rel.name, BACKUP_SUFFIX)
    # toml: no TOML writer in the standard library, so append one table and never rewrite what is there
    block = _snippet_toml(entry)
    if not path.exists():
        if not dry_run:
            _write_atomic(path, block)
            manifest["created"].append(rel.as_posix())
        return "created", "%sCREATE %s" % (would, rel.as_posix())
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return "skipped", "%s could not be read (%s); left alone. Add this yourself:\n%s" % (rel.as_posix(), e, block)
    header = re.compile(r"(?m)^\s*\[\s*mcp_servers\s*\.\s*(?:\"%s\"|%s)\s*\]" % (re.escape(SERVER_NAME), re.escape(SERVER_NAME)))
    if header.search(text):
        if block.strip() in text:
            return "unchanged", "KEEP %s (entry already there)" % rel.as_posix()
        return "skipped", "%s already has a different %s table; left alone. This version would write:\n%s" % (
            rel.as_posix(), SERVER_NAME, block)
    if not dry_run:
        _backup_once(root, path, manifest)
        _write_atomic(path, text + ("" if text.endswith("\n") or not text else "\n") + ("\n" if text.strip() else "") + block)
    return "added", "%sADD table to %s (backup: %s%s)" % (would, rel.as_posix(), rel.name, BACKUP_SUFFIX)


def write_agy_rule(root: Path, dry_run: bool, manifest: dict) -> str:
    """The Antigravity rule that points its agents at call_mcp_tool. Created once; an existing file is left alone."""
    path = root / AGY_RULE_REL
    text = AGY_RULE.format(name=server_name(root, "antigravity"))
    if path.is_file() and path.read_text(encoding="utf-8", errors="replace") == text:
        return "KEEP %s" % AGY_RULE_REL.as_posix()
    if path.exists() or path.is_symlink():
        return "%s exists and differs; left alone. This version would write:\n%s" % (AGY_RULE_REL.as_posix(), text)
    if not dry_run:
        _write_atomic(path, text)
        manifest["created"].append(AGY_RULE_REL.as_posix())
    return "%s %s" % ("WOULD CREATE" if dry_run else "CREATE", AGY_RULE_REL.as_posix())


def connect(root: Path, hosts_spec: str, dry_run: bool) -> tuple[int, list[str]]:
    """Returns (exit code, hosts whose config now holds our entry)."""
    manifest = _manifest(root)
    hosts = pick_hosts(root, hosts_spec)
    print(install_server(root, dry_run, manifest))
    entry = server_entry(root)
    if not hosts:
        print("No client detected in this project (looked for: %s)." % ", ".join(
            "/".join(m) for _, _, m in HOSTS.values() if m))
        print("Wrote nothing. Pass --hosts %s, or add this to your client:" % ",".join(HOSTS))
        print(_snippet_json(entry))
    wired = []
    for host in hosts:
        status, message = write_host(root, host, entry, dry_run, manifest)
        print("[%s] %s" % (host, message))
        if status in ("created", "added", "unchanged"):
            wired.append(host)
            if host == "antigravity":
                print("[%s] %s" % (host, write_agy_rule(root, dry_run, manifest)))
    if not dry_run:
        manifest["created"] = sorted(set(manifest["created"]))
        _save_manifest(root, manifest)
    return 0, wired


def restore(root: Path) -> int:
    manifest = _manifest(root)
    for m in manifest["modified"]:
        path, backup = root / m["file"], root / m["backup"]
        if backup.is_file() and _inside(root, path):
            shutil.copyfile(backup, path)
            backup.unlink()
            print("RESTORE %s" % m["file"])
        else:
            print("SKIP %s (no backup found)" % m["file"])
    for rel in manifest["created"]:
        path = root / rel
        if path.is_file() and _inside(root, path):
            path.unlink()
            print("REMOVE %s" % rel)
    mp = root / MANIFEST_REL
    if mp.is_file():
        mp.unlink()
    return 0


def handshake(root: Path, entry: dict) -> tuple[bool, str]:
    """Start the server the way a client would and ask for its tools. Read-only: nothing is called."""
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                         "clientInfo": {"name": "wallaby-memory-doctor", "version": VERSION}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    try:
        r = subprocess.run([entry["command"]] + entry["args"], input="".join(json.dumps(x) + "\n" for x in lines),
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=HANDSHAKE_TIMEOUT, cwd=str(root))
    except (OSError, subprocess.SubprocessError) as e:
        return False, "could not start (%s: %s)" % (type(e).__name__, e)
    replies = {}
    for line in (r.stdout or "").splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict) and "id" in msg:
            replies[msg["id"]] = msg
    info = ((replies.get(1) or {}).get("result") or {}).get("serverInfo") or {}
    tools = ((replies.get(2) or {}).get("result") or {}).get("tools") or []
    if not info or not tools:
        tail = (r.stderr or "").strip().splitlines()
        return False, "no tool list came back%s" % (" (%s)" % tail[-1] if tail else "")
    return True, "answers as %s %s with %d tools" % (info.get("name", "?"), info.get("version", "?"), len(tools))


def doctor(root: Path) -> int:
    ok = True
    gov = root / "scripts" / "memory_governance.py"
    if gov.is_file():
        r = subprocess.run([sys.executable, str(gov), "--target", str(root), "doctor"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        tail = (r.stdout or r.stderr or "").strip().splitlines()
        print("governance doctor: %s" % (tail[-1] if tail else "exit %d" % r.returncode))
        ok = ok and r.returncode == 0
    else:
        print("governance doctor: scripts/memory_governance.py is missing (run init first)")
        ok = False
    entry = server_entry(root)
    if not (root / SERVER_REL).is_file():
        print("mcp server: %s is missing" % SERVER_REL.as_posix())
        ok = False
    else:
        good, detail = handshake(root, entry)
        print("mcp server: %s" % detail)
        ok = ok and good
    for host, (rel, fmt, _) in HOSTS.items():
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if fmt != "toml":
            keys, value = _json_shape(fmt, entry)
            try:
                node = json.loads(text)
                for key in keys:
                    node = node.get(key) or {}
                found = node.get(server_name(root, host))
            except (ValueError, AttributeError):
                # Some clients allow comments in these files (Gemini CLI, VS Code). init left such a file alone and
                # printed the entry to add by hand, so there is nothing of ours here to check.
                print("[%s] %s: not plain JSON, not checked; make sure it has the wallaby-memory entry" % (host, rel.as_posix()))
                continue
            if found is None:
                continue
            good = found == value
        else:
            if "[mcp_servers.%s]" % SERVER_NAME not in text:
                continue
            good = _snippet_toml(entry).strip() in text
        print("[%s] %s: %s" % (host, rel.as_posix(), "entry points at this project" if good else "entry differs from this project"))
        ok = ok and good
    print("Doctor: PASS" if ok else "Doctor: FAIL")
    return 0 if ok else 1


def next_steps(root: Path, hosts: list[str]) -> None:
    if not hosts:
        return
    print("")
    print("Next, in each client:")
    for host in hosts:
        print("- " + NEXT_STEP[host].format(name=server_name(root, host)))


def init(root: Path, hosts_spec: str, dry_run: bool) -> int:
    if dry_run:
        print("Dry run: skipping quickstart init and showing what connect would write.")
        return connect(root, hosts_spec, True)[0]
    sys.path.insert(0, str(QUICKSTART_DIR))
    import quickstart  # noqa: E402
    rc = quickstart.init_project(root, REPO_ROOT)
    if rc:
        return rc
    _, wired = connect(root, hosts_spec, False)
    rc = doctor(root)
    if rc == 0:
        next_steps(root, wired)
    return rc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wallaby-memory", description="One-command setup for wallaby-agent-rules.")
    parser.add_argument("--version", action="version", version="wallaby-memory %s" % VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("init", "create the memory files, connect the Memory MCP server, run the checks"),
                       ("connect", "copy the MCP server into the project and write project-level client configs"),
                       ("doctor", "run the checks, including a handshake with the MCP server"),
                       ("restore", "undo what connect wrote")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--target", default=".", help="project root (default: current directory)")
        if name in ("init", "connect"):
            p.add_argument("--hosts", default="auto",
                           help="auto (clients detected in the project), none, or a list: " + ",".join(HOSTS))
            p.add_argument("--dry-run", action="store_true", help="show what would be written; write nothing")
        if name == "init":
            p.add_argument("--connect-wallaby", action="store_true",
                           help="print the sign-up link for a Wallaby API key; nothing is registered for you")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.target).expanduser().resolve()
    try:
        if not root.is_dir():
            raise CliError("the target is not a directory: %s" % root)
        if args.command == "init":
            rc = init(root, args.hosts, args.dry_run)
            if getattr(args, "connect_wallaby", False):
                print("Wallaby API key (optional): sign up at %s" % SIGNUP_URL)
            return rc
        if args.command == "connect":
            rc, wired = connect(root, args.hosts, args.dry_run)
            if not args.dry_run:
                next_steps(root, wired)
            return rc
        if args.command == "doctor":
            return doctor(root)
        if args.command == "restore":
            return restore(root)
    except CliError as e:
        print("wallaby-memory: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
