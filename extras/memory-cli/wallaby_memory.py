#!/usr/bin/env python3
# wallaby-agent-rules 1.5.5 (memory-cli)
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 WALLABY DATA PTY LTD (https://github.com/Dawncoral/wallaby-memory)
"""wallaby_memory.py — one command to set up wallaby-memory in a project.

  wallaby-memory init      [--target DIR] [--hosts auto|none|claude,cursor,...] [--dry-run] [--trust-scripts]
  wallaby-memory connect   [--target DIR] [--hosts ...] [--dry-run] [--trust-scripts]   # only the MCP part of init
  wallaby-memory doctor    [--target DIR] [--trust-scripts]
  wallaby-memory upgrade   [--target DIR] [--apply]                     # replace only the installed MCP server
  wallaby-memory updates   [check|on|off|status] [--target DIR]         # optional GitHub release checks
  wallaby-memory restore   [--target DIR]                               # undo what connect wrote
  wallaby-memory serve     [--root DIR] [server options]                # the Memory MCP server over stdio

`init` runs the existing quickstart init (memory files + governance CLI, never overwriting), copies the Memory MCP
server into the project, writes a `wallaby-memory` entry into each detected client's PROJECT-LEVEL config (Antigravity:
an entry named for the project, plus a rule file that points its agents at call_mcp_tool), and runs the
checks, including a handshake with the server. It ends with `Doctor: PASS` or `Doctor: FAIL`, then lists the one step
each client still asks of you (most clients ask you to approve a project's servers once).

What it will not do:
- It never touches a user-global client config. Setup writes only inside the target project.
- It never overwrites an existing `wallaby-memory` entry that differs, and never rewrites a config it cannot parse;
  in both cases it prints the snippet and the path and leaves the file alone.
- Before the first change to an existing config it keeps one backup next to it (`<name>.wallaby-backup`); `restore`
  puts those back and removes the files this tool created, and nothing the manifest names beyond those. It puts a
  backup back only while the config is still that backup plus the wallaby-memory entry, and removes a created file
  only while it holds nothing else, so a manifest or backup that came with a repository can only take our entry out.
- It never writes through a link that leads out of the project.
- It never runs or wires a script in the project's scripts/ that differs from every copy a wallaby-memory version
  ships: that may be your edit, or code that came with someone else's repository. It lists the file and stops;
  `--trust-scripts` lets that one run go ahead after you have read them; the approval is not stored.

`serve` runs the Memory MCP server this package carries, for a client that starts servers with `uvx` or `npx`
(the MCP Registry entry does). Run `init` in the project first. Release checks keep their settings,
versions and times in ~/.wallaby-memory/updates.json.

Running setup twice changes nothing the second time. Standard library only. Setup works offline.
The MCP server checks GitHub for releases in the background by default. Run `updates off` to opt out.
The same file runs from a repository checkout, from the wheel (`uvx wallaby-memory`) and from the npm package
(`npx wallaby-memory`): it finds the files it installs relative to its own location.
"""
from __future__ import annotations

import argparse
import time
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.5.5"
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
TRUST_HINT = ("Read those files. If you trust them, run again with --trust-scripts. The approval covers that run "
              "only: it is not stored in the project, where a repository could ship a forged one.")

# The four scripts a project gets in scripts/. They are code: the client config runs the server, the server runs the
# governance CLI, and doctor runs all four. This tool runs or wires a project's copy only when it is the copy this
# version ships, a copy some earlier wallaby-memory version shipped (KNOWN_SCRIPT_HASHES), or when this run has
# --trust-scripts. Anything else may be a hand edit or may be someone else's code, so it waits for a person.
PROJECT_SCRIPTS = {
    "scripts/wallaby_memory_mcp.py": MCP_SERVER_SRC,
    "scripts/memory_governance.py": REPO_ROOT / "extras" / "memory-governance" / "memory_governance.py",
    "scripts/health_check.py": REPO_ROOT / "templates" / "health_check.py",
    "scripts/reconcile.py": REPO_ROOT / "templates" / "reconcile.py",
}
# SHA-256 (64 hex digits, CRLF read as LF) of every earlier version of those four files.
# test_an_earlier_release_of_the_scripts_is_recognized fails until the files of this version are listed here too.
KNOWN_SCRIPT_HASHES = frozenset("""
00ab26343dbd0e01ef19d0aff2bec70357f4057e043cc12804e7aa565846d138
02686d0af572a2027a967aef9c976a055927107e675572f2239d20bd0c79d413
053ae9d1d7ec99891fbb97d88cccc644beb1be56167433c6410b7b9fb2ac90ec
222f45997b949bcc306f6516f8c3bc334410fd90140dbe08ec780dce5a8a65d5
2272c708da713e4577f8608d2781d0e0dc15ba9d9584faba1eab6fa5ffdb1e56
280d89e5f293dcc01d22f0d72338f83798698a22a2351c38bc6cb0713843a6c3
2895507f0b1df166184a907e86e46c4acfd7a898c959e3e103770145e242f57a
2979ba80ca12561f565104f55208ebcd7475b435012b06106e69835d5aa8aa82
333c57b07cb0054503ac14d682dc35b2dad876a14ef440c6fdaaae4f5f743698
37944e521500b1fee81c8f85d51484fae26a024b900cfcd1495eb25e56155425
3b1b7d1b76eec15afe1bbcc0ea2deb75ebc5a4000b06e3633194bc138b6eb505
3f2c26a12cb651c3fab02b5b0aee720e89476f433c6a481a44815617f8cb55f6
40d4a1acffa69c36450165d2e3314cfedd805387485bab35c4ed28216de65615
4170687e7cbe3bf1111112cec6e693518cbf0539398a2f813d1a943bcb745187
4205cc1906d71f72b0d90eafe96757778aad3007c0460157352442a9cce100c4
430fcdf6507114abfcc29e6def79c5bf60f3b5c617c7196f644306c6a604b678
4337160f6941d35d53877e9b04128dfa135acd74b2dee331c5d0f78bfbcf90ab
49161fdba4983cf0577d365b7328efd15301030d39be5e1f0d8aa21a934818ce
493c5fece0628aa9b4bbf4fae0a6b2bd5147d20bfa7d55101a20ff8ebe36f557
5042772897020ada67d77537236839fd2b5dcfa8d5fd50ff7445804112cc9d0b
52496fc7826601eb66435bf6685c2f4cdbb872d49feddbdea0f54f600f3169a4
52a3b81dffcb055c47e3b960c22b9dba7ab4f582b194873b292664e25863fc69
53107b4cb8ccf4a9a8fbb52b436c70543211a6b5050857bbb8d23e6d45d47ba0
550383e0a7a01fd6569c36b9e3141dcea2c9a3cebbceeaa699bbc71db5020a3a
574a4fb46239ff037c1d2483d610728dbf58b43821e816710bc37135ff702218
597462ad86ff920ae2bba1818d0f525f7b5b100a09e5f82ed67ffae8a397bbb5
5e6c42d7974a1f4902dfa9db3bd3d5a127166c10bef636daf6337a215db2cb38
5f51d42dd8192f8550a10a990b7370d00c56a6cfa8a9dc9809bc9f86ae8e8c65
5f7acc7d53fe65682f67a074aa4a3a5e245086f81558c3c252ab049daa0cce07
60b55a0681cf359c46f680221483972372563acbd928e490e98326455b3913ca
61333eb503bd6f668e6045d723478cb3451f3c1a51dbf46b1682eee68567dbfa
6371ec1b4262f9afcf7142112a4994aead31889e41f109c20c6990df9cde2547
64b634e19068c0b6295527bcbb5fcca5b8fbdeb164b8207fe617f81dcb7f242a
671d14a009d06d63daaf93e4d3eecf70fdc0b5ff38f3fd452ce7373b63b6599d
6ba3550ca1b3a0e603522312b61d4f58b96b71eacfaa2725fdb9e295389aa5de
6be87fcf8aadfa882987ec6648cfff71a5bebab91fc3f29e738ea49bb428fab1
6d387d824dddcdb41c074c2a87dae94ec0145c65d78300e3f224a8be070533f6
6d726fe479ada601fd606b419c6297e98dc074fba3f8fb3e7b6e8921d1448c8b
6f1ebc0b01180f1732682e375ea59e8728233ecb5f74244b98612a372fe617bc
73ef08f486c52289c32fa35df78a842b56507a916c776a55876dfd0fcc4b7951
74d84fece81945e722f0fd676059ee647edb0ce2fc7da765baedfa6e04eb1af6
797f3d286ad1000e5ab105dc70dbf040522a37d8d6ba0cba8ab250d9cb45cfce
79b8f4041aa2c167a178dcd1d450d482849dd4e7f03bdae4c385752d32acef8e
7b232791aeb2ec2e092c034e7cec1ff83f4ea665da3c818911a43b2782add323
83074e2b8c10ca2eea6b2f2279e868f0ce8e6a30c31f8ca56745d294b8cb79cd
840309163126de0e3df611184c15a77eecbc58107cbd12bbe156088e46fd450a
855c515ac680110dd09dbdc011383a2cdb9bdffc86b3f9c00e13f0685540b4f1
894124a070c1badd7948278e66d5337de739d0650b12bb9609ca77aa06f2817d
8c9f074c640fdde5845866a2b2b9fb8c30fff741e613a620649526971355c51d
92aa2ffc7bd67087de96131b5ed68a118ee2fd8279a0ed580b62576668813250
958d2459581bc40afe16c93a31ca5e7833fbf4e374fd58d5f289e841ce99dc32
9ad36874335899001a15690855a6b8409d5cb09d78cde2e57c7f389893c13ec4
9b20e560b9ba2f0e8dbbdc8a91a44e12dcb4d4a08e4f6dca66da066a36f18500
9ec52dd3ece7dfe8d45ec55d2e063295ab7d91464a2c45d647984f417366a6fc
a38bca5772f3c70a673182cbcce2b37d5f08431bfcc43d52eddda86e30b2d36b
a44bd134e8c7ebdd0f01d6d48adce1d950a4de634f574c81f7720c39ad9c2ca2
a6de7f3a0de897b9477ca317023123333645f16a4cf2158cf0e1f4916effc5a7
a7b6bec50c5641328a288ac09795130366478fd360098bba4822bc4ccbfa84ff
a81c5c25685e73605550d3a5ea1c0d44ed57ab2f3b8834d63eaf70e80a90d846
aba5d2df2d1f05054a8184a1914f079f33d977106a4c5fa7d8c39212ab5cae22
ae4092b5b577fff0965aaa4e21e6c50078ec71d240d318ee74c50730c21233e0
b00987b7c1a0824facda9abdeed1e7f8ebf2293ce8e6bcb8ab92e9703deae2f5
b06968249b6932f2c0c100fc5617a645eb618865b97c034c6622903aaf914eb7
b19d50153da2eea097b5930babc8cd868c6a09cfec30e5913cc90d89f1b1cd27
b9be657204c90acfdede57b5609bc8640080b10a9e1fe2aa7201da29a6e39666
c1383d78505b3ee6aceec9c8732fe4c3ad862bb9774c2ee08d95f56c5848606e
c6e5ab87fdc4959cc01549fffc88a54307117c843efaf48e6e96b4c15cb5317a
c78ffea5b2ea80e2990f16d5946755748eba1683430ca8b6262dc9df8d87b001
c9746205689e5213e788899c7601fc9a642cfefa62ad17bc28d7b1b65e245484
cfbec45adf75522b612d0d35f321ea1773f3603a3778c0a350afd73ee3923c7d
d168e2c84af9ac49f5aee1191c6bba8a4a33265bfba5cb4993bcad0e6fe7f377
d2c684dc45994eb8735f63a69e0464cf7489e6c08230460740367f2c42b238d4
d7f8fc1908c87af77238b10c7e4cea8f35241839866bd83ce0fba182dec7fbc9
daee09830ba4b3fd62b8704da6270efc61a9590b1148ec6a3801f9e145bedec2
dfac586f5bcf97c1c03ed06b27c3e642a6e25bbff6c827e7795d745e1f843c73
e0abeaf7accafaa090a13816fb99a2281e1aa580611eee65b93e788931af9f7c
e0e0e8b4d8ba1751ecc337c0f5d2a7a2acf8a4c990be09144ee0f8843d2523a6
e264dd11d597d1cb68d864817b58ccd9d65ccf8c640c243957ba381f7127a7cf
e608a348bf17d14fd9e62e6c206c7636242c0c3bf03f28200493fec376daff3c
e73fb59cdbd11623f789c4e5fa8e2484cf2caebc902ba7b6463f9d9564a6e230
eb01f0ffa61a42dc0e1c7dfb0cca8254dafb832c8813f56acbb39ed009906002
ec3b6daea79a8feb6f59319868afaeb216dab51806638513f28c20689d52216d
eda725dabb3c202f0ad1de521a9f0d7d6b0dffed541eac8e538d3bcd3eda05f0
ef9273b4fb5f7d6e3f53fd77ca837de93161b02afcc28a206ac32ad4ec18deda
efc241ba914d25f92d7fa1f386dd6778c186d5cf1394e84236694940595d5191
f3b28145eead4302ec43f8d055da777400b417ad7cb370429d2d1797a6fef100
f98ea03b02b61e55b7315c25d23d2c4fb61097256af72841a83b4a3749743230
fcb2ac9a26699aeee66338389f9a4d2438e34cae3eda8536398cc3b073f743f9
""".split())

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
    "workbuddy": (Path(".workbuddy") / "mcp.json", "json", (".workbuddy",)),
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
    "workbuddy": "WorkBuddy: open this project. WorkBuddy reads .workbuddy/mcp.json as this project's config.",
}


class CliError(Exception):
    pass


def _write_atomic(path: Path, text: str, *, private: bool = False) -> None:
    """Write through a temporary file. The file keeps its permissions; a new one gets the usual ones (umask)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if private:
        mode = 0o600  # A group-writable pin would be rejected by the running server.
    elif path.is_file():
        mode = path.stat().st_mode & 0o777
    else:
        mask = os.umask(0)
        os.umask(mask)
        mode = 0o666 & ~mask
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# >>> paths v1 >>>  (source: extras/shared/paths.py | python3 extras/embed.py sync)
def is_inside_root(root, path):
    """Compare resolved paths, including on systems where drives can differ."""
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False
# <<< paths v1 <<<


# >>> reload_trust v1 >>>  (source: extras/shared/reload_trust.py | python3 extras/embed.py sync)
import hashlib
import os
import stat
from pathlib import Path


def _trusted_location(path, directory):
    st = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(st.st_mode) or (not directory and st.st_nlink != 1)
            or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (os.name == "posix" and (st.st_uid != os.getuid() or st.st_mode & 0o022))):
        raise OSError("unsafe reload trust location")


def reload_record(script, project, *, create=False):
    """Only the installer creates records. Bind each approval to one absolute script path."""
    script = Path(script)
    if script.is_symlink() or script.parent.is_symlink():
        raise OSError("linked server path")
    home = Path.home()
    if not home.is_absolute():
        raise OSError("no home directory")
    base = home.resolve() / ".wallaby-memory"
    roots = {Path(project).resolve(), script.parent.resolve()}
    if script.parent.name == "scripts":
        roots.add(script.parent.parent.resolve())
    if any(base == root or root in base.parents for root in roots):
        raise OSError("reload trust must live outside the project")
    for folder in (base, base / "reload"):
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
        _trusted_location(folder, True)
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(script.resolve())))).hexdigest()
    path = base / "reload" / (key + ".sha256")
    if not create or os.path.lexists(path):
        _trusted_location(path, False)
    return path
# <<< reload_trust v1 <<<


# >>> script_hash v1 >>>  (source: extras/shared/script_hash.py | python3 extras/embed.py sync)
def _script_digest(data: bytes) -> str:
    """Match entire script releases across Git LF and CRLF checkouts."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
# <<< script_hash v1 <<<


def _script_hash(path: Path) -> str:
    return _script_digest(path.read_bytes())


def untrusted_scripts(root: Path) -> list:
    """(rel, hash) of each project script this tool will not run or wire without --trust-scripts; see PROJECT_SCRIPTS."""
    out = []
    for rel, src in PROJECT_SCRIPTS.items():
        path = root / rel
        if not (path.exists() or path.is_symlink()):
            continue
        if path.is_symlink() or not path.is_file() or not is_inside_root(root, path):
            out.append((rel, "not a regular file inside the project"))
            continue
        h = _script_hash(path)
        if (src.is_file() and h == _script_hash(src)) or h in KNOWN_SCRIPT_HASHES:
            continue
        out.append((rel, h))
    return out


def check_scripts(root: Path, trust: bool) -> bool:
    """True when every project script may run. --trust-scripts approves them for this run only."""
    bad = untrusted_scripts(root)
    if not bad:
        return True
    if trust and all(re.fullmatch(r"[a-f0-9]{64}", h) for _, h in bad):
        for rel, h in bad:
            print("TRUST %s (sha256 %s, this run only, with --trust-scripts)" % (rel, h))
        return True
    print("These project scripts are not a copy any wallaby-memory version ships:")
    for rel, h in bad:
        print("  %s (%s)" % (rel, h if len(h) != 64 else "sha256 %s" % h))
    print("They are code that the client config, the server and doctor would run. Nothing was run or wired.")
    print(TRUST_HINT)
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
    path = root / MANIFEST_REL
    if not is_inside_root(root, path):
        raise CliError("refusing to write outside the project: %s" % path)
    _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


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


def _split_entry(fmt: str, obj) -> tuple | None:
    """(command, args, the other keys) of a server entry in this client's shape; None for any other shape."""
    if not isinstance(obj, dict):
        return None
    rest = dict(obj)
    if fmt in ("opencode", "kilo"):
        cmd = rest.pop("command", None)
        if not (isinstance(cmd, list) and cmd and all(isinstance(x, str) for x in cmd)):
            return None
        return cmd[0], cmd[1:], rest
    command, args = rest.pop("command", None), rest.pop("args", None)
    if not isinstance(command, str) or not isinstance(args, list):
        return None
    return command, args, rest


def match_entry(fmt: str, found, value) -> str | None:
    """"same" when found is the entry this run would write; "other-python" when it starts the same server for the
    same project with another interpreter that is still there (init under one Python, doctor under another); None
    otherwise. The interpreter is checked by starting the server with it (doctor), not by its name."""
    if found == value:
        return "same"
    a, b = _split_entry(fmt, found), _split_entry(fmt, value)
    if a and b and a[1] == b[1] and a[2] == b[2] and shutil.which(a[0]):
        return "other-python"
    return None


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
    if not is_inside_root(root, dst):
        raise CliError("refusing to write outside the project: %s leads to %s" % (SERVER_REL.as_posix(), dst.resolve()))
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
        _save_manifest(root, manifest)   # after every change, so restore still works when a later step fails
    return "%s %s" % ("WOULD CREATE" if dry_run else "CREATE", SERVER_REL.as_posix())


def upgrade_server(root: Path, apply: bool) -> int:
    """Only replace a recognized server with the one bundled in this installer."""
    dst = root / SERVER_REL
    try:
        if (dst.parent.is_symlink() or dst.is_symlink() or not dst.is_file()
                or not is_inside_root(root, dst) or dst.stat().st_nlink != 1):
            raise CliError("upgrade needs an installed server at a regular, unlinked project path")
        with dst.open("rb") as installed:
            old = installed.read(2 * 1024 * 1024 + 1)
        if len(old) > 2 * 1024 * 1024 or _script_digest(old) not in KNOWN_SCRIPT_HASHES:
            raise CliError("upgrade stopped: the installed server has local or unknown changes")
        if b'SERVER_NAME = "wallaby-memory-mcp"' not in old:
            raise CliError("upgrade stopped: the target is not a Memory MCP server")
        data = MCP_SERVER_SRC.read_bytes()
        if (_script_digest(data) not in KNOWN_SCRIPT_HASHES
                or b'SERVER_NAME = "wallaby-memory-mcp"' not in data):
            raise CliError("upgrade stopped: unrecognized server in this installer")
        if data == old:
            print("Server already current.")
            return 0
        if not apply:
            print("DRY RUN: replace only %s and record its digest outside the project. Use --apply." % SERVER_REL)
            return 0
        record = reload_record(dst, root, create=True)
        # Bind the approval to the installer bytes, never to bytes reread from the destination.
        _write_atomic(record, hashlib.sha256(data).hexdigest() + "\n", private=True)
        if dst.is_symlink() or dst.parent.is_symlink() or dst.read_bytes() != old:
            raise CliError("upgrade stopped: the installed server changed")
        _write_atomic(dst, data.decode("utf-8"))
    except (OSError, ValueError, RuntimeError) as exc:
        raise CliError("could not upgrade the server: %s" % exc) from exc
    print("UPGRADED %s. The next request can load it on POSIX." % SERVER_REL)
    return 0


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


def _snippet_toml_inline(entry: dict) -> str:
    return '"%s" = { command = %s, args = [%s] }\n' % (
        SERVER_NAME, _toml_str(entry["command"]), ", ".join(_toml_str(a) for a in entry["args"]))


def _toml_appended(text: str, block: str) -> str:
    """The file after connect appends block to text. restore rebuilds it the same way to check a backup."""
    return text + ("" if text.endswith("\n") or not text else "\n") + ("\n" if text.strip() else "") + block


def _snippet(entry: dict, fmt: str, name: str = SERVER_NAME) -> str:
    return _snippet_toml(entry) if fmt == "toml" else _snippet_json(entry, fmt, name)


def _backup_once(root: Path, path: Path, manifest: dict) -> None:
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    rel = path.relative_to(root).as_posix()
    if not backup.exists():
        shutil.copy2(path, backup)      # keeps the permissions: a config readable only by you stays that way
    if not any(m.get("file") == rel for m in manifest["modified"]):
        manifest["modified"].append({"file": rel, "backup": backup.relative_to(root).as_posix()})


def write_host(root: Path, host: str, entry: dict, dry_run: bool, manifest: dict) -> tuple[str, str]:
    """Returns (status, message). status: created | added | unchanged | skipped."""
    rel, fmt, _ = HOSTS[host]
    name = server_name(root, host)
    path = root / rel
    if not is_inside_root(root, path):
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
                _save_manifest(root, manifest)
            return "created", "%sCREATE %s" % (would, rel.as_posix())
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            servers = _server_table(data, keys)
        except (OSError, ValueError) as e:
            return "skipped", "%s could not be parsed (%s); left alone. Add this yourself:\n%s" % (
                rel.as_posix(), e, _snippet_json(entry, fmt, name))
        if name in servers:
            same = match_entry(fmt, servers[name], value)
            if same:
                return "unchanged", "KEEP %s (entry already there%s)" % (
                    rel.as_posix(), "" if same == "same" else ", started with %s" % _split_entry(fmt, servers[name])[0])
            return "skipped", "%s already has a different %s entry; left alone. This version would write:\n%s" % (
                rel.as_posix(), name, _snippet_json(entry, fmt, name))
        if not dry_run:
            _backup_once(root, path, manifest)
            _save_manifest(root, manifest)
            servers[name] = value
            _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        return "added", "%sADD entry to %s (backup: %s%s)" % (would, rel.as_posix(), rel.name, BACKUP_SUFFIX)
    # toml: no TOML writer in the standard library, so append one table and never rewrite what is there
    block = _snippet_toml(entry)
    if not path.exists():
        if not dry_run:
            _write_atomic(path, block)
            manifest["created"].append(rel.as_posix())
            _save_manifest(root, manifest)
        return "created", "%sCREATE %s" % (would, rel.as_posix())
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return "skipped", "%s could not be read (%s); left alone. Add this yourself:\n%s" % (rel.as_posix(), e, block)
    state, found = toml_entry(text)
    if state == "found":
        same = match_entry("toml", found, entry)
        if same:
            return "unchanged", "KEEP %s (entry already there%s)" % (
                rel.as_posix(), "" if same == "same" else ", started with %s" % found["command"])
        return "skipped", "%s already has a different %s entry; left alone. This version would write:\n%s" % (
            rel.as_posix(), SERVER_NAME, block)
    if state == "unparsable":
        return "skipped", "%s could not be parsed as TOML; left alone. Add this yourself:\n%s" % (rel.as_posix(), block)
    if state == "unreadable":
        return "skipped", ("%s holds TOML that this Python cannot read, so this run cannot tell whether the entry "
                           "is there; left alone. Python 3.11 or newer reads it. Or add this yourself:\n%s") % (
                               rel.as_posix(), block)
    if state == "inline":
        return "skipped", ("%s writes mcp_servers as an inline table, and TOML lets no table join one; left alone. "
                           "Add this inside its braces yourself:\n%s") % (rel.as_posix(), _snippet_toml_inline(entry))
    after = _toml_appended(text, block)
    if not _toml_valid(after):
        return "skipped", "%s would stop being valid TOML with the table appended; left alone. Add this yourself:\n%s" % (
            rel.as_posix(), block)
    if not dry_run:
        _backup_once(root, path, manifest)
        _save_manifest(root, manifest)
        _write_atomic(path, after)
    return "added", "%sADD table to %s (backup: %s%s)" % (would, rel.as_posix(), rel.name, BACKUP_SUFFIX)


def _tomllib():
    try:
        import tomllib  # Python 3.11+
        return tomllib
    except ImportError:
        return None


def _toml_valid(text: str) -> bool:
    """False when Python can read TOML (3.11+) and says text is not valid; True when it cannot check."""
    lib = _tomllib()
    if lib is None:
        return True
    try:
        lib.loads(text)
        return True
    except lib.TOMLDecodeError:
        return False


_TOML_ESCAPE = re.compile(r'\\(?:([btnfr"\\])|u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|([ \t]*\r?\n[ \t\r\n]*))|\\')
_TOML_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
_TOML_SCALAR = re.compile(r"[^\s,\]}#]+")


class _TomlReader:
    """Reads TOML into dicts and lists for Python before 3.11, which has no tomllib. Strings, numbers, booleans,
    arrays over several lines, inline tables, dotted keys, tables and arrays of tables are read as tomllib reads them;
    a date or a time comes back as ("?", its text). Anything else raises ValueError, and the caller then says it could
    not check the file instead of guessing (an outside review found the old line-by-line reader calling a valid
    multi-line entry different, 2026-12-15)."""

    def __init__(self, text: str):
        self.s, self.i = text, 0

    def fail(self, what: str):
        raise ValueError("TOML: %s at character %d" % (what, self.i))

    def peek(self) -> str:
        return self.s[self.i:self.i + 1]

    def spaces(self) -> None:
        while self.peek() in (" ", "\t") and self.peek():
            self.i += 1

    def blank(self) -> None:
        """Spaces, line breaks and comments: what may sit between the items of an array."""
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif c == "#":
                end = self.s.find("\n", self.i)
                self.i = len(self.s) if end < 0 else end
            else:
                return

    def key(self) -> list:
        parts = []
        while True:
            self.spaces()
            c = self.peek()
            if c == '"' and not self.s.startswith('"""', self.i):
                parts.append(self.string('"'))
            elif c == "'" and not self.s.startswith("'''", self.i):
                parts.append(self.string("'"))
            else:
                m = _TOML_BARE_KEY.match(self.s, self.i)
                if not m:
                    self.fail("a key")
                parts.append(m.group(0))
                self.i = m.end()
            self.spaces()
            if self.peek() != ".":
                return parts
            self.i += 1

    def string(self, quote: str) -> str:
        multi = self.s.startswith(quote * 3, self.i)
        start = self.i + (3 if multi else 1)
        j = start
        while True:
            if j >= len(self.s) or (not multi and self.s[j] == "\n"):
                self.fail("a string with no end")
            if quote == '"' and self.s[j] == "\\":
                j += 2
                continue
            if self.s[j] == quote and (not multi or self.s.startswith(quote * 3, j)):
                break
            j += 1
        run = 1
        if multi:                       # """a"""" is the text a": up to two quotes before the closing three
            while self.s.startswith(quote, j + run):
                run += 1
            if run > 5:
                self.fail("too many quotes")
        body = self.s[start:j + run - (3 if multi else 1)]
        self.i = j + run
        if multi:
            body = body[2:] if body.startswith("\r\n") else body[1:] if body.startswith("\n") else body
        if quote == "'":
            return body

        def unescape(m):
            if m.group(1):
                return {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}[m.group(1)]
            if m.group(2) or m.group(3):
                return chr(int(m.group(2) or m.group(3), 16))
            if m.group(4) is not None and multi:
                return ""
            raise ValueError("TOML: an escape this reader does not know")
        return _TOML_ESCAPE.sub(unescape, body)

    def value(self):
        c = self.peek()
        if c in ('"', "'"):
            return self.string(c)
        if c == "[":
            self.i += 1
            out = []
            while True:
                self.blank()
                if self.peek() == "]":
                    self.i += 1
                    return out
                out.append(self.value())
                self.blank()
                if self.peek() == ",":
                    self.i += 1
                elif self.peek() != "]":
                    self.fail("',' or ']' in an array")
        if c == "{":
            self.i += 1
            out = {}
            self.blank()
            while self.peek() != "}":
                keys = self.key()
                if self.peek() != "=":
                    self.fail("'=' in an inline table")
                self.i += 1
                self.spaces()
                self.put(out, keys, self.value())
                self.blank()
                if self.peek() == ",":
                    self.i += 1
                    self.blank()
                elif self.peek() != "}":
                    self.fail("',' or '}' in an inline table")
            self.i += 1
            return out
        m = _TOML_SCALAR.match(self.s, self.i)
        if not m:
            self.fail("a value")
        token = m.group(0)
        self.i = m.end()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token) and re.match(r" \d{2}:", self.s[self.i:self.i + 4]):
            m = _TOML_SCALAR.match(self.s, self.i + 1)
            token += " " + m.group(0)
            self.i = m.end()
        if token in ("true", "false"):
            return token == "true"
        plain = token.replace("_", "")
        try:
            return int(plain, 0)
        except ValueError:
            pass
        try:
            return float(plain)
        except ValueError:
            pass
        if re.match(r"\d{2}:\d{2}|\d{4}-\d{2}-\d{2}", token):
            return ("?", token)
        self.fail("a value")

    def put(self, table: dict, keys: list, value) -> None:
        for k in keys[:-1]:
            table = table.setdefault(k, {})
            if not isinstance(table, dict):
                self.fail("a key that is already a value")
        if keys[-1] in table:
            self.fail("a key given twice")
        table[keys[-1]] = value

    def table(self, root: dict, keys: list) -> dict:
        node = root
        for k in keys:
            node = node.setdefault(k, {})
            if isinstance(node, list) and node and isinstance(node[-1], dict):
                node = node[-1]
            if not isinstance(node, dict):
                self.fail("a table that is already a value")
        return node

    def document(self) -> dict:
        root = {}
        current = root
        while True:
            self.blank()
            if self.i >= len(self.s):
                return root
            if self.s.startswith("[[", self.i):
                self.i += 2
                keys = self.key()
                if not self.s.startswith("]]", self.i):
                    self.fail("']]'")
                self.i += 2
                rows = self.table(root, keys[:-1]).setdefault(keys[-1], [])
                if not isinstance(rows, list):
                    self.fail("an array of tables that is already a value")
                current = {}
                rows.append(current)
            elif self.peek() == "[":
                self.i += 1
                keys = self.key()
                if self.peek() != "]":
                    self.fail("']'")
                self.i += 1
                current = self.table(root, keys)
            else:
                keys = self.key()
                if self.peek() != "=":
                    self.fail("'='")
                self.i += 1
                self.spaces()
                self.put(current, keys, self.value())
            self.spaces()
            if self.peek() == "#":
                self.blank()
                continue
            if self.i < len(self.s) and self.s[self.i] not in "\r\n":
                self.fail("the end of the line")


def toml_entry(text: str) -> tuple:
    """(state, our entry) in a Codex config. state: found | absent | unparsable | unreadable | inline (mcp_servers
    is an inline table at the top, which no table may join). The entry is a dict: command and args, plus any other
    key. unreadable: Python before 3.11 has no tomllib and the reader above could not follow the file, so this run
    cannot say whether the entry is there or right. A table header is not the only way to write the entry, and
    appending a second definition would make the whole file invalid TOML."""
    lib = _tomllib()
    if lib is not None:
        try:
            data = lib.loads(text)
        except lib.TOMLDecodeError:
            return "unparsable", None
    else:
        try:
            data = _TomlReader(text).document()
        except (ValueError, IndexError, AttributeError):
            return "unreadable", None
    servers = data.get("mcp_servers") if isinstance(data.get("mcp_servers"), dict) else {}
    if SERVER_NAME in servers:
        mine = servers[SERVER_NAME]
        return "found", (dict(mine) if isinstance(mine, dict) else {"?": mine})
    section = None
    for line in text.splitlines():
        m = re.match(r"\s*\[\s*([^\]]+?)\s*\]\s*(?:#.*)?$", line)
        if m:
            section = m.group(1).replace(" ", "")
            continue
        if section is None and re.match(r"\s*mcp_servers\s*=", line):
            return "inline", None
    return "absent", None


def write_agy_rule(root: Path, dry_run: bool, manifest: dict) -> str:
    """The Antigravity rule that points its agents at call_mcp_tool. Created once; an existing file is left alone."""
    path = root / AGY_RULE_REL
    if not is_inside_root(root, path):
        raise CliError("refusing to write outside the project: %s" % path)
    text = AGY_RULE.format(name=server_name(root, "antigravity"))
    if path.is_file() and path.read_text(encoding="utf-8", errors="replace") == text:
        return "KEEP %s" % AGY_RULE_REL.as_posix()
    if path.exists() or path.is_symlink():
        return "%s exists and differs; left alone. This version would write:\n%s" % (AGY_RULE_REL.as_posix(), text)
    if not dry_run:
        _write_atomic(path, text)
        manifest["created"].append(AGY_RULE_REL.as_posix())
        _save_manifest(root, manifest)
    return "%s %s" % ("WOULD CREATE" if dry_run else "CREATE", AGY_RULE_REL.as_posix())


def connect(root: Path, hosts_spec: str, dry_run: bool, trust: bool = False) -> tuple[int, list[str]]:
    """Returns (exit code, hosts whose config now holds our entry)."""
    manifest = _manifest(root)
    hosts = pick_hosts(root, hosts_spec)
    if not check_scripts(root, trust):
        return 1, []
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


def _ours(root: Path, rel) -> Path | None:
    """The path for a manifest entry, when it names a file this tool writes and is a plain file in the project.
    The manifest sits inside the project, so anyone who can change the project can change it: restore believes it
    only where it agrees with what connect can write."""
    if not isinstance(rel, str):
        return None
    allowed = {SERVER_REL.as_posix(), AGY_RULE_REL.as_posix()} | {r.as_posix() for r, _, _ in HOSTS.values()}
    if rel not in allowed:
        return None
    path = root / rel
    if path.is_symlink() or not path.is_file() or not is_inside_root(root, path):
        return None
    return path


def _host_of(rel: str) -> tuple:
    for host, (r, fmt, _) in HOSTS.items():
        if r.as_posix() == rel:
            return host, fmt
    return None, None


def _only_ours_added(root: Path, rel: str, now_text: str, old_text) -> bool:
    """True when now_text is old_text plus the wallaby-memory entry and nothing else, which is what connect writes
    (old_text None: the file did not exist). The manifest and the backup sit inside the project, where a repository
    can ship forged ones, so restore puts a backup back, or removes a file, only when this holds: then it can only
    take out our entry."""
    host, fmt = _host_of(rel)
    if host is None:
        return False
    entry = server_entry(root)
    if fmt == "toml":
        state, mine = toml_entry(now_text)
        if state != "found" or not match_entry("toml", mine, entry):
            return False
        if old_text is not None and toml_entry(old_text)[0] != "absent":
            return False
        return _toml_appended(old_text or "", _snippet_toml(mine)) == now_text
    keys, value = _json_shape(fmt, entry)
    name = server_name(root, host)
    try:
        now = json.loads(now_text)
        old = json.loads(old_text) if old_text is not None else {}
        table = now
        for key in keys:
            table = table[key]
        mine = table[name]
        node = old
        for key in keys:
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, dict) and name in node:
            return False
        if not match_entry(fmt, mine, value):
            return False
        _server_table(old, keys)[name] = mine
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return old == now


def _created_by_us(root: Path, rel: str, path: Path) -> bool:
    """A file the manifest says connect created still holds only what connect wrote."""
    try:
        if rel == SERVER_REL.as_posix():
            h = _script_hash(path)
            return h == _script_hash(MCP_SERVER_SRC) or h in KNOWN_SCRIPT_HASHES
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if rel == AGY_RULE_REL.as_posix():
        return text == AGY_RULE.format(name=server_name(root, "antigravity"))
    return _only_ours_added(root, rel, text, None)


def restore(root: Path) -> int:
    mp = root / MANIFEST_REL
    if mp.is_symlink() or not is_inside_root(root, mp):
        raise CliError("refusing to read %s: it leads outside the project" % MANIFEST_REL.as_posix())
    manifest = _manifest(root)
    for m in manifest["modified"]:
        m = m if isinstance(m, dict) else {}
        rel = m.get("file")
        path = _ours(root, rel)
        backup = root / (str(rel) + BACKUP_SUFFIX)
        if path is None or m.get("backup") != str(rel) + BACKUP_SUFFIX or not backup.is_file() \
                or backup.is_symlink() or not is_inside_root(root, backup):
            print("SKIP %s (no backup of ours found)" % rel)
            continue
        try:
            ours = _only_ours_added(root, rel, path.read_text(encoding="utf-8"), backup.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            ours = False
        if not ours:
            print("SKIP %s (it is no longer its backup plus the wallaby-memory entry: it changed after connect, or the "
                  "backup is not ours; remove the entry by hand, the backup stays at %s)" % (rel, rel + BACKUP_SUFFIX))
            continue
        shutil.copyfile(backup, path)
        backup.unlink()
        print("RESTORE %s" % rel)
    for rel in manifest["created"]:
        path = _ours(root, rel)
        if path is None:
            print("SKIP %s (not a file this tool writes)" % rel)
        elif not _created_by_us(root, rel, path):
            print("SKIP %s (it holds more than what connect wrote; left alone)" % rel)
        else:
            path.unlink()
            print("REMOVE %s" % rel)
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
                           timeout=HANDSHAKE_TIMEOUT, cwd=str(root),
                           env=dict(os.environ, WALLABY_MEMORY_NO_NETWORK="1"))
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


def project_versions(root: Path) -> None:
    """Compare the project's actual scripts with this installer, without running them."""
    different = []
    for rel, src in PROJECT_SCRIPTS.items():
        path = root / rel
        if not (path.exists() or path.is_symlink()):
            continue
        if path.is_symlink() or not path.is_file() or not is_inside_root(root, path):
            different.append(f"{rel} (cannot verify)")
            continue
        try:
            with path.open("rb") as f:
                raw = f.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                different.append(f"{rel} (too large to verify)")
                continue
            h = _script_digest(raw)
            if src.is_file() and h == _script_hash(src):
                continue
        except OSError:
            different.append(f"{rel} (cannot verify)")
            continue
        label = "local or unknown copy"
        if h in KNOWN_SCRIPT_HASHES:
            match = re.search(rb'^(?:RULES_VERSION|VERSION) = "([0-9]+\.[0-9]+\.[0-9]+)"',
                              raw, re.M)
            label = "shipped with " + match[1].decode("ascii") if match else "other release"
        different.append(f"{rel} ({label})")
    if different:
        print(f"Project scripts differ from wallaby-memory {VERSION}. A passing check only confirms setup.")
        for note in different:
            print("  " + note)
        print("Review the migration steps before replacing any files: " + RELEASE_URL)


# >>> file_lock v1 >>>  (source: extras/shared/file_lock.py | python3 extras/embed.py sync)
import errno
import stat
from pathlib import Path

WINDOWS = os.name == "nt"
LOCK_WAIT = 10.0


class LockError(RuntimeError):
    pass


class FileLock:
    """One inode per resource. The kernel releases ownership on exit, even after a crash."""

    def __init__(self, path, wait=LOCK_WAIT, *, create=True):
        self.path, self.wait, self.create = Path(path), wait, create
        self.fd = None

    @staticmethod
    def _lock(fd):
        if os.name == "nt":
            import msvcrt
            # Byte zero may be past EOF. Each open starts at offset zero.
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def __enter__(self):
        if self.fd is not None:
            raise LockError("lock already held")
        if self.create:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.parent.is_symlink() or self.path.is_symlink():
            raise LockError("refusing a linked lock or lock directory")
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        if self.create:
            flags |= os.O_CREAT
        deadline = time.monotonic() + self.wait
        while True:
            try:
                fd = os.open(str(self.path), flags, 0o600)
            except PermissionError:
                if not WINDOWS:
                    raise
            else:
                try:
                    st = os.fstat(fd)
                    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                            or not os.path.samestat(st, self.path.lstat())):
                        raise LockError("expected a regular lock file")
                    try:
                        self._lock(fd)
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                            raise
                    else:
                        self.fd = fd
                        return self
                finally:
                    if self.fd is None:
                        os.close(fd)
            if time.monotonic() >= deadline:
                raise LockError(f"could not acquire lock {self.path}; another writer may be active")
            time.sleep(0.1)

    def __exit__(self, *_):
        fd, self.fd = self.fd, None
        if fd is not None:
            os.close(fd)  # Never unlink. A waiter may already have opened this very inode.
# <<< file_lock v1 <<<


# >>> release_checks v1 >>>  (source: extras/shared/release_checks.py | python3 extras/embed.py sync)
def _vkey(v):
    """Semantic markers (1.0.0 on) compare as numbers; pre-1.0 markers (v1–v4.1) always sort below them."""
    legacy = v.startswith("v")
    nums = tuple(int(x) for x in v.lstrip("v").split("."))
    return (0,) + nums if legacy else (1,) + nums


RELEASE_URL = "https://github.com/Dawncoral/wallaby-memory/releases"
CHECK_SECONDS = 6 * 3600
CHECK_TIMEOUT = 4.0
TAG_PART = r"(?:0|[1-9][0-9]{0,8})"
RELEASE_NUMBER = re.compile(TAG_PART + r"\." + TAG_PART + r"\." + TAG_PART)


def _update_file():
    home = os.path.expanduser("~")
    if not os.path.isabs(home):
        raise OSError("no home directory")
    folder = os.path.join(home, ".wallaby-memory")
    path = os.path.join(folder, "updates.json")
    if os.path.islink(folder) or os.path.islink(path):
        raise OSError("update settings must not be links")
    return path


def _windows_retry(op):
    """Windows refuses to replace or open a file while another thread has it open. Without a retry, a reader on
    one server could make the worker of another drop the release it fetched, and no notice came for six hours."""
    for attempt in range(20):
        try:
            return op()
        except PermissionError:
            if os.name != "nt" or attempt == 19:
                raise
            time.sleep(0.05)


def _read_settings(path):
    with open(path, "rb") as f:
        return f.read(4097)


def _update_state():
    path = _update_file()
    if not os.path.lexists(path):
        return {"enabled": True}
    if not os.path.isfile(path):
        raise OSError("not a settings file")
    raw = _windows_retry(lambda: _read_settings(path))
    if len(raw) > 4096:
        raise ValueError("invalid update settings")
    data = json.loads(raw)
    if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
        raise ValueError("invalid update settings")
    if not data["enabled"]:
        return {}
    state = {"enabled": True}
    for key in ("latest", "notified"):
        if isinstance(data.get(key), str) and RELEASE_NUMBER.fullmatch(data[key]):
            state[key] = data[key]
    for key in ("attempt", "checked"):
        if type(data.get(key)) is int and 0 < data[key] < 10**11:
            state[key] = data[key]
    return state


def _save_updates(data):
    path = _update_file()
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        _windows_retry(lambda: os.replace(tmp, path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _update_lock(wait=LOCK_WAIT, *, create=True):
    # Different MCP clients may set different TMPDIRs. Share the lock beside the setting.
    return FileLock(Path(_update_file()).with_suffix(".lock"), wait, create=create)


def set_updates(enabled):
    with _update_lock():
        if not enabled:
            _save_updates({"enabled": False})
        elif not _update_state():
            _save_updates({"enabled": True})


def _github_release(timeout):
    """One fixed public request. No redirect, project input, release text or remote link."""
    import http.client
    conn = http.client.HTTPSConnection("api.github.com", timeout=timeout)
    try:
        conn.request("GET", "/repos/Dawncoral/wallaby-memory/releases/latest",
                     headers={"User-Agent": "wallaby-memory", "Accept": "application/vnd.github+json"})
        response = conn.getresponse()
        if response.status != 200:
            return None
        body = response.read(131073)
        if len(body) > 131072:
            return None
        release = json.loads(body)
        if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
            return None
        tag = release.get("tag_name")
        if isinstance(tag, str) and tag.startswith("v") and RELEASE_NUMBER.fullmatch(tag[1:]):
            return tag[1:]
    finally:
        conn.close()
    return None


def latest_release(timeout=CHECK_TIMEOUT):
    # Socket timeouts alone do not bound DNS or a response arriving one byte at a time.
    if os.environ.get("WALLABY_MEMORY_NO_NETWORK") == "1":
        return None
    import threading
    result = []

    def fetch():
        try:
            result.append(_github_release(timeout))
        except Exception:  # malformed reply, offline, TLS error: never interfere with reading memory
            pass

    worker = threading.Thread(target=fetch, daemon=True)
    worker.start()
    worker.join(timeout)
    return result[0] if result else None


def update_status():
    try:
        state = _update_state()
    except (OSError, ValueError, RecursionError):
        return {"enabled": False, "error": "Cannot read update settings."}
    return dict(state, enabled=bool(state), offline=os.environ.get("WALLABY_MEMORY_NO_NETWORK") == "1")
# <<< release_checks v1 <<<


def updates(action: str, root: Path) -> int:
    if action in ("on", "check"):
        project_versions(root)
    if action == "check":
        if os.environ.get("WALLABY_MEMORY_NO_NETWORK") == "1":
            print("Release check skipped. WALLABY_MEMORY_NO_NETWORK=1.")
            return 1
        latest = latest_release(timeout=10.0)
        if not latest:
            print("Could not check GitHub Releases. Try again later or visit " + RELEASE_URL)
            return 1
        print(f"wallaby-memory CLI {VERSION}. Latest GitHub release: {latest}.")
        if _vkey(latest) > _vkey(VERSION):
            print("Update available. See " + RELEASE_URL + "/tag/v" + latest)
        return 0
    if action in ("on", "off"):
        try:
            set_updates(action == "on")
        except (OSError, RuntimeError, ValueError, RecursionError) as exc:
            raise CliError("could not save update settings for this user") from exc
    state = update_status()
    if state.get("error"):
        raise CliError(state["error"])
    print("Automatic release checks: " + ("on" if state["enabled"] else "off") + " for this user.")
    if state["enabled"]:
        print("Servers from wallaby-memory 1.5.5 or later check GitHub in the background at most once every six hours.")
        if state.get("latest") and state.get("checked"):
            import datetime
            checked = datetime.datetime.fromtimestamp(state["checked"], datetime.timezone.utc).isoformat()
            print(f"Last successful check: {state['latest']} at {checked}.")
        if state.get("attempt") != state.get("checked"):
            print("The last check did not finish. Run wallaby-memory updates check to try again.")
    if state.get("offline"):
        print("WALLABY_MEMORY_NO_NETWORK=1 blocks release checks.")
    return 0


def doctor(root: Path, trust: bool = False) -> int:
    ok = True
    if not check_scripts(root, trust):
        print("Doctor: FAIL")
        return 1
    notes = []
    gov = root / "scripts" / "memory_governance.py"
    if gov.is_file():
        r = subprocess.run([sys.executable, str(gov), "--target", str(root), "doctor"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        lines = (r.stdout or r.stderr or "").strip().splitlines()
        # The weekly scripts keep their own exit codes, so the governance doctor can pass while they found things.
        notes = [ln.strip() for ln in lines if re.match(r"\s*(HEALTH|RECONCILE) ", ln) and " exit=0" not in ln]
        print("governance doctor: %s" % (lines[-1] if lines else "exit %d" % r.returncode))
        for ln in notes:
            print("  weekly check: %s" % ln)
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
    started = {}                    # interpreter -> could it start the server (the handshake above used ours)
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
        else:
            value = entry
            state, found = toml_entry(text)
            if state == "unparsable" and SERVER_NAME in text:
                print("[%s] %s: not valid TOML, so the client cannot read the entry" % (host, rel.as_posix()))
                ok = False
                continue
            if state == "unreadable" and SERVER_NAME in text:
                print("[%s] %s: not checked; this Python cannot read every form in the file. Python 3.11 or newer "
                      "checks it" % (host, rel.as_posix()))
                continue
            if state != "found":
                continue
        same = match_entry(fmt, found, value)
        detail = "entry points at this project" if same else "entry differs from this project"
        if same == "other-python":
            python = _split_entry(fmt, found)[0]
            if python not in started:
                started[python] = handshake(root, {"command": python, "args": entry["args"]})[0]
            detail += " (started with %s)" % python if started[python] else \
                ", but %s could not start the server" % python
            same = same if started[python] else None
        print("[%s] %s: %s" % (host, rel.as_posix(), detail))
        ok = ok and bool(same)
    project_versions(root)
    if ok and notes:
        print("Doctor: PASS (the setup works; the weekly checks above found things to tidy)")
    else:
        print("Doctor: PASS" if ok else "Doctor: FAIL")
    return 0 if ok else 1


def next_steps(root: Path, hosts: list[str]) -> None:
    if not hosts:
        return
    print("")
    print("Next, in each client:")
    for host in hosts:
        print("- " + NEXT_STEP[host].format(name=server_name(root, host)))


def init(root: Path, hosts_spec: str, dry_run: bool, trust: bool = False) -> int:
    if dry_run:
        print("Dry run: skipping quickstart init and showing what connect would write.")
        return connect(root, hosts_spec, True, trust)[0]
    sys.path.insert(0, str(QUICKSTART_DIR))
    import quickstart  # noqa: E402
    rc = quickstart.init_project(root, REPO_ROOT)
    if rc:
        return rc
    rc, wired = connect(root, hosts_spec, False, trust)
    if rc:
        return rc
    rc = doctor(root, trust)
    if rc == 0:
        print("New releases: " + RELEASE_URL + " (Watch > Custom > Releases).")
        print("Servers from wallaby-memory 1.5.5 or later check GitHub in the background. To opt out: wallaby-memory updates off")
        next_steps(root, wired)
    return rc


def serve(server_args: list) -> int:
    """Run the Memory MCP server this copy of the tool carries, over stdio, with server_args passed on unchanged.
    It serves --root, else WALLABY_MEMORY_ROOT, else the folder the client starts it in. It writes no config and
    creates no memory files. Started from here it is not the project's copy in scripts/, so it never runs that
    project's scripts: it uses the governance CLI shipped beside it."""
    cmd = [sys.executable, str(MCP_SERVER_SRC)] + list(server_args)
    if os.name == "posix":
        sys.stdout.flush()
        os.execv(sys.executable, cmd)       # one process between the client and the server, not two
    return subprocess.call(cmd)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wallaby-memory", description="One-command setup for wallaby-memory.")
    parser.add_argument("--version", action="version", version="wallaby-memory %s" % VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("init", "create the memory files, connect the Memory MCP server, run the checks"),
                       ("connect", "copy the MCP server into the project and write project-level client configs"),
                       ("doctor", "run the checks, including a handshake with the MCP server"),
                       ("restore", "undo what connect wrote")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--target", default=".", help="project root (default: current directory)")
        if name in ("init", "connect", "doctor"):
            p.add_argument("--trust-scripts", action="store_true",
                           help="run and wire the project's scripts/ even where they differ from every copy "
                                "wallaby-memory ships (read them first)")
        if name in ("init", "connect"):
            p.add_argument("--hosts", default="auto",
                           help="auto (clients detected in the project), none, or a list: " + ",".join(HOSTS))
            p.add_argument("--dry-run", action="store_true", help="show what would be written; write nothing")
        if name == "init":
            p.add_argument("--connect-wallaby", action="store_true",
                           help="print the sign-up link for a Wallaby API key; nothing is registered for you")
    p = sub.add_parser("upgrade", help="preview or apply this installer's Memory MCP server")
    p.add_argument("--target", default=".", help="project root (default: current directory)")
    p.add_argument("--apply", action="store_true", help="replace a known server and approve these bytes for hot reload")
    p = sub.add_parser("updates", help="check GitHub for a release or change automatic notices (on by default)")
    p.add_argument("action", choices=("check", "on", "off", "status"), nargs="?", default="status",
                   help="check once, enable or disable background checks, or show local settings")
    p.add_argument("--target", default=".", help="compare this project with the CLI on a one-time check")
    # main() hands everything after `serve` to the server before argparse sees it; this entry is for --help.
    sub.add_parser("serve", help="run the Memory MCP server over stdio: --root DIR, then the server's own options",
                   add_help=False)
    return parser


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["serve"]:
        return serve(argv[1:])
    args = build_parser().parse_args(argv)
    root = Path(args.target).expanduser().resolve()
    try:
        if not root.is_dir():
            raise CliError("the target is not a directory: %s" % root)
        if args.command == "upgrade":
            return upgrade_server(root, args.apply)
        if args.command == "updates":
            return updates(args.action, root)
        if args.command == "init":
            rc = init(root, args.hosts, args.dry_run, args.trust_scripts)
            if getattr(args, "connect_wallaby", False):
                print("Wallaby API key (optional): sign up at %s" % SIGNUP_URL)
            return rc
        if args.command == "connect":
            rc, wired = connect(root, args.hosts, args.dry_run, args.trust_scripts)
            if not args.dry_run and not rc:
                next_steps(root, wired)
            return rc
        if args.command == "doctor":
            return doctor(root, args.trust_scripts)
        if args.command == "restore":
            return restore(root)
    except CliError as e:
        print("wallaby-memory: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
