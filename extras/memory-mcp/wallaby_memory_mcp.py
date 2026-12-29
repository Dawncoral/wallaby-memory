#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 WALLABY DATA PTY LTD (https://github.com/Dawncoral/wallaby-memory)
"""wallaby_memory_mcp.py — the file memory as an MCP server (0.5.8, ships with wallaby-memory 1.5.5).

The memory stays what it is: MEMORY.md, NOW.md, INDEX.md, LOG.md (and PROPOSALS.md for the trust-
building queue) as plain Markdown in the project. This server is an optional second door to the same
files, for agents that do not read the entry file or that run somewhere the entry file is not loaded.
It keeps no copy of your memory. Release checks store only settings, versions and times in your home directory.

The tools follow the protocol, not a free search:
  memory_read     — the session-start read: MEMORY.md + NOW.md, with versions and the conflict rule,
                    ending with a short status block (in flight, proposals, budget, upgrade, fingerprints).
                    Past 6 KB, MEMORY.md comes as its core sections plus a list of the others (full=true for
                    all of it); brief=true skips both files for a one-fact read
  memory_locate   — "look it up, don't search": rows of INDEX.md (and the INDEX/ parts it points to)
                    whose path or note match, plus the topic's latest state in NOW.md, MEMORY.md, LOG.md
                    and PROPOSALS.md (newest first, about 1.5 KB at most), then the undated lines of NOW.md
                    and MEMORY.md with every word (five per file). Sections that split topic moved out are
                    read where their pointer line sends them. A whole query that finds
                    nothing returns an explicit miss instead of widening the search.
                    With entry files (FAILURES.md, and what .memory/entry_files.json lists) it first gives
                    the entries that hold all the words, even on different lines of one entry, then the
                    lines that hold them all (about 3 KB). WALLABY_MEMORY_RELAX=1 lets a query that matches
                    nothing in the entry files answer for fewer words, and says which it dropped.
                    An entry found by ID carries the newest later LOG.md line naming it; a word shaped like an
                    ID matches that ID only; a small file that comes first twice in a row is worth reading whole
  memory_section  — read part of a file: the section under a heading, or up to 400 lines from start_line,
                    with the fingerprint. Not in --tools all: name it to expose it
  memory_propose  — a new durable fact goes to PROPOSALS.md, dated and sourced, never into MEMORY.md;
                    a person (or an approving tool) promotes it
  memory_note     — one dated line in LOG.md, with optional document reports in the event log
  memory_now      — tracked work moved: one dated line under "In flight" in NOW.md
  memory_close    — tracked work finished: its NOW.md line leaves and LOG.md gets the entry, in one action, with
                    evidence the governance CLI checks (1.5.5)
  memory_check    — run doctor when the governance CLI and .memory/ are there, else
                    scripts/health_check.py and scripts/reconcile.py when they are installed
  memory_status   — installed version vs this server's, counts, budget, upgrade hint
  memory_lookup   — rows of CAPABILITIES.md (capability), MAP.md (map), INDEX.md (docs)
                    or the Goals in MEMORY.md (goal)
  memory_route    — the reflex card for a change: what to reuse, which map components, event types and
                    surfaces, the tier, and only the premises the changed paths touch (about 2 KB)
  memory_changes  — before you deliver: hand back the files you read with the fingerprints you saw;
                    it says which changed since. With `files` alone it takes the fingerprints.

memory_lookup and memory_route hold no logic of their own: they run the governance CLI
(scripts/memory_governance.py, 1.4.3 or newer; else the copy beside this server in the repo) with
--json and return its output. Both are read-only.

The write tools (memory_propose, memory_note, memory_now, memory_close) go through the CLI's `write` command
when the project has a .memory/ directory, so each write is checked, lands in the right place, and
is recorded in .memory/events.jsonl under the MCP client's name. In a project without .memory/ they
write the files themselves, as before, and nothing new is created.

`--tools` limits what a client sees (a workbench may expose only read/locate/propose). Every write is
redacted (keys, tokens, emails, IPs, home-dir user names) before it touches a file.

Root: --root PATH, else $WALLABY_MEMORY_ROOT, else the current directory.
Origin: --origin ID (or $WALLABY_MEMORY_ORIGIN) names the piece of work this session is doing, such as a task id;
every proposal carries it, so whoever approves can tell where it came from and whether that work was checked.
Versions: the core files (MEMORY.md, NOW.md, INDEX.md, LOG.md) carry their own first-line marker, which only
changes when that file changes. memory_status compares the newest marker against CORE_FORMAT (the newest core-file
marker in this release), not against the release number, so an install that is current is not told to upgrade.
Protocol: MCP over stdio, JSON-RPC 2.0, newline-delimited frames. Standard library only.
Source: this is the canonical copy (extras/memory-mcp/ in wallaby-memory, included from 1.4.3).
"""
from collections import OrderedDict
from pathlib import Path
import datetime
import hashlib
import json
import queue
import threading
import os
import re
import subprocess
import sys
import tempfile
import time

SERVER_NAME = "wallaby-memory-mcp"
SERVER_VERSION = "0.5.8"
ORIGIN = ""  # --origin: the work this session does (for example a task id); added to every proposal
CLIENT = ""  # the MCP client's name from `initialize`; the event log records it as the actor of each write
RULES_VERSION = "1.5.5"  # the wallaby-memory release this server ships with; test_release_metadata checks it
CORE_FORMAT = "1.0.1"    # newest first-line marker on MEMORY.md / NOW.md / INDEX.md / LOG.md in that release
PROTOCOL = "2024-11-05"

FILES = {"MEMORY": "MEMORY.md", "NOW": "NOW.md", "INDEX": "INDEX.md", "LOG": "LOG.md", "PROPOSALS": "PROPOSALS.md"}
CONFLICT_RULE = ("Conflict order: what these files say > what you remember > what you infer. "
                 "On a conflict, follow the file and tell the user.")

# >>> secret_patterns v1 >>>  (source: extras/shared/secret_patterns.py | python3 extras/embed.py sync)
# Key shapes carry a left boundary, so words such as risk-assessment or task-scheduler stay as they are. Boundaries are
# spelled out as ASCII letters and digits, not \b or \w: in Python those count Chinese characters as word characters,
# so a key or an address written right after a Chinese word would slip past. Phone numbers, ID card numbers and bank
# card numbers are not redacted; keep them out of memory files.
_KEY = "[REDACTED_KEY]"
# A value runs to the first space, comma, semicolon, quote, Chinese character or full-width punctuation mark, so
# "password=example123，下周改" keeps "，下周改" and "密码：见 1Password" is left alone.
_VALUE = r"""[^\s,;"'“”‘’　-〿㐀-鿿豈-﫿＀-￯]"""
SECRET_RULES = [
    ("private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)"), "[REDACTED_PRIVATE_KEY]"),
    ("generic API key (sk-…)", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"), _KEY),
    ("Stripe key", re.compile(r"(?<![A-Za-z0-9])(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"), _KEY),
    ("Stripe webhook secret", re.compile(r"(?<![A-Za-z0-9])whsec_[A-Za-z0-9]{16,}"), _KEY),
    ("GitHub token", re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"), _KEY),
    ("AWS access key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"), _KEY),
    ("Google API key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{30,}"), _KEY),
    ("Slack token", re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9\-]{10,}"), _KEY),
    ("Brevo key", re.compile(r"(?<![A-Za-z0-9])xkeysib-[A-Za-z0-9\-]{20,}"), _KEY),
    ("Telegram bot token", re.compile(r"(?<![0-9])[0-9]{8,10}:AA[A-Za-z0-9_\-]{30,}"), _KEY),
    ("bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/\-]{10,}=*"), "[REDACTED_TOKEN]"),
    # name = value, name: value (a full-width colon too), "name": "value". A quoted value may hold spaces. Passwords and
    # secrets of any length; tokens and API keys from 8 characters, so "price per token: $0.30" stays readable. The
    # Chinese names: 密码 password, 口令 passphrase, 密钥 and 秘钥 secret key, 私钥 private key, 令牌 token.
    ("password written out", re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:password|passwd|pwd|secret|client[_-]?secret|secret[_-]?key)|密码|口令|密钥|秘钥|私钥)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]*"|'[^'\n]*'|“[^”\n]*”|""" + _VALUE + r"""+)"""),
     r"\1[REDACTED]"),
    ("token written out", re.compile(r"""(?i)((?:(?<![A-Za-z0-9])(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token)|令牌)"""
                r"""["'”]?\s*[:=：]\s*)("[^"\n]{8,}"|'[^'\n]{8,}'|""" + _VALUE + r"""{8,})"""), r"\1[REDACTED]"),
    # 是 and 为 both mean "is". Match a written-out value from 6 characters, so
    # "密码为 8 位" ("8 characters long") stays.
    ("password written out", re.compile(r"""((?:密码|口令|密钥|秘钥|私钥|令牌)\s*[是为]\s*)(""" + _VALUE + r"""{6,})"""), r"\1[REDACTED]"),
]

# These names identify credential files even in a project without a memory index.
_CREDENTIAL_FILE = (r"\.credentials(?:/|$)|\.env(?:\.[^/]*)?$|\.(?:netrc|pgpass|npmrc|pypirc)$"
                    r"|id_(?:rsa|dsa|ecdsa|ed25519)|[^/]*\.(?:pem|key|p12|pfx|jks|keystore|ppk)$")
SECRET_PATH_RX = re.compile(r"(?:^|/)(?:" + _CREDENTIAL_FILE + r")", re.I)
# Readers also avoid suggestive names. A file about token budgets is still readable.
SECRET_NAME_RE = re.compile(
    r"secret|credential|password|passwd|private[_-]?key|api[_-]?key|access[_-]?key"
    r"|^(?:" + _CREDENTIAL_FILE + r")"
    r"|(?:access|auth|bearer|refresh|github|gh|npm|pypi|hf|slack|bot)[_-]?tokens?\b", re.I)
# <<< secret_patterns v1 <<<


# >>> redaction v1 >>>  (source: extras/shared/redaction.py | python3 extras/embed.py sync)
REDACT_RULES = [(rx, repl) for _, rx, repl in SECRET_RULES] + [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<![A-Za-z0-9_])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![A-Za-z0-9_])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){1,6}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5})?"
                r"(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"/(?:Users|home)/[^/\s]+/"), "~/"),
    (re.compile(r"(?i)(?<![A-Za-z0-9_])[A-Z]:\\Users\\[^\\\s]+\\"), r"~\\"),
]


def redact(text):
    text = str(text)
    for rx, repl in REDACT_RULES:
        text = rx.sub(repl, text)
    return text
# <<< redaction v1 <<<


# >>> memory_text v1 >>>  (source: extras/shared/memory_text.py | python3 extras/embed.py sync)
LOG_HEADER = "# LOG.md — dated log\n\n> Append-only. Newest entry on top. One line per thing that happened.\n\n"
PROPOSALS_HEADER = ("# PROPOSALS.md — trust-building queue\n\n> New durable facts wait here until a human (or an approving tool) moves them\n"
                    "> into MEMORY.md. One dated, sourced line per proposal.\n\n")

NOW_IN_FLIGHT = ("in flight", "进行中", "正在做")
NOW_IDLE_DAYS = 30

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
_FENCE = re.compile(r"^\s*(```|~~~)")

CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
DATED_LINE = re.compile(r"^- \[(\d{4}-\d{2}-\d{2})\]\s+(.*)$")
TOPIC_MARK = "<!-- split:body -->"


def one_line(text, limit=500):
    """One line of plain text: control characters (NUL among them) become spaces, runs of space become one."""
    return " ".join(CONTROL_RE.sub(" ", str(text or "")).split())[:limit]


def est_tokens(text):
    cjk = len(re.findall("[\u3000-\u9fff\uac00-\ud7af]", text))
    return cjk + (len(text) - cjk) // 4


def _hidden_lines(lines):
    """Indices of lines inside an HTML comment or a fenced code block: examples, not entries."""
    out, fence, comment = set(), False, False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if comment:
            out.add(i)
            if "-->" in s:
                comment = False
            continue
        if _FENCE.match(ln):
            out.add(i)
            fence = not fence
            continue
        if fence:
            out.add(i)
            continue
        if s.startswith("<!--"):
            out.add(i)
            if "-->" not in s:
                comment = True
    return out


def _headings(lines):
    """(index, level, title) of every Markdown heading outside comments and fenced code."""
    hidden = _hidden_lines(lines)
    out = []
    for i, ln in enumerate(lines):
        if i in hidden:
            continue
        m = _HEADING.match(ln.rstrip("\r\n"))
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out
# <<< memory_text v1 <<<


# >>> agent_names v1 >>>  (source: extras/shared/agent_names.py | python3 extras/embed.py sync)
def _host_signals(env):
    """Collect every host so conflicting evidence cannot disappear. Never record session IDs or use a caller-supplied prefix."""
    found = {}
    for key, brand in (("OPENCODE", "OpenCode"), ("CURSOR_AGENT", "Cursor")):
        if env.get(key, "").lower() in ("1", "true"):
            found[key.split("_")[0]] = brand
    for key in env:
        m = re.fullmatch(r"([A-Z][A-Z0-9_]{2,39})_(SESSION_ID|CONVERSATION_ID|AGENT_NAME|AI_SHELL_ID)", key)
        if not m or not env[key].strip():
            continue
        prefix, field = m.groups()
        brand = prefix.split("_", 1)[0]
        if len(brand) < 3 or brand in {"SSH", "GPG", "USER", "SHELL", "TERMINAL"}:
            continue
        if field == "AGENT_NAME":
            if not re.match(re.escape(brand) + r"(?:[-_. ]|$)", env[key], re.I):
                continue
        elif field != "AI_SHELL_ID" and prefix != "CODEBUDDY":
            companion = "_CONVERSATION_ID" if field == "SESSION_ID" else "_SESSION_ID"
            if not any(env.get(prefix + suffix) for suffix in (companion, "_THREAD_ID", "_CURRENT_MODEL_ID")):
                continue
        found.setdefault(prefix, "WorkBuddy" if prefix == "CODEBUDDY" else brand.capitalize())
    return found


def _host_signal(env=None):
    """A model setting needs exactly one namespace, even when aliases have the same owner."""
    found = _host_signals(os.environ if env is None else env)
    if len(found) != 1:
        return "", ""
    prefix, name = next(iter(found.items()))
    return name, prefix


# Who is who, with nothing to set up. An agent says who it is in two places: the client name its MCP
# client sends in `initialize`, and the environment of each command it starts. There AI_AGENT is the
# shared name agents are converging on (github.com/vercel/detect-agent); some agents set only a
# variable of their own, listed below. The log keeps one name per agent and the name that came in as
# `via`. These names say who wrote; they grant nothing, since anything that starts a process can set
# them. A client name or variable missing here is a one-line pull request.
AGENT_ENV = "AI_AGENT"
AGENT_ENV_MARKERS = (
    ("claude", ("CLAUDECODE",)),
    ("codex", ("CODEX_THREAD_ID", "CODEX_SANDBOX", "CODEX_CI")),
    ("gemini", ("GEMINI_CLI",)),
    ("cursor", ("CURSOR_AGENT",)),
    ("kimi", ("KIMI_PLUGIN_ROOT",)),
    ("opencode", ("OPENCODE_CLIENT", "OPENCODE")),
    ("cline", ("CLINE_ACTIVE",)),
    ("antigravity", ("ANTIGRAVITY_AGENT",)),
    ("goose", ("GOOSE_PROVIDER",)),
    ("augment", ("AUGMENT_AGENT",)),
    ("junie", ("JUNIE_DATA",)),
    ("openclaw", ("OPENCLAW_SHELL",)),
)
AGENT_ENV_NAMES = (AGENT_ENV,) + tuple(m for _, markers in AGENT_ENV_MARKERS for m in markers)
KNOWN_AGENT_NAMES = OrderedDict([
    ("claude-code", "claude"), ("claude_code", "claude"),
    ("codex-mcp-client", "codex"), ("codex_cli", "codex"), ("codex-cli", "codex"),
    ("gemini_cli", "gemini"), ("gemini-cli", "gemini"),
    ("cursor-cli", "cursor"),
    ("kimi-code", "kimi"),
    ("open_code", "opencode"),
    ("github-copilot", "copilot"), ("github-copilot-cli", "copilot"),
    ("antigravity-client", "antigravity"),
    ("dsh-mcp-client", "dsh"),
])
_AGENT_TAIL = re.compile(r"(@.*|_\d[\d.-]*_agent)$")   # devin@1, claude-code_2-1-347_agent
_AGENT_FAMILIES = set(KNOWN_AGENT_NAMES.values()) | {agent for agent, _ in AGENT_ENV_MARKERS}


def detect_agent(env=None):
    """All inherited names and markers must identify a single family."""
    return _detect(os.environ if env is None else env)[0]


def _agent_candidates(env):
    named = str(env.get(AGENT_ENV) or "").strip()
    if (re.fullmatch(r"[A-Za-z][A-Za-z0-9_. -]{0,63}(?:@v?[0-9][A-Za-z0-9_.+-]*)?", named)
            and len(named) <= 64 and named.lower() not in ("true", "false", "unknown", "none", "null", "agent", "cli")):
        yield named, AGENT_ENV
    for family, markers in AGENT_ENV_MARKERS:
        if any(str(env.get(m) or "").strip().lower() not in ("", "0", "false", "off") for m in markers):
            yield family, "host_env"
    for name in _host_signals(env).values():
        yield name, "host_env"


def _agent_family(name):
    key = agent_name(name).casefold()
    return "workbuddy" if key == "codebuddy" else key


def _detect(env):
    found = {}
    for name, source in _agent_candidates(env):
        found.setdefault(_agent_family(name), (name, source))
    return next(iter(found.values())) if len(found) == 1 else (None, None)


def agent_name(name):
    """One name per agent: a known client name, or an AI_AGENT value with a version on it, maps to the agent."""
    if not name:
        return name
    low = str(name).lower()
    key = _AGENT_TAIL.sub("", low) or low
    if key in KNOWN_AGENT_NAMES:
        return KNOWN_AGENT_NAMES[key]
    if key in _AGENT_FAMILIES:
        return key   # Codex, codex
    return key if key != low else name
# <<< agent_names v1 <<<


# >>> actor v1 >>>  (source: extras/shared/actor.py | python3 extras/embed.py sync)
ACTOR_ENV = "WALLABY_MEMORY_ACTOR"
_ACTOR_BAD = re.compile(r"[^A-Za-z0-9_.:@/-]")


# Desktop and command-line aliases keep their source spelling in the event's via field.
_DESKTOP_HOSTS = {
    "antigravity": "antigravity", "claude": "claude", "codex": "codex", "cursor": "cursor",
    "doubao": "Doubao", "gemini": "gemini", "kimi": "kimi", "kimi-code": "kimi",
    "opencode": "opencode", "trae": "Trae", "workbuddy": "WorkBuddy", "deepseek-harness": "dsh",
}
_COMMAND_HOSTS = {
    "agy": "antigravity", "antigravity": "antigravity", "claude": "claude", "claude-code": "claude-code",
    "codebuddy": "CodeBuddy", "codex": "codex", "cursor-agent": "cursor-agent",
    "gemini": "gemini", "kimi": "kimi-code", "kimi-code": "kimi-code",
    "opencode": "opencode", "opencode-cli": "opencode-cli", "workbuddy": "WorkBuddy",
    "doubaowork": "DoubaoWork", "doubao": "Doubao", "cursor": "cursor", "trae": "Trae",
    "dsh": "dsh", "deepseek-harness": "dsh", "pi": "pi",
}
KNOWN_AGENT_NAMES.update({name + "-desktop": family for name, family in _DESKTOP_HOSTS.items()})
KNOWN_AGENT_NAMES.update({
    "cursor-agent": "cursor", "opencode-cli": "opencode", "workbuddy-mcp-client": "WorkBuddy",
    "workbuddy": "WorkBuddy", "doubaowork": "Doubao", "doubao": "Doubao", "trae": "Trae",
    "codebuddy": "CodeBuddy", "dsh": "dsh", "pi": "pi",
})
_GENERIC_HOSTS = {
    "executor-mcp", "mcp-test-client",  # An executor or connection check can run in different hosts.
    "", "unknown", "cli", "client", "mcp", "mcp-client", "mcpclient", "agent", "ai-agent", "sdk",
    "python", "python3", "node", "null", "none", "true", "false", "yes", "no", "on", "off",
    "system", "root", "user", "admin", "ssh-agent", "gpg-agent", "launchd", "ssh", "gpg", "xdg",
    "term", "terminal", "shell", "build", "runner", "ci",
}


def _host_name(value):
    """Accept a short product name and optional version. Ignore paths and generic client labels."""
    if not isinstance(value, str) or len(value) > 96:
        return ""
    name = re.sub(r"/v?\d[\w.+-]{0,30}$", "", value.strip())
    if len(name) > 64 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_. -]*(?:@v?[0-9][A-Za-z0-9_.+-]*)?", name):
        return ""
    key = name.partition("@")[0].lower().replace(" ", "-").replace("_", "-")
    if key in _GENERIC_HOSTS or key.startswith(("sk-", "ghp-", "github-pat-", "xoxb-")):
        return ""
    return name


def _parent_executable(pid):
    """Return (parent PID, executable path) for one process. Never read arguments or another environment."""
    if sys.platform == "linux":
        proc = Path("/proc") / str(pid)
        # The parent follows the state field. The command in parentheses can itself contain ')'.
        fields = (proc / "stat").read_bytes().rsplit(b")", 1)[-1].split()
        return int(fields[1]), os.readlink(proc / "exe")
    if sys.platform == "darwin":
        import ctypes
        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        # PROC_PIDT_SHORTBSDINFO (13) starts with two uint32_t fields, pid and ppid.
        info = (ctypes.c_uint32 * 16)()
        size = ctypes.sizeof(info)
        path = ctypes.create_string_buffer(4096)
        if (lib.proc_pidinfo(pid, 13, ctypes.c_uint64(0), info, size) == size and info[0] == pid
                and lib.proc_pidpath(pid, path, len(path)) > 0):
            return info[1], os.fsdecode(path.value)
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.WinDLL("kernel32.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                # ProcessBasicInformation ends in two pointer-sized fields, pid and inherited pid.
                query = ctypes.WinDLL("ntdll.dll", winmode=0x800).NtQueryInformationProcess
                info = (ctypes.c_size_t * 6)()
                path = ctypes.create_unicode_buffer(32768)
                size = ctypes.c_ulong(len(path))
                if (query(handle, 0, info, ctypes.sizeof(info), None) == 0 and info[4] == pid
                        and kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))):
                    return info[5], path.value
            finally:
                kernel.CloseHandle(handle)
    return 0, ""


def _editor_bundle(contents):
    """Only the running app's bundled extension names can identify an unfamiliar editor."""
    try:
        if contents.parent.parent not in (Path("/Applications"), Path.home() / "Applications"):
            return False
        folder = contents / "Resources/app/extensions"
        if ".credentials" in folder.parts or folder.resolve() != folder:
            return False
        tags = set()
        with os.scandir(folder) as items:
            for item in items:
                if item.is_dir(follow_symlinks=False):
                    tags.update(re.split(r"[._-]", item.name.lower()))
                    if {"agent", "mcp"} <= tags:
                        return True
    except (OSError, RuntimeError):
        pass
    return False


def _executable_host(path, env):
    """A nested helper belongs to its outer app. Never treat an arbitrary executable path as a name."""
    path = path.replace("\\", "/")
    app = re.match(r"^/(?:[^/]+/)*?([^/]+)\.app/Contents/", path)
    if not app:
        name = path.rsplit("/", 1)[-1].lower().removesuffix(".exe")
        return _COMMAND_HOSTS.get(name)
    label = app[1]
    key = label.lower().replace(" ", "-")
    if key == "doubaowork":
        return "DoubaoWork"
    if key in _DESKTOP_HOSTS:
        return key + "-desktop"
    if not _host_name(label) or len(label) > 48:
        return None
    for prefix, brand in _host_signals(env).items():
        if _host_name(brand) and prefix + "_AGENT_NAME" in env and key.startswith(brand.lower()) and re.match(
                r"(?:$|[ ._A-Z0-9-])", label[len(brand):]):
            return brand
    if (re.search(r"/XPCServices/Agent[A-Z][A-Za-z0-9]*\.xpc/", path[app.end() - 1:])
            or _editor_bundle(Path(app[0]))):
        return label.replace(" ", "-")
    return None


def _process_actor(env):
    """Prefer the nearest host. A desktop app can embed its own CLI, even across a shell."""
    if env.get("WALLABY_MEMORY_PROCESS_DETECTION") == "0":
        return None
    nearest = None
    seen = set()
    try:
        pid = os.getppid()
        while pid > 1 and pid not in seen and len(seen) < 16:
            seen.add(pid)
            pid, path = _parent_executable(pid)
            name = _executable_host(path, env)
            if not name:
                continue
            if nearest and agent_name(name).casefold() != agent_name(nearest).casefold():
                break
            if name.endswith("-desktop"):
                return name
            nearest = nearest or name
    except (OSError, ImportError, AttributeError, ValueError, IndexError, OverflowError):
        pass  # The process exited, the OS blocked access, or a native API is unavailable.
    return nearest


def _runtime_actor(env):
    name = _process_actor(env)
    if name:
        return name, "process"
    # Include paired session markers from newer tools in the same ambiguity check as older ones.
    found = {}
    declared = _host_name(env.get(AGENT_ENV))
    if declared:
        found[_agent_family(declared)] = (declared, AGENT_ENV)
    for name, source in _agent_candidates(env):
        if source != AGENT_ENV and _host_name(name):
            found.setdefault(_agent_family(name), (name, source))
    if env.get("GEMINI_WORKSPACE_DIR", "").strip():
        found.setdefault("gemini", ("gemini", "host_env"))
    for key in env:
        match = re.fullmatch(r"([A-Z][A-Z0-9_]{2,39})_(?:SESSION|CONVERSATION)_ID", key)
        if not match or not env[key].strip():
            continue
        prefix = match[1]
        brand = prefix.split("_", 1)[0]
        if len(brand) < 3 or not _host_name(brand):
            continue
        active = env.get(prefix + "_AGENT", "").strip().lower() in ("true", "1")
        if active or prefix.endswith("AGENT") or env.get(prefix + "_MODEL_ID", "").strip():
            name = brand.capitalize()
            found.setdefault(_agent_family(name), (name, "host_env"))
    return next(iter(found.values())) if len(found) == 1 else (None, None)


def actor_identity(value=None, *, client=None):
    """Prefer an explicit actor, then the connected client, a parent executable and finally environment signals.
    The generic log label cli is not an identity, and the operating-system user name is never used."""
    if value:
        raw, source = value, "argument"
    elif os.environ.get(ACTOR_ENV):
        raw, source = os.environ[ACTOR_ENV], ACTOR_ENV
    elif connected := _host_name(client):
        if connected.lower().startswith("grok-shell-"):  # Grok appends the configured MCP server name.
            connected = "grok"
        raw, source = connected, "clientInfo"
    else:
        raw, source = _runtime_actor(os.environ)
    raw = str(raw or "").strip()
    if redact(raw) != raw or raw.startswith(("/", "\\")):
        raw = ""
    actor = _ACTOR_BAD.sub("", raw)[:64] or None
    return {"actor": actor, "source": source if actor else None}


def resolve_actor(value=None):
    """--actor, else $WALLABY_MEMORY_ACTOR, else the agent this command runs under (actor_identity), else "cli"."""
    return actor_identity(value)["actor"] or "cli"


def actor_fields(came_as):
    """Use the same spelling for status and new events. Keep an alias only when it differs."""
    name = agent_name(came_as)
    return {"actor": name, **({"via": came_as} if name != came_as else {})}
# <<< actor v1 <<<


MARKER_RE = re.compile(r"wallaby-agent-rules\s+(v?)(\d+(?:\.\d+){0,2})\b")


def today():
    tz = os.environ.get("WALLABY_MEMORY_TZ_OFFSET")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=float(tz)))) if tz \
        else datetime.datetime.now()
    return now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")


# >>> paths v1 >>>  (source: extras/shared/paths.py | python3 extras/embed.py sync)
def is_inside_root(root, path):
    """Compare resolved paths, including on systems where drives can differ."""
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False
# <<< paths v1 <<<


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


# >>> write_lock v1 >>>  (source: extras/shared/write_lock.py | python3 extras/embed.py sync)
def write_lock(root, wait=LOCK_WAIT):
    """Uninitialized projects stay unchanged. CLI and MCP agree even with different TMPDIRs."""
    root = Path(root).resolve()
    folder = root / ".memory"
    if folder.is_symlink():
        raise LockError("refusing a linked memory directory")
    if folder.is_dir():
        return FileLock(folder / "write.lock", wait)
    private = Path.home() / ".wallaby-memory"
    if not private.is_absolute() or private.is_symlink():
        raise LockError("expected a private lock directory")
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()
    return FileLock(private / ("write-" + key + ".lock"), wait)
# <<< write_lock v1 <<<


class Memory:
    def __init__(self, root):
        self.root = os.path.abspath(os.path.expanduser(root))
        self.notices = None

    def path(self, key):
        """The file's path. A link that leads out of the project is refused here, so no reader follows it."""
        path = os.path.join(self.root, FILES[key])
        if os.path.islink(path) and not is_inside_root(self.root, path):
            raise ValueError(f"{FILES[key]} leads outside the project root ({os.path.realpath(path)}); not read")
        return path

    def read(self, key):
        path = self.path(key)
        if not os.path.lexists(path):
            return ""
        try:
            return _read_text(path)
        except FileNotFoundError:
            return ""

    def write(self, key, text):
        """Atomic, and never through a link that leads out of the project: a reader never sees half a file."""
        path = self.path(key)
        fd, tmp = tempfile.mkstemp(prefix=FILES[key] + ".", suffix=".tmp", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def locked(self, wait=LOCK_WAIT):
        return write_lock(self.root, wait)

    def insert_after(self, key, heading, line, header=""):
        text = self.read(key) or header
        if heading not in text:
            text = text.rstrip("\n") + f"\n\n{heading}\n"
        head, rest = text.split(heading, 1)
        self.write(key, head + heading + "\n" + line + "\n" + rest.lstrip("\n"))

    def insert_log(self, month, line):
        """One line on top of its month. A month that is not in the file yet goes above the older months of a
        newest-first log (the default) and below them in an oldest-first one, so the months stay in order."""
        text = self.read("LOG") or LOG_HEADER
        heading = f"## {month}"
        if heading in text:
            return self.insert_after("LOG", heading, line, header=LOG_HEADER)
        months = [(m.start(), m.group(1)) for m in re.finditer(r"(?m)^## (\d{4}-\d{2})(?![0-9])", text)]
        keys = [k for _, k in months]
        oldest_first = len(set(keys)) > 1 and keys == sorted(keys)
        at = next((pos for pos, k in months if (k > month if oldest_first else k < month)), None)
        block = f"{heading}\n{line}\n"
        if at is None:
            self.write("LOG", text.rstrip("\n") + "\n\n" + block)
        else:
            self.write("LOG", text[:at] + block + "\n" + text[at:])

    # ---- facts
    def lines(self, key):
        out, section = [], ""
        for ln in self.read(key).splitlines():
            if ln.startswith("## "):
                section = ln[3:].strip()
            m = DATED_LINE.match(ln.strip())
            if m:
                out.append({"date": m.group(1), "text": m.group(2), "section": section})
        return out

    def installed_version(self):
        found = []
        for key in ("MEMORY", "NOW", "INDEX", "LOG"):
            first = self.read(key)[:400].lstrip("\ufeff").split("\n", 1)[0].strip()
            m = MARKER_RE.search(first) if first.startswith("<!--") else None   # the marker is the first-line comment
            if m:
                found.append(m.group(1) + m.group(2))
        return max(found, key=_vkey) if found else None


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


def _check_due(state):
    return bool(state) and ("attempt" not in state or not 0 <= time.time() - state["attempt"] < CHECK_SECONDS)


def _pending_notice(state):
    latest = state.get("latest")
    return (latest and state.get("checked") and state.get("checked") == state.get("attempt")
            and _vkey(latest) > _vkey(RULES_VERSION)
            and _vkey(latest) > _vkey(state.get("notified", "0.0.0")))


def _refresh_release(attempt):
    try:
        latest = latest_release()
        if latest:
            with _update_lock():
                state = _update_state()
                if state.get("attempt") == attempt:  # the user may have turned checks off in the meantime
                    state.update(latest=latest, checked=attempt)
                    _save_updates(state)
    except Exception:  # a failed check leaves the reservation in place for six hours
        pass


def _check_releases():
    """Only the background worker reserves a request. Never hold the lock across the network."""
    if os.environ.get("WALLABY_MEMORY_NO_NETWORK") == "1":
        return CHECK_SECONDS
    try:
        state = _update_state()
        if _check_due(state):
            with _update_lock(wait=0):
                state = _update_state()
                if _check_due(state):
                    state["attempt"] = int(time.time())
                    _save_updates(state)
                    attempt = state["attempt"]
                else:
                    attempt = None
            if attempt is not None:
                _refresh_release(attempt)
        elif _pending_notice(state):  # caches from an older release have no persistent lock yet
            with _update_lock(wait=0):
                pass
        if state.get("attempt"):
            return max(1, min(CHECK_SECONDS, state["attempt"] + CHECK_SECONDS - time.time()))
    except (OSError, ValueError, RecursionError, LockError):
        pass
    return 60  # settings disabled, busy or unavailable


class ReleaseNotices:
    """One worker per server. A read can claim an existing result without creating or writing a file."""

    def __init__(self):
        self.acks = queue.Queue()
        self.ready = threading.Event()
        self.worker = threading.Thread(target=self.run, daemon=True)

    def run(self):
        delay = _check_releases()
        self.ready.set()
        deadline = time.monotonic() + delay
        while True:
            try:
                job = self.acks.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                delay = _check_releases()
                deadline = time.monotonic() + delay
                continue
            try:
                if job is None:
                    return
                lock, state = job
                try:
                    _save_updates(state)
                except (OSError, ValueError):
                    pass
                finally:
                    lock.__exit__(None, None, None)
            finally:
                self.acks.task_done()

    def stop(self):
        self.acks.put_nowait(None)
        self.worker.join(0.2)  # best effort on shutdown, never on a tool call

    def take(self):
        """Only a displayed notice counts. An idle server must not consume another client's notice."""
        if os.environ.get("WALLABY_MEMORY_NO_NETWORK") == "1":
            return ""
        try:
            if not _pending_notice(_update_state()):
                return ""
            # No mkdir, create, wait, write or network on the read path. Keep the nonblocking
            # reservation across clients until the worker has recorded this delivery.
            lock = _update_lock(wait=0, create=False)
            lock.__enter__()
            try:
                state = _update_state()
                if not _pending_notice(state):
                    return ""
                latest = state["latest"]
                state["notified"] = latest
                self.acks.put_nowait((lock, state))
                lock = None  # the worker now owns it
                return (f"[update] wallaby-memory {latest} is available. This server uses {RULES_VERSION}. "
                        f"See {RELEASE_URL}/tag/v{latest}")
            finally:
                if lock is not None:
                    lock.__exit__(None, None, None)
        except (OSError, ValueError, RecursionError, LockError):
            return ""


def start_release_checks(mem):
    if os.environ.get("WALLABY_MEMORY_NO_NETWORK") != "1":
        notices = ReleaseNotices()
        try:
            notices.worker.start()
        except RuntimeError:  # no thread available: memory still works
            return
        mem.notices = notices


MAX_REFS = 50


def fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()[:16]


# The fingerprints of the bytes this tool call read, so a reply never pairs old text with a newer file's
# fingerprint. A file read twice in one call with different bytes gets a fingerprint that matches nothing, so
# memory_changes reports it as changed. Cleared before every tool call.
_SEEN = {}
_MIXED = "0" * 16


def _saw(path, data):
    key, digest = os.path.abspath(path), hashlib.sha256(data).hexdigest()[:16]
    _SEEN[key] = digest if _SEEN.get(key, digest) == digest else _MIXED


def seen_fingerprint(path):
    return _SEEN.get(os.path.abspath(path)) or fingerprint(path)


def project_file(mem, name):
    """A regular file inside the root, by relative path; anything outside the project is refused."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("empty path")
    root = os.path.realpath(mem.root)
    path = os.path.realpath(os.path.join(root, name))
    if os.path.commonpath([root, path]) != root:
        raise ValueError("outside the project root")
    rel = os.path.relpath(path, root).replace(os.sep, "/")
    if off_limits(rel):
        raise ValueError(f"not read here: {rel} (.memory/, .git/ and files named like secrets are off limits)")
    if not os.path.isfile(path):
        raise FileNotFoundError("no such file")
    return path, rel


def off_limits(rel):
    """.memory/, .git/ and files named like secrets. Case does not matter: on macOS and Windows .Memory is .memory."""
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    return bool(parts) and (parts[0].casefold() in (".memory", ".git") or any(SECRET_NAME_RE.search(p) for p in parts))


# ---- tools ---------------------------------------------------------------

STATUS_MAX = 600   # bytes: the status block at the end of memory_read; past it, the detail goes first


def upgrade_hint(installed):
    if installed and _vkey(installed) < _vkey(CORE_FORMAT):
        return (f"files are {installed}, this server writes the {CORE_FORMAT} format: run the L2 upgrade "
                "check from PROMPT.md; your content is never overwritten")
    if installed and _vkey(installed) > _vkey(RULES_VERSION):
        return f"files are newer ({installed}) than this server ({RULES_VERSION}): update the server"
    return ""


def _status_line(label, fn):
    """One line of the status block; a part that fails says so and names the call that gives it in full."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 — the read itself must not fail on a status part
        return f"{label}: unavailable ({type(e).__name__}); memory_status gives it in full"


def status_block(mem):
    """Volatile facts last, so the stable files above stay the same from one session to the next."""
    d, _ = today()

    def flight():
        rows = [x for x in mem.lines("NOW") if x["section"].lower().startswith("in flight")]
        if not rows:
            return "in flight: none"
        oldest = min(x["date"] for x in rows)
        age = (datetime.date.fromisoformat(d) - datetime.date.fromisoformat(oldest)).days
        return f"in flight: {len(rows)}, oldest {oldest} ({age} days)"

    def proposals():
        n = len(mem.lines("PROPOSALS"))
        return f"proposals waiting: {n}" + (" (not facts until a person approves them)" if n else "")

    def budget():
        tokens = est_tokens(mem.read("MEMORY"))
        return f"MEMORY.md: ~{tokens} estimated tokens of a ~8k soft wall" + (" (over: split or retire lines)" if tokens > 8000 else "")

    def upgrade():
        return "file format upgrade: " + (upgrade_hint(mem.installed_version()) or "none due")

    def prints():
        fp = [f"{FILES[k]}={seen_fingerprint(mem.path(k))}" for k in ("MEMORY", "NOW") if os.path.isfile(mem.path(k))]
        return "[fingerprints] " + "  ".join(fp) + "  (hand them to memory_changes before you deliver)"

    lines = ["[status] " + d + " · no need to call memory_status at the start"]
    lines += [_status_line(k, f) for k, f in (("in flight", flight), ("proposals", proposals), ("budget", budget),
                                              ("upgrade", upgrade), ("fingerprints", prints))]
    block = "\n".join(lines)
    if len(block.encode()) > STATUS_MAX:   # keep the counts and the fingerprints; drop the advice
        block = "\n".join(ln.split(" (")[0] if not ln.startswith("[fingerprints]") else ln for ln in lines)
    return block


def _flag(value):
    return value in (True, 1, "1", "true", "True", "yes")


def t_read(mem, args):
    memory, now = mem.read("MEMORY"), mem.read("NOW")
    if not memory and not now:
        what = ("MEMORY.md and NOW.md are empty" if any(os.path.lexists(mem.path(k)) for k in ("MEMORY", "NOW"))
                else "No memory files")
        return (f"{what} under {mem.root}. Run `uvx wallaby-memory init` or `npx wallaby-memory init` in "
                f"that folder first{' (it fills empty files)' if what != 'No memory files' else ''}.", True)
    head = [f"[wallaby memory · files {mem.installed_version() or 'unmarked'} · server {SERVER_VERSION}]",
            CONFLICT_RULE]
    notice = mem.notices.take() if mem.notices else ""
    if notice:
        head.append(notice)
    blocks = [b for b in (hints_block(mem, args), domain_block(mem, args)) if b]
    if _flag(args.get("brief")):
        return brief_text(mem, args, head, blocks), False
    core, label = (memory.strip(), "MEMORY.md") if _flag(args.get("full")) else memory_core(mem, memory)
    profile = profile_block(mem)
    text = ("\n".join(head) + f"\n\n=== {label} ===\n" + core + "\n\n=== NOW.md ===\n" + now_view(now)
            + (f"\n\n{profile}" if profile else "") + "\n\n" + status_block(mem))
    return text + "".join("\n\n" + b for b in blocks), False


NOW_IDLE_SHOWN = 3


def now_view(text):
    """1.5.5, from the authors' own memory system, where a status line with no new event for 30 days goes dormant: it
    stays in the file and leaves the read. memory_read leaves out NOW.md's dated lines older than NOW_IDLE_DAYS and
    ends the block with how many there are, the first few In flight ones named. memory_locate and memory_section still
    read the whole file. The governance CLI's `write now` and `write close` drop old Recently touched lines from the
    file itself; In flight lines leave only through memory_close."""
    lines = (text or "").strip().splitlines()
    d, _ = today()
    cutoff = (datetime.date.fromisoformat(d) - datetime.timedelta(days=NOW_IDLE_DAYS)).isoformat()
    plain, section, drop, named = set(_plain_lines(lines)), "", set(), []
    for i, ln in enumerate(lines):
        if ln.startswith("## "):
            section = ln[3:].strip().lower()
            continue
        m = i in plain and DATED_LINE.match(ln.strip())
        if m and m.group(1) < cutoff:
            drop.add(i)
            if any(n in section for n in NOW_IN_FLIGHT):
                named.append(f"[{m.group(1)}] {m.group(2)[:60]}")
    if not drop:
        return "\n".join(lines)
    note = (f"[idle] {len(drop)} dated line(s) older than {NOW_IDLE_DAYS} days are not shown; memory_locate finds them.")
    if named:
        note += (f" In flight among them: " + "; ".join(named[:NOW_IDLE_SHOWN]) + ("; …" if len(named) > NOW_IDLE_SHOWN else "")
                 + ". Close finished work with memory_close, or note it again with memory_now if it still moves.")
    return "\n".join(ln for i, ln in enumerate(lines) if i not in drop) + "\n" + note


PROFILE_BUDGET = 1200   # bytes of PROFILE.md lines that memory_read carries; what does not fit is counted, not dropped
PROFILE_ASK = ("ask", "\u95ee")   # the "Always ask me first" heading, and 问 ("ask") for a translated one


def profile_block(mem):
    """1.5.5, from the authors' own memory system, where the user's profile reaches every session through its read.
    PROFILE.md's dated lines, those under "Always ask me first" before the rest, at most PROFILE_BUDGET bytes, with
    how many more lines the file holds. Until 1.5.5 this server never read PROFILE.md, so a profile kept current with
    harvest and confirm reached an agent only when something told it to open the file."""
    path = os.path.join(mem.root, "PROFILE.md")
    if not os.path.isfile(path) or not is_inside_root(mem.root, path):
        return ""
    try:
        lines = _read_text(path).splitlines()
    except (OSError, ValueError):
        return ""
    first, rest, section = [], [], ""
    for i in _plain_lines(lines):
        ln = lines[i]
        if ln.startswith("## "):
            section = ln[3:].strip()
            continue
        if DATED_LINE.match(ln.strip()):
            (first if any(w in section.lower() for w in PROFILE_ASK) else rest).append((section, ln.strip()))
    if not first and not rest:
        return ""
    out, size, shown, last = ["=== PROFILE.md (how to work with this user) ==="], 0, 0, None
    for section, ln in first + rest:
        add = ([f"## {section}"] if section != last else []) + [ln]
        size += sum(len(x.encode("utf-8")) + 1 for x in add)
        if size > PROFILE_BUDGET and shown:
            break
        out += add
        shown, last = shown + 1, section
    left = len(first) + len(rest) - shown
    if left:
        out.append(f"… {left} more line(s) in PROFILE.md: read it before work they may cover")
    return "\n".join(out)


# ---- 1.5.0 · read in tiers -------------------------------------------------------------------------------------
# brief=true: the hints and the status, not the files: for a one-fact read or a small local change, which reads
#   no memory body anyway. When the hints name something that may already exist, the answer says to read in full.
# MEMORY.md past CORE_SPLIT_MIN: its core sections in full, every other section by heading and size, and the
#   lines of those sections that state a rule ("never", "do not"). Nothing is cut inside a section, and a file
#   with no core section, or no other section, is given whole. full=true, or WALLABY_MEMORY_CORE_SPLIT=0, gives
#   the whole file. The core is the sections named in .memory/read.json {"core_sections": [...]}, else CORE_NAMES.
#   A section that split topic moved out is listed with its topic file; its pointer line is not a rule line.

CORE_SPLIT_MIN = 6 * 1024      # bytes: MEMORY.md at or under this is given whole
CORE_BUDGET = 6500             # bytes the core aims at; a bigger core is still given whole, and the head says so
CORE_NAMES = ("active", "rules", "goals", "facts", "red lines",
              "当前", "规则", "目标", "事实", "红线", "铁律")  # and in Chinese
READ_CONFIG = os.path.join(".memory", "read.json")
# 1.5.5: a rule that says what must happen is a rule too ("must", "always"; 必须, 务必, 一律: must, be sure to, without
# exception), not only one that forbids; the governance CLI's rule audit already counted both.
RULE_LINE_RE = re.compile(r"(?<![A-Za-z0-9_])(never|must|always|do not|don't)(?![A-Za-z0-9_])"
                          r"|禁止|不得|严禁|永不|不要|必须|务必|一律|红线", re.I)
RULE_LINES_MAX = 20


def core_names(mem):
    """Lowercase heading words that make a MEMORY.md section core: .memory/read.json core_sections, else CORE_NAMES."""
    try:
        listed = json.loads(_read_text(os.path.join(mem.root, READ_CONFIG))).get("core_sections")
        if isinstance(listed, list) and listed and all(isinstance(x, str) and x.strip() for x in listed):
            return tuple(x.strip().lower() for x in listed)
    except (OSError, ValueError, AttributeError):
        pass
    return CORE_NAMES


def _plain_lines(lines):
    """Indexes of lines outside fenced code and HTML comments (template examples sit in comments)."""
    out, fence, comment = [], False, False
    for i, ln in enumerate(lines):
        s = ln.lstrip()
        if s.startswith(("```", "~~~")):
            fence = not fence
            continue
        if comment:
            comment = "-->" not in ln
            continue
        if s.startswith("<!--"):
            comment = "-->" not in ln
            continue
        if not fence:
            out.append(i)
    return out


def memory_core(mem, text):
    """(text, label) for MEMORY.md in memory_read: the whole file, or its core sections plus a list of the others."""
    whole = (text.strip(), "MEMORY.md")
    size = len(text.encode("utf-8"))
    if size <= CORE_SPLIT_MIN or os.environ.get("WALLABY_MEMORY_CORE_SPLIT", "1") == "0":
        return whole
    lines = text.splitlines()
    plain = _plain_lines(lines)
    heads = [i for i in plain if lines[i].startswith("## ")]
    if not heads:
        return whole
    names = core_names(mem)
    out, core, others, rules = list(lines[:heads[0]]), [], [], []
    plain_set = set(plain)
    for k, start in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        title = lines[start][3:].strip()
        if any(n in title.lower() for n in names):
            core.append(title)
            out += lines[start:end]
            continue
        body = [i for i in range(start + 1, end) if i in plain_set and lines[i].strip()]
        moved = [m.group(1) for m in (TOPIC_POINTER_RE.match(lines[i].strip()) for i in body) if m]
        others.append((title, start + 1, len(body), moved[0] if moved else ""))
        rules += [f"- ({_short(title, 40)}) {lines[i].strip().lstrip('-* ').strip()}" for i in body
                  if RULE_LINE_RE.search(lines[i]) and not TOPIC_POINTER_RE.match(lines[i].strip())]
    if not core or not others:
        return whole
    body = "\n".join(out).strip()
    if rules:
        shown = rules[:RULE_LINES_MAX]
        more = f"\n- … {len(rules) - len(shown)} more: read their sections" if len(rules) > len(shown) else ""
        body += "\n\n## Rule lines from the sections below (each whole; its section in brackets)\n" + "\n".join(shown) + more
    how = ('memory_section(file="MEMORY.md", heading=...)' if SECTION_ON
           else "your file reader (MEMORY.md at that line)")
    body += (f"\n\n## Not shown: {_count(len(others), 'section')}, {_count(sum(o[2] for o in others), 'line')} "
             f"— read one when the task touches it, with {how}, or call memory_read with full=true\n"
             + "\n".join(f"- {title} (line {at}, {_count(n, 'line')}{'; moved to ' + to if to else ''})"
                         for title, at, n, to in others))
    used = len(body.encode("utf-8"))
    over = (f"; the core is {used / 1024:.1f} KB, over the {CORE_BUDGET / 1024:.1f} KB aim: retire lines, "
            "or let the governance CLI's `split topic` move a section out") if used > CORE_BUDGET else ""
    return body, (f"MEMORY.md — core sections ({', '.join(_short(t, 30) for t in core)}): "
                  f"{used / 1024:.1f} of {size / 1024:.1f} KB{over}")


def brief_text(mem, args, head, blocks):
    """memory_read with brief=true: no file bodies; the hints, the domains, the status."""
    lines = ["\n".join(head), "[brief] MEMORY.md and NOW.md were not read: for one fact or a small local change. "
                              "Open-ended or multi-part work reads them: call memory_read without brief."]
    hinted = any(ln.startswith(("- Already there", "- Maybe")) for b in blocks for ln in b.splitlines())
    if hinted:
        lines.append("! The task may already have something below: this is not a one-fact read. Call memory_read "
                     "without brief, and check those rows before you build or decide.")
    elif not str(args.get("task") or "").strip():
        lines.append("No task given, so nothing was matched; pass task (the user's words) and paths.")
    return "\n\n".join(lines + blocks + [status_block(mem)])


DOMAIN_BLOCK_MAX = 2048


def domain_block(mem, args):
    """1.5.0: with paths= in a project that has domains (.memory/domains.json), the domains those paths are in, each
    with its doc and what it did lately (computed from LOG.md by the governance CLI; nothing is stored)."""
    paths = [one_line(x, 300) for x in (args.get("paths") or []) if str(x).strip()][:20]
    if not paths or not os.path.isfile(os.path.join(mem.root, ".memory", "domains.json")):
        return ""
    head = "=== Domains of these paths (.memory/domains.json; read the doc's contract before changing them) ==="
    r = run_governance(mem, ["domain", "of", "--json", "--recent", "--paths"] + [safe_arg(x) for x in paths])
    if r is None or r.returncode != 0:
        return head + "\nNot read: this project's governance CLI has no domain command, or it failed; " \
                      "update it with its `upgrade --apply`."
    try:
        hits = json.loads(r.stdout).get("domains", [])
    except ValueError:
        return head + "\nNot read: the governance CLI answered something unreadable."
    if not hits:
        return ""
    lines = [head]
    for h in hits:
        rec = h.get("recent") or {}
        lines.append(f"- {h['id']}: {h['doc']}" + (f" — {h['brief']}" if h.get("brief") else ""))
        lines += [f"  {x['day'][5:]} | {x['summary']} | {x['ref']}" for x in rec.get("lines", [])]
        lines += [f"  now {x['day'][5:]} | {x['summary']} | {x['ref']}" for x in rec.get("now", [])]
        if not rec.get("lines") and not rec.get("now"):
            lines.append(f"  nothing logged in the last {rec.get('days', 14)} days")
    block = "\n".join(lines)
    if len(block.encode()) > DOMAIN_BLOCK_MAX:
        block = block.encode()[:DOMAIN_BLOCK_MAX - 60].decode("utf-8", "ignore").rsplit("\n", 1)[0] \
                + "\n… cut at 2 KB: domain recent <id> lists the rest"
    return block


def hints_block(mem, args):
    """1.5.0: with task= (the user's words) and paths=, list CAPABILITIES.md rows the task may already have.
    Two rules, no scoring: the task or a file names a row's entry file, or a row's name or trigger word appears."""
    task = one_line(args.get("task"), 500)
    paths = [one_line(x, 300) for x in (args.get("paths") or []) if str(x).strip()][:20]
    if not task and not paths:
        return ""
    head = "=== Maybe already there (CAPABILITIES.md; matched on your words, a hint, not a check) ==="
    r = run_governance(mem, ["hints", "--json", "--task=" + task] + (["--paths"] + [safe_arg(x) for x in paths] if paths else []))
    if r is None or r.returncode != 0:
        return head + "\nNot checked: this project's governance CLI has no hints command (update it with its " \
                      "`upgrade --apply`). memory_lookup(registry=\"capability\", query=...) searches by hand."
    try:
        res = json.loads(r.stdout)
    except ValueError:
        return head + "\nNot checked: the governance CLI answered something unreadable."
    lines = [head]
    for row in res.get("rows", []):
        where = f"{row['capability']} [{row['state']}] {row['entry']}"
        if row.get("kind") == "already":
            lines.append(f"- Already there: {where} — your words name its entry point {', '.join(row['named'])}; "
                         "check it before building or adding the same thing")
        else:
            lines.append(f"- Maybe: {where} — matched {', '.join(row['hits'])}")
    if res.get("note"):
        lines.append(res["note"])
    if res.get("unread"):
        lines.append("Not read: " + ", ".join(res["unread"]))
    return "\n".join(lines)


# >>> index_parts v1 >>>  (source: extras/shared/index_parts.py | python3 extras/embed.py sync)
_INDEX_PART = re.compile(r"`(INDEX/[^`\s]+\.md)`")


def index_part_refs(main):
    """One hop, using the forward-slash references emitted by the splitter."""
    return sorted({rel for rel in _INDEX_PART.findall(main)
                   if "\\" not in rel and ".." not in rel.split("/")})
# <<< index_parts v1 <<<

GOVERNANCE_BUNDLED = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                                                   "memory-governance", "memory_governance.py"))


def index_text(mem):
    """INDEX.md plus the parts it points to (INDEX/<part>.md after a topic split): one hop, no deeper."""
    main = mem.read("INDEX")
    texts = [main]
    for rel in index_part_refs(main):
        part = os.path.join(mem.root, rel)
        if not is_inside_root(mem.root, part):
            continue   # INDEX/<part>.md lives under INDEX/; nothing else is read through this pointer
        if os.path.isfile(part):
            try:
                texts.append(_read_text(part))
            except (OSError, ValueError) as e:
                texts.append(f"({rel}: {e})")
    return "\n".join(texts)


SERVER_DIR = os.path.dirname(os.path.realpath(__file__))
TRUST_ENV = "WALLABY_MEMORY_TRUST_SCRIPTS"


# SHA-256 (64 hex digits, CRLF read as LF) of every memory_governance.py, health_check.py and reconcile.py a
# wallaby-memory release has shipped. test_release_metadata checks that this version's files are listed and that the
# list stays inside the installer's KNOWN_SCRIPT_HASHES.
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
493c5fece0628aa9b4bbf4fae0a6b2bd5147d20bfa7d55101a20ff8ebe36f557
50a00cfd6e6548999a57c0d94d2b541fe5585c1636f927712734e431819eeca7
52496fc7826601eb66435bf6685c2f4cdbb872d49feddbdea0f54f600f3169a4
52a3b81dffcb055c47e3b960c22b9dba7ab4f582b194873b292664e25863fc69
53107b4cb8ccf4a9a8fbb52b436c70543211a6b5050857bbb8d23e6d45d47ba0
550383e0a7a01fd6569c36b9e3141dcea2c9a3cebbceeaa699bbc71db5020a3a
574a4fb46239ff037c1d2483d610728dbf58b43821e816710bc37135ff702218
5e6c42d7974a1f4902dfa9db3bd3d5a127166c10bef636daf6337a215db2cb38
5f7acc7d53fe65682f67a074aa4a3a5e245086f81558c3c252ab049daa0cce07
60b55a0681cf359c46f680221483972372563acbd928e490e98326455b3913ca
6371ec1b4262f9afcf7142112a4994aead31889e41f109c20c6990df9cde2547
64b634e19068c0b6295527bcbb5fcca5b8fbdeb164b8207fe617f81dcb7f242a
6ba3550ca1b3a0e603522312b61d4f58b96b71eacfaa2725fdb9e295389aa5de
6be87fcf8aadfa882987ec6648cfff71a5bebab91fc3f29e738ea49bb428fab1
6d387d824dddcdb41c074c2a87dae94ec0145c65d78300e3f224a8be070533f6
6d726fe479ada601fd606b419c6297e98dc074fba3f8fb3e7b6e8921d1448c8b
6f1ebc0b01180f1732682e375ea59e8728233ecb5f74244b98612a372fe617bc
73ef08f486c52289c32fa35df78a842b56507a916c776a55876dfd0fcc4b7951
74d84fece81945e722f0fd676059ee647edb0ce2fc7da765baedfa6e04eb1af6
79b8f4041aa2c167a178dcd1d450d482849dd4e7f03bdae4c385752d32acef8e
7b232791aeb2ec2e092c034e7cec1ff83f4ea665da3c818911a43b2782add323
83074e2b8c10ca2eea6b2f2279e868f0ce8e6a30c31f8ca56745d294b8cb79cd
840309163126de0e3df611184c15a77eecbc58107cbd12bbe156088e46fd450a
855c515ac680110dd09dbdc011383a2cdb9bdffc86b3f9c00e13f0685540b4f1
894124a070c1badd7948278e66d5337de739d0650b12bb9609ca77aa06f2817d
8c9f074c640fdde5845866a2b2b9fb8c30fff741e613a620649526971355c51d
958d2459581bc40afe16c93a31ca5e7833fbf4e374fd58d5f289e841ce99dc32
9ad36874335899001a15690855a6b8409d5cb09d78cde2e57c7f389893c13ec4
9b20e560b9ba2f0e8dbbdc8a91a44e12dcb4d4a08e4f6dca66da066a36f18500
a38bca5772f3c70a673182cbcce2b37d5f08431bfcc43d52eddda86e30b2d36b
a44bd134e8c7ebdd0f01d6d48adce1d950a4de634f574c81f7720c39ad9c2ca2
a7b6bec50c5641328a288ac09795130366478fd360098bba4822bc4ccbfa84ff
a81c5c25685e73605550d3a5ea1c0d44ed57ab2f3b8834d63eaf70e80a90d846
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
e0abeaf7accafaa090a13816fb99a2281e1aa580611eee65b93e788931af9f7c
e0e0e8b4d8ba1751ecc337c0f5d2a7a2acf8a4c990be09144ee0f8843d2523a6
e264dd11d597d1cb68d864817b58ccd9d65ccf8c640c243957ba381f7127a7cf
e73fb59cdbd11623f789c4e5fa8e2484cf2caebc902ba7b6463f9d9564a6e230
eb01f0ffa61a42dc0e1c7dfb0cca8254dafb832c8813f56acbb39ed009906002
ec3b6daea79a8feb6f59319868afaeb216dab51806638513f28c20689d52216d
ef9273b4fb5f7d6e3f53fd77ca837de93161b02afcc28a206ac32ad4ec18deda
efc241ba914d25f92d7fa1f386dd6778c186d5cf1394e84236694940595d5191
f3b28145eead4302ec43f8d055da777400b417ad7cb370429d2d1797a6fef100
fcb2ac9a26699aeee66338389f9a4d2438e34cae3eda8536398cc3b073f743f9
""".split())


def project_copy(mem):
    """True when this server is the copy installed in <root>/scripts/, the folder the client config runs it from."""
    return os.path.realpath(os.path.join(mem.root, "scripts")) == SERVER_DIR


# >>> script_hash v1 >>>  (source: extras/shared/script_hash.py | python3 extras/embed.py sync)
def _script_digest(data: bytes) -> str:
    """Match entire script releases across Git LF and CRLF checkouts."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
# <<< script_hash v1 <<<


def script_note(mem, name):
    """Why this server will not run <root>/scripts/<name>; "" when it may. The scripts there are code. It runs one only
    when it is itself the copy installed there and the script is a copy some wallaby-memory release shipped, or when
    WALLABY_MEMORY_TRUST_SCRIPTS=1 says so. Approving the server in a client approves this file, not what a repository
    put next to it. A server started from elsewhere uses the governance CLI it was shipped with."""
    if os.environ.get(TRUST_ENV) == "1":
        return ""
    if not project_copy(mem):
        return (f"not run: this server is not the copy installed in {mem.root}/scripts/, so it does not run that "
                f"project's code. Run it yourself, or set {TRUST_ENV}=1 for this server.")
    try:
        path = os.path.join(mem.root, "scripts", name)
        if os.path.getsize(path) > MAX_SCAN_FILE:
            return "not run: it is bigger than any copy a wallaby-memory release ships."
        with open(path, "rb") as f:
            digest = _script_digest(f.read())
    except OSError:
        return "not run: it could not be read."
    if digest in KNOWN_SCRIPT_HASHES:
        return ""
    return (f"not run: it is not a copy any wallaby-memory release ships (sha256 {digest}), so it may be a hand edit "
            f"or code that came with the repository. Read it, then run it yourself or set {TRUST_ENV}=1 for this server.")


def safe_arg(value):
    """A path or word for the governance CLI that argparse can never read as an option."""
    value = str(value)
    return "./" + value if value.startswith("-") else value


def run_governance(mem, argv, stdin=None):
    """Run the project's governance CLI (when trusted, see script_note; else the bundled copy) with --target; None when
    neither has the command."""
    tried = []
    own = os.path.join(mem.root, "scripts", "memory_governance.py")
    # A project copy has no bundled CLI: the path next to it would be <root>/memory-governance/, inside the project.
    for cli in ([own] if not script_note(mem, "memory_governance.py") else []) + ([] if project_copy(mem) else [GOVERNANCE_BUNDLED]):
        if not os.path.isfile(cli) or cli in tried:
            continue
        tried.append(cli)
        r = subprocess.run([sys.executable, cli, "--target", mem.root] + argv,
                           input=stdin, capture_output=True, text=True, timeout=60)
        if r.returncode == 2 and "invalid choice" in r.stderr:
            continue  # a CLI older than 1.4.3 has no route/lookup
        return r
    return None


def writer_identity(mem):
    """A client name identifies a writer. It grants no permissions."""
    identity = actor_identity(client=CLIENT)
    identity.update(actor_fields(identity["actor"] or "cli"))
    return identity


def cli_write(mem, argv, entry=None):
    """Send a write through the governance CLI when the project has .memory/. Returns (result, error):
    (None, None) means "write the file here, the old way": no .memory/, or no CLI with the write command."""
    if not os.path.isdir(os.path.join(mem.root, ".memory")):
        return None, None
    identity = writer_identity(mem)
    stdin = None
    if entry is not None:
        # A single batch entry keeps per-call fields off the command line and out of the server's environment.
        argv, stdin = ["batch", "--file", "-"], json.dumps(entry)
    # Freeze the same decision as status, including an ambiguous environment ("cli").
    flags = ["--actor=" + identity.get("via", identity["actor"])]
    r = run_governance(mem, ["write"] + argv + ["--json"] + flags, stdin)
    if r is None:
        return None, None
    if r.returncode != 0:
        return None, (r.stderr or r.stdout).strip()[:2000] or "the governance CLI failed without a message"
    try:
        result = json.loads(r.stdout)
        result = result[0] if entry is not None else result
        result["unrecorded"] = [ln.strip()[len("WARNING "):] for ln in r.stderr.splitlines() if "event not recorded" in ln]
        return result, None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None, "the governance CLI answered with text that is not JSON"


def journal_note(mem, res):
    """1.5.5: the change is on disk but .memory/events.jsonl has no event for it. Say so: a caller that sees only
    success never learns the history has a gap."""
    if res is not None:
        why = (res.get("unrecorded") or [""])[0]
    elif os.path.isdir(os.path.join(mem.root, ".memory")):
        why = "no governance CLI this server will run was found under this root"
    else:
        return ""   # no .memory/: there is no event history to keep
    return f"\nNot in .memory/events.jsonl ({why}). Run memory_check to see why." if why else ""


def written_line(result):
    for f in result.get("files") or []:
        for row in f.get("added") or []:
            return row.get("text", "")
    return ""


NO_GOVERNANCE = ("The governance CLI (1.4.3 or newer) is not installed under this root. Install it with "
                 "`python3 extras/memory-governance/memory_governance.py --target . init` from wallaby-memory "
                 "(or update an older copy with its `upgrade --apply`), or read CAPABILITIES.md and MAP.md directly.")


STATE_BUDGET = 1536   # bytes for the latest-state part of memory_locate
STATE_PER_SOURCE = 5
DONE_WORDS = re.compile(r"(?<![A-Za-z0-9_])(shipped|done|merged|released|closed|fixed|deployed|launched|completed|"
                        r"finished)(?![A-Za-z0-9_])|已上线|已发布|已完成|已合并|已修", re.I)
# A rejection or a negation is not a completion: "Rejected proposal: release completed", "not done yet",
# "hasn't been merged", 未完成. Free text is a hint, so a line with one of these never counts as done.
_DONE = r"(?:shipped|done|merged|released|closed|fixed|deployed|launched|completed|finished)"
NOT_DONE = re.compile(r"^Rejected proposal:|(?<![A-Za-z0-9_])(?:not|never|no longer|isn['’]t|aren['’]t|wasn['’]t|"
                      r"weren['’]t|hasn['’]t|haven['’]t|hadn['’]t|won['’]t|can['’]t|cannot)(?:\s+\w+){0,2}?\s+" + _DONE +
                      r"(?![A-Za-z0-9_])|未完成|没完成|没有完成|尚未|还没|未上线|未发布|未合并|未修", re.I)


def says_done(text):
    return bool(DONE_WORDS.search(text)) and not NOT_DONE.search(text)


STATE_RULE = ("Current state comes from NOW.md and MEMORY.md; LOG.md explains how it changed; PROPOSALS.md is not a fact yet. "
              "A live check (git log, the running system) beats every file.")


def _log_files(mem):
    vols = os.path.join(mem.root, "LOG")
    extra = sorted((os.path.join(vols, n) for n in os.listdir(vols) if re.fullmatch(r"\d{4}-\d{2}\.md", n)
                    and is_inside_root(mem.root, os.path.join(vols, n))),
                   reverse=True) if os.path.isdir(vols) else []
    return [mem.path("LOG")] + extra


# 1.5.0: `split topic apply` moves a section to a topic file (MEMORY/<name>.md) and leaves one pointer line. Before,
# memory_locate read only the old file, so a word that had moved out was no longer found.
TOPIC_POINTER_RE = re.compile(r"^> Moved to `([^`]+\.md)` on \d{4}-\d{2}-\d{2}\. This is a pointer only; do not write here\.$")
TOPIC_FILES_MAX = 50
OWN_FILES = set(FILES.values())


def topic_files(mem, key):
    """[(path, relative name)]: the topic files the pointer lines of a memory file name, then the ones their own pointer
    lines name, in file order. Inside the root only, never a memory file itself, at most TOPIC_FILES_MAX."""
    out, seen, todo = [], set(), [mem.path(key)]
    while todo and len(out) < TOPIC_FILES_MAX:
        try:
            lines = _read_text(todo.pop(0)).splitlines()
        except (OSError, ValueError):
            continue
        for ln in lines:
            m = TOPIC_POINTER_RE.match(ln.strip())
            if not m:
                continue
            try:
                path, rel = project_file(mem, m.group(1))
            except (ValueError, OSError):
                continue
            if rel in seen or rel in OWN_FILES or off_limits(rel) or rel.split("/")[0] in ("LOG", "INDEX"):
                continue
            seen.add(rel)
            out.append((path, rel))
            todo.append(path)
            if len(out) >= TOPIC_FILES_MAX:
                break
    return out


HEADING_RE = re.compile(r"#{1,6}\s")
BULLET_RE = re.compile(r"^(?:[-*+]|>|\d+[.)])\s+")


def _dated_hits(path, terms, undated=None, body_only=False):
    """Dated lines ("- [YYYY-MM-DD] text") with every term. Given a list as undated, the plain lines with every term
    and no date (not headings, code or comments) are appended to it. body_only: in a topic file, skip the header
    above the split marker."""
    try:
        text = _read_text(path)
    except (OSError, ValueError):
        return []
    out, section, fence, comment = [], "", False, False
    header = body_only and TOPIC_MARK in text
    for n, ln in enumerate(text.splitlines(), 1):
        if header:
            header = ln.strip() != TOPIC_MARK
            continue
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if "<!--" in ln and "-->" not in ln.split("<!--", 1)[1]:
            comment = True
            continue
        if comment:
            comment = "-->" not in ln
            continue
        if fence or ln.lstrip().startswith("<!--"):
            continue
        if ln.startswith("## "):
            section = ln[3:].strip()
        s = ln.strip()
        m = DATED_LINE.match(s)
        if m:
            if has_all(terms, fold(m.group(2))):
                out.append({"date": m.group(1), "text": m.group(2), "section": section, "line": n})
        elif undated is not None and s and not HEADING_RE.match(s) and has_all(terms, fold(s)):
            undated.append({"text": BULLET_RE.sub("", s), "section": section, "line": n})
    return out


ID_WORD_RE = re.compile(r"[a-z]{1,2}-\d+[a-z]?")


# 1.5.5: full-width letters, digits and punctuation (ＣＳＶ, Ｖｕｅ３, a full-width space) read as their ASCII
# forms on both sides of a match, so a query typed with a Chinese input method finds text typed without one.
_FOLD = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}
_FOLD[0x3000] = 0x20


def fold(text):
    """Lower case, with full-width ASCII read as ASCII. Every side of a locate match goes through it."""
    return str(text).translate(_FOLD).lower()


def has_all(words, low):
    """Every word is in the lowercase text; a word shaped like an ID (d-12) must stand alone, so d-123 is not d-12."""
    for w in words:
        if ID_WORD_RE.fullmatch(w):
            if not re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![0-9a-z])", low):
                return False
        elif w not in low:
            return False
    return True


def state_hits(mem, terms):
    """The newest dated lines about a topic, by source, for 'what is its state now'."""
    res = {}
    for key, label in (("NOW", "NOW.md"), ("MEMORY", "MEMORY.md"), ("PROPOSALS", "PROPOSALS.md")):
        hits = _dated_hits(mem.path(key), terms)
        for path, rel in topic_files(mem, key):
            hits += [{**h, "file": rel} for h in _dated_hits(path, terms, body_only=True)]
        if hits:
            res[label] = sorted(hits, key=lambda h: h["date"], reverse=True)[:STATE_PER_SOURCE]
    logs = []
    for path in _log_files(mem):
        rel = os.path.relpath(path, mem.root).replace(os.sep, "/")
        logs += [{**h, "file": rel} for h in _dated_hits(path, terms)]
    if logs:
        res["LOG.md"] = sorted(logs, key=lambda h: h["date"], reverse=True)[:STATE_PER_SOURCE]
    return res


def state_text(hits):
    if not hits:
        return ""
    lines = ["Latest state (newest first; " + STATE_RULE + ")"]
    now_open = [h for h in hits.get("NOW.md", []) if h["section"].lower().startswith("in flight")]
    done_log = [h for h in hits.get("LOG.md", []) if says_done(h["text"])]
    if now_open and done_log and done_log[0]["date"] >= now_open[0]["date"]:
        # First, so the budget below never drops it: the warning and one line from each side.
        lines.append(f"! NOW.md still lists it in flight, but {done_log[0]['file']} says it is done on {done_log[0]['date']}: "
                     "check before you say either.")
        for h, label in ((now_open[0], "NOW.md"), (done_log[0], "LOG.md")):
            lines.append(f"- {h.get('file', label)}:{h['line']} [{h['date']}] {h['section'] or '-'}"
                         f"{' [says done]' if label == 'LOG.md' else ''}: {h['text'][:160]}")
    shown = set(lines)
    for label in ("NOW.md", "MEMORY.md", "LOG.md", "PROPOSALS.md"):
        for h in hits.get(label, []):
            where = f"{h.get('file', label)}:{h['line']}"
            flag = " [says done]" if label != "PROPOSALS.md" and says_done(h["text"]) else ""
            line = f"- {where} [{h['date']}] {h['section'] or '-'}{flag}: {h['text'][:160]}"
            if line not in shown:
                lines.append(line)
    out, size = [], 0
    for ln in lines:
        size += len(ln.encode()) + 1
        if size > STATE_BUDGET:
            out.append("… more lines: use more specific words")
            break
        out.append(ln)
    return "\n".join(out)


UNDATED_PER_SOURCE = 5


def undated_text(mem, terms):
    """1.5.0: lines of NOW.md and MEMORY.md with every word and no date (terms, goals, tables), in file order.
    Latest state lists dated lines only, so an undated line that answers the question stayed out of sight while a
    weaker dated line on the same words was shown. Each file's topic files follow it."""
    lines = []
    for key, label in (("NOW", "NOW.md"), ("MEMORY", "MEMORY.md")):
        for path, name in [(mem.path(key), label)] + topic_files(mem, key):
            plain = []
            _dated_hits(path, terms, plain, body_only=name != label)
            lines += [f"- {name}:{h['line']} {h['section'] or '-'}: {_short(h['text'], 160)}" for h in plain[:UNDATED_PER_SOURCE]]
            if len(plain) > UNDATED_PER_SOURCE:
                lines.append(f"- … {len(plain) - UNDATED_PER_SOURCE} more in {name}: use more specific words")
    if not lines:
        return ""
    out, size = ["Undated lines with all the words (file order):"], 0
    for ln in lines:
        size += len(ln.encode()) + 1
        if size > STATE_BUDGET:
            out.append("… more lines: use more specific words")
            break
        out.append(ln)
    return "\n".join(out)


# ---- entries: "### <ID> \u00b7 <date> \u00b7 <title>" blocks (the FAILURES.md format) -----------------------------
# Entry files are FAILURES.md when it is there, plus the files .memory/entry_files.json lists: {"files": ["decisions.md"]}.
# memory_locate gives the entries that hold all the words (the words may sit on different lines of one entry),
# then the lines of those files that hold all the words on one line. A project with no entry file gets the
# answer it always had. memory_section reads an entry (or any section) back.

ENTRY_FILES_CONFIG = os.path.join(".memory", "entry_files.json")
ENTRY_HEAD_RE = re.compile(r"^###\s+([A-Z]{1,2}-\d+[a-z]?)\s*\u00b7\s*(\d{4}-\d{2}-\d{2})?\s*\u00b7?\s*(.*)$")
ENTRY_FIELD_RE = re.compile("^-\\s+\\*\\*([^*\uff1a:]+)\\*\\*\\s*[\uff1a:]\\s*(.*)$")
STATUS_FIELDS = ("status", "\u72b6\u6001")                      # "Status", and the same field name in Chinese
STATUS_LINE_RE = re.compile("^\\s*-?\\s*\\**\\s*(?:status|\u72b6\u6001)\\s*\\**\\s*[\uff1a:]", re.I)
SUPERSEDED_MARKS = ("[superseded", "[\u5df2\u53d6\u4ee3")         # "[superseded", and the Chinese mark
ID_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,2}-\d+[a-z]?)(?![0-9A-Za-z])")
ID_EDGE = ("()[],;:?!\"' \uff08\uff09\u3010\u3011\u300c\u300d\u300e\u300f\u300a\u300b"     # brackets, ASCII and full width
           "\uff0c\u3001\uff1b\uff1a\u3002\uff1f\uff01\u201c\u201d\u2018\u2019")            # full-width punctuation, curly quotes
ONE_CJK_RE = re.compile("[\u3400-\u9fff\uf900-\ufaff]")     # one Chinese character alone
SENTENCE_RE = re.compile("[\u4e00-\u9fff]{8,}")                # eight Chinese characters in a row: a sentence, not a word
LOCATE_DEFAULT, LOCATE_MAX = 8, 50       # lines
LOCATE_ENTRIES = 3                       # entries listed at most
LOCATE_WITH_ENTRIES = 5                  # lines given by default when entries are listed
LOCATE_BUDGET = 3 * 1024                 # bytes for the lines, less what the entries took; never below LOCATE_FLOOR
LOCATE_FLOOR = 1024
LOCATE_OUT = 12 * 1024                   # bytes for the lines when the caller gives limit
LOCATE_SNIPPET, LOCATE_HEAD = 70, 24     # characters of each line, and of its section heading
ENTRY_TITLE, ENTRY_STATE = 30, 18        # characters of an entry's title and status
LATER_TEXT = 120                         # characters of a later log line under an entry
BIG_FILE = 100 * 1024
MAX_SCAN_FILE = 8 * 1024 * 1024
RELAX_MARK = "[fewer words]"             # first line of an answer given for fewer words than were asked
RELAX_HINT_MARK = "[try fewer words]"    # the line that lists groups of fewer words, without lines
RELAX_WORDS_MAX = 8                      # queries of more words are not widened
RELAX_SINGLE_MAX = 8                     # a single word left counts only with this many lines or fewer
RELAX_HINT_GROUPS = 4
SECTION_ON = False                       # memory_section is exposed: main() sets it from --tools


def _relax_on():
    """Widening is off unless WALLABY_MEMORY_RELAX=1: by default a query that matches nothing says so."""
    return os.environ.get("WALLABY_MEMORY_RELAX", "").strip().lower() in ("1", "on", "true", "yes")


def _cap_int(value, default, hard):
    try:
        n = int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        raise ValueError(f"expected a whole number, got {value!r}") from None
    return max(1, min(n, hard))


def _count(n, noun):
    return f"{n} {noun}" + ("" if n == 1 else "s")


def _short(text, n):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "\u2026"


def _read_text(path):
    """A text file, or ValueError when it is over MAX_SCAN_FILE, so a huge file in the project cannot fill this
    process's memory. Every file read here goes through this, the memory files included."""
    size = os.path.getsize(path)
    if size > MAX_SCAN_FILE:
        raise ValueError(f"{os.path.basename(path)} is {size / 1048576:.1f} MB; files over "
                         f"{MAX_SCAN_FILE // 1048576} MB are not read")
    with open(path, "rb") as f:
        data = f.read(MAX_SCAN_FILE + 1)          # a file that grew since the size check stops here
    if len(data) > MAX_SCAN_FILE:
        raise ValueError(f"{os.path.basename(path)} grew past {MAX_SCAN_FILE // 1048576} MB while it was read")
    _saw(path, data)
    # The same text that open(..., encoding="utf-8", errors="replace") gives, newlines included.
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _read_lines(path):
    return _read_text(path).splitlines()


def _clip_lines(lines, max_bytes):
    """Whole lines up to max_bytes; a single line longer than that is cut."""
    kept, size = [], 0
    for line in lines:
        b = len(line.encode("utf-8")) + 1
        if size + b > max_bytes:
            if not kept:
                kept.append(line.encode("utf-8")[:max_bytes].decode("utf-8", "ignore"))
            return kept, True
        kept.append(line)
        size += b
    return kept, False


def entry_files(mem):
    """[(path, relative name)]: FAILURES.md when it is there, then what .memory/entry_files.json lists, inside the root."""
    names = ["FAILURES.md"]
    try:
        listed = json.loads(_read_text(os.path.join(mem.root, ENTRY_FILES_CONFIG))).get("files")
        if isinstance(listed, list):
            names += [str(x) for x in listed]
    except (OSError, ValueError, AttributeError):
        pass
    out, seen = [], set()
    for name in names:
        try:
            path, rel = project_file(mem, name)
        except (ValueError, OSError):
            continue
        if rel not in seen:
            seen.add(rel)
            out.append((path, rel))
    return out


def heading_entries(lines):
    """[(line, id, date, title, fields, body)]. An entry runs to the next ## or ### heading; a fenced example is not one."""
    out, cur, fence = [], None, False
    for n, line in enumerate(lines, 1):
        if line.startswith(("```", "~~~")):
            fence = not fence
        elif not fence:
            m = ENTRY_HEAD_RE.match(line)
            if m:
                cur = [n, m.group(1), m.group(2) or "", m.group(3).strip(), {}, []]
                out.append(cur)
                continue
            if line.startswith(("## ", "### ")):
                cur = None
                continue
        if cur is None:
            continue
        f = ENTRY_FIELD_RE.match(line)
        if f and f.group(1).strip() not in cur[4]:
            cur[4][f.group(1).strip()] = f.group(2).strip()
        cur[5].append(line)
    return [(n, i, d, title, fields, "\n".join(body)) for n, i, d, title, fields, body in out]


def _marked(text):
    low = str(text or "").lower()
    return any(m in low for m in SUPERSEDED_MARKS)


def _superseded_line(line):
    s = line.lstrip()
    return _marked(line) or s.startswith("- ~~") or s.startswith("~~")


def _entry_superseded(title, body):
    """The whole entry is superseded when its title or its status line says so; a mark on another line is partial."""
    t = str(title or "").lstrip()
    if _marked(t) or t.startswith("~~"):
        return True
    return any(_marked(ln) and STATUS_LINE_RE.match(ln) for ln in str(body or "").splitlines())


def _superseded_flags(lines):
    """Per line: does it sink below current lines? A whole superseded entry sinks; otherwise only the marked
    lines (a list item with its indented continuation)."""
    n = len(lines)
    flags = [False] * n
    i = 0
    while i < n:
        ln = lines[i]
        if ln.startswith("### "):
            j = i + 1
            while j < n and not lines[j].startswith(("### ", "## ")):
                j += 1
            if (_superseded_line(ln) or ln[4:].lstrip().startswith("~~")
                    or any(_marked(lines[k]) and STATUS_LINE_RE.match(lines[k]) for k in range(i + 1, j))):
                for k in range(i, j):
                    flags[k] = True
            else:
                k = i + 1
                while k < j:
                    if _superseded_line(lines[k]):
                        flags[k] = True
                        m = k + 1
                        while m < j and lines[m].startswith(("  ", "\t")):
                            flags[m] = True
                            m += 1
                        k = m
                        continue
                    k += 1
            i = j
            continue
        if ln.startswith("- "):
            j = i + 1
            while j < n and lines[j].startswith(("  ", "\t")):
                j += 1
            if any(_superseded_line(lines[k]) for k in range(i, j)):
                for k in range(i, j):
                    flags[k] = True
            i = j
            continue
        if _superseded_line(ln):
            flags[i] = True
        i += 1
    return flags


def split_ids(words):
    """IDs glued to other text become words of their own ("f-12's" -> "f-12", "'s"). Returns (words, the IDs)."""
    out, ids = [], []
    for w in words:
        found = list(ID_RE.finditer(w))
        if not found:
            out.append(w)
            continue
        pos = 0
        for m in found:
            out += [x for x in (w[pos:m.start()].strip(ID_EDGE),) if x]
            out.append(m.group(1))
            if m.group(1) not in ids:
                ids.append(m.group(1))
            pos = m.end()
        out += [x for x in (w[pos:].strip(ID_EDGE),) if x]
    return out, ids


def _id_prefix(eid):
    return eid.split("-", 1)[0].lower() + "-"


def _entry_order(words):
    """Sort key, highest first: an ID the query names, not superseded, the words together (all in the title or all
    on one line), more words in the title, then the newest (date, then number)."""
    def key(r):
        num = re.sub(r"\D", "", r["id"])
        return (r["id"].lower() in words, not r["superseded"], r["tight"], r["nt"], (r["date"], int(num) if num else 0))
    return key


def _entry_rows(lines, rel, words):
    """Entries of one file that hold every word in the ID and title or anywhere in the entry."""
    rows = []
    for n, eid, date, title, fields, body in heading_entries(lines):
        head, low = fold(eid + " " + title), fold(body)
        if not (all(w in head for w in words) or (words and all(w in head or w in low for w in words))):
            continue
        status = next((v for k, v in fields.items() if k.lower() in STATUS_FIELDS), "")
        nt = sum(1 for w in words if w in head)
        rows.append({"id": eid, "line": n, "lines": 1 + (len(body.rstrip().split("\n")) if body.strip() else 0),
                     "date": date, "title": title, "status": status, "file": rel,
                     "nt": nt, "tight": nt == len(words) or any(all(w in ln for w in words) for ln in low.split("\n")),
                     "superseded": _entry_superseded(title, body) or _marked(_short(status, 90))})
    rows.sort(key=_entry_order(words), reverse=True)
    return rows


def _entry_hits(files, words, ids):
    """(entries to list, how many matched, by ID?). An ID whose series an entry file uses (F always: FAILURES.md)
    is looked up by that ID alone."""
    per_file = []
    known = {"f-"}
    for path, rel in files:
        try:
            if os.path.getsize(path) > MAX_SCAN_FILE:
                continue
            lines = _read_lines(path)
        except OSError:
            continue
        prefixes = {_id_prefix(e[1]) for e in heading_entries(lines)} | ({"f-"} if rel == "FAILURES.md" else set())
        known |= prefixes
        per_file.append((lines, rel, prefixes))
    direct = [i for i in ids if _id_prefix(i) in known]
    rows = []
    for lines, rel, prefixes in per_file:
        if direct:
            for i in direct:
                if _id_prefix(i) in prefixes:
                    rows += [r for r in _entry_rows(lines, rel, [i]) if r["id"].lower() == i]
        else:
            rows += _entry_rows(lines, rel, words)
    if direct:
        rows.sort(key=lambda r: direct.index(r["id"].lower()))
    else:
        rows.sort(key=_entry_order(()), reverse=True)
    return rows[:LOCATE_ENTRIES], len(rows), bool(direct)


LATER_ROWS = 3                           # later lines are given when this many entries or fewer matched (or by ID)
REVERSAL_RE = re.compile(r"(?<![A-Za-z0-9_])(?:revert(?:ed|s)?|roll(?:ed|s)? back|rollback|withdr[ae]wn?|cancell?ed|called off|paused|"
                         r"reopened|superseded|undone|backed out)(?![A-Za-z0-9_])|\u6682\u505c|\u56de\u6eda|\u64a4\u56de|\u5e9f\u6b62|"
                         r"\u53d6\u6d88|\u91cd\u5f00|\u4f5c\u5e9f", re.I)   # and pause, roll back, withdraw, repeal, cancel, reopen, void in Chinese
NOT_BEFORE_RE = re.compile(r"\b(?:no|not|never|without)\s+(?:\w+\s+)?$", re.I)
ZH_NOT_BEFORE = ("\u65e0", "\u672a", "\u4e0d", "\u6ca1", "\u975e", "\u514d", "\u9632")   # no, not yet, not, none, non-, free of, against
ZH_NOUN_AFTER = ("\u5f00\u5173", "\u9884\u6848", "\u65b9\u6848", "\u6761\u4ef6", "\u673a\u5236", "\u7b56\u7565",
                 "\u6d4b\u8bd5", "\u6f14\u7ec3")   # switch, plan, scheme, condition, mechanism, policy, test, drill


def is_reversal(text):
    """The line takes something back (reverted, rolled back, withdrawn ...), and not as "not rolled back" or a "rollback plan"."""
    for m in REVERSAL_RE.finditer(text):
        before, after = text[max(0, m.start() - 16):m.start()], text[m.end():m.end() + 2]
        if NOT_BEFORE_RE.search(before) or before.rstrip().endswith(ZH_NOT_BEFORE) \
                or after.startswith(ZH_NOUN_AFTER) or re.match(r"\s*(?:plan|drill|test|switch)\b", text[m.end():], re.I):
            continue
        return True
    return False


def log_lines(mem):
    """Every dated line of LOG.md and its month volumes, with the file each is in."""
    out = []
    for path in _log_files(mem):
        rel = os.path.relpath(path, mem.root).replace(os.sep, "/")
        out += [{**h, "file": rel} for h in _dated_hits(path, [])]
    return out


def later_line(logs, eid, registered):
    """The newest dated log line naming the ID after the entry's date. On the entry's own date a line counts only when
    it takes the entry back or the ID is named twice that day (the first is usually the entry being logged)."""
    if not registered:
        return None
    pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(eid) + r"(?![0-9A-Za-z])", re.I)
    hits = [h for h in logs if h["date"] >= registered and pat.search(h["text"])]
    if not hits:
        return None
    day = max(h["date"] for h in hits)
    last = [h for h in hits if h["date"] == day]
    rev = [h for h in last if is_reversal(h["text"])]
    pick = (rev or sorted(last, key=lambda h: (h["file"] != "LOG.md", h["file"], h["line"])))[0]
    if day == registered and not rev and len(last) < 2:
        return None
    return pick, bool(rev)


def entry_block(files, words, ids, logs=()):
    """The entries part: (text, the line span of each listed entry). It states facts; it does not judge them."""
    shown, total, direct = _entry_hits(files, words, ids)
    if not shown:
        return "", []
    read = "read one: start_line=<line>, max_lines=<lines>"
    if direct:
        head = "[entries by ID] " + ("the other words were not used; " if len(words) > len(ids) else "") + read
    else:
        head = (f"[entries] {total} with all the words in one entry"
                + (f", showing {len(shown)} (current first, words together first)" if total > len(shown) else "") + "; " + read)
    out, spans, later = [head], [], 0
    for r in shown:
        state = r["status"] or "(no status line)"
        tag = " [superseded]" if r["superseded"] and not _marked(state) and not _marked(r["title"]) else ""
        out.append(f"{r['id']} \u00b7 {r['date']} \u00b7 {_short(r['title'], ENTRY_TITLE)}{tag} | {_short(state, ENTRY_STATE)}"
                   f" | {r['file']}:{r['line']}, {_count(r['lines'], 'line')}")
        spans.append((r["file"], r["line"], r["line"] + r["lines"] - 1))
        found = later_line(logs, r["id"], r["date"]) if logs and (direct or total <= LATER_ROWS) else None
        if found:
            h, rev = found
            later += 1
            out.append(f"  later: {h['file']}:{h['line']} [{h['date']}]{' [takes it back]' if rev else ''} "
                       f"{_short(h['text'], LATER_TEXT)}")
    if later:
        out[0] += "; status is what was registered, a later line is the newest log line naming the ID since"
    return "\n".join(out), spans


def _scan(files, words, limit, spans=()):
    """Lines with every word. Lines inside a listed entry are only counted. Superseded lines come last."""
    active, sunk, total, inside = [], [], 0, 0
    for path, rel in files:
        try:
            size = os.path.getsize(path)
            if size > MAX_SCAN_FILE:
                continue
            lines = _read_lines(path)
        except OSError:
            continue
        mine = [(a, b) for f, a, b in spans if f == rel]
        flags = _superseded_flags(lines)
        heading = ""
        for n, line in enumerate(lines, 1):
            m = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
            if m:
                heading = m.group(1)
            low = fold(line)
            if not has_all(words, low):
                continue
            total += 1
            if any(a <= n <= b for a, b in mine):
                inside += 1
                continue
            bucket = sunk if flags[n - 1] else active
            if len(bucket) < limit:
                at = max(0, low.find(words[0]) - LOCATE_SNIPPET // 3)
                snip = " ".join(line[at:at + LOCATE_SNIPPET].split())
                if flags[n - 1] and not _marked(snip) and not snip.startswith("~~"):
                    snip = "[superseded] " + snip
                big = "  [big file]" if size > BIG_FILE else ""
                bucket.append(f"{rel}:{n}{big} | \u00a7{heading[:LOCATE_HEAD]} | {snip}")
    return (active + sunk)[:limit], total, inside


def _relax_groups(files, words, plain=()):
    """When nothing matched: [(the words to keep, lines), ...], fewest lines first. Only the largest groups of words
    that meet on one line (or in one entry of an entry file) count; a single word counts only with RELAX_SINGLE_MAX
    lines or fewer. plain: more files, read line by line only (1.5.5: MEMORY.md and NOW.md with their topic files).
    1.5.5: a single Chinese character (用, 的, 是: "use", "of", "is") is in almost every line, so it is always dropped
    and never holds a group together."""
    words = list(dict.fromkeys(words))
    n = len(words)
    if not 2 <= n <= RELAX_WORDS_MAX:
        return []
    words = [w for w in words if not ONE_CJK_RE.fullmatch(w)]
    if not words:
        return []
    counts = {}

    def mask_of(low):
        m = 0
        for i, w in enumerate(words):
            if w in low:
                m |= 1 << i
        return m

    texts, plain_texts = [], []
    for group, out in ((files, texts), (plain, plain_texts)):
        for path, _rel in group:
            try:
                if os.path.getsize(path) > MAX_SCAN_FILE:
                    continue
                out.append(_read_lines(path))
            except OSError:
                continue
    for lines in texts + plain_texts:
        for line in lines:
            m = mask_of(fold(line))
            if m:
                counts[m] = counts.get(m, 0) + 1
    for lines in texts:           # an entry need not hold the words on one line (one-line groups are counted above)
        for _n, eid, _d, title, _f, body in heading_entries(lines):
            line_masks = {mask_of(ln) for ln in (fold(eid + " " + title), *fold(body).split("\n"))}
            whole = 0
            for m in line_masks:
                whole |= m
            if whole and whole not in line_masks:
                counts[whole] = counts.get(whole, 0) + 1
    if not counts:
        return []
    best = max(bin(m).count("1") for m in counts)
    if best >= n:
        return []
    groups = sorted((cnt, m) for m, cnt in counts.items() if bin(m).count("1") == best)
    if best == 1:
        groups = [g for g in groups if g[0] <= RELAX_SINGLE_MAX]
    return [([w for i, w in enumerate(words) if m >> i & 1], cnt) for cnt, m in groups]


def locate_entries(files, words, args, relax=True, logs=(), seen=None):
    """The entry part of memory_locate: (text, found anything). Raises ValueError for a limit that is not a number.
    logs: dated log lines for the later lines under entries; seen: a dict that gets the file of the first hit ("top")."""
    limit = _cap_int(args.get("limit"), LOCATE_DEFAULT, LOCATE_MAX)
    words, ids = split_ids(words)
    block, spans = entry_block(files, words, ids, logs)
    if seen is not None and spans:
        seen["top"] = spans[0][0]
    if block and not args.get("limit"):
        limit = LOCATE_WITH_ENTRIES
    hits, total, inside = _scan(files, words, limit, spans)
    note = ""
    if not total and ids and len(words) > len(ids):     # "F-12 still open": no line has it all, so by the ID alone
        hits, total, inside = _scan(files, ids, limit, spans)
        note = f"[by ID] no line has all the words; these lines have {' '.join(ids)}\n" if total else ""
    if not hits:
        if block:
            return block + "\n\n" + (f"lines: {_count(total, 'line')}, all inside the entries above" if total
                                     else "lines: none (the words are not on one line)"), True
        hint = ""
        groups = _relax_groups(files, words) if relax and _relax_on() else []
        if len(groups) == 1:
            kept = groups[0][0]
            inner, found = locate_entries(files, kept, args, relax=False, logs=logs, seen=seen)
            if found:
                dropped = [w for w in dict.fromkeys(words) if w not in kept]
                return (f"{RELAX_MARK} nothing matched all the words; showing \"{' '.join(kept)}\" without "
                        f"\"{' '.join(dropped)}\"\n\n" + inner), True
        elif groups:
            shown = " | ".join(f"\"{' '.join(kept)}\" {_count(cnt, 'line')}" for kept, cnt in groups[:RELAX_HINT_GROUPS])
            more = f", {len(groups) - RELAX_HINT_GROUPS} more" if len(groups) > RELAX_HINT_GROUPS else ""
            hint = f"{RELAX_HINT_MARK} the words never meet on one line; fewer words would find: {shown}{more}; pick one and ask again"
        tail = f"Nothing in {', '.join(rel for _, rel in files)} matches \"{' '.join(words)}\"."
        if any(SENTENCE_RE.search(w) for w in words):
            tail += "\nA word here is a whole sentence: split it into 1-5 words, space separated."
        return "\n\n".join([tail] + ([hint] if hint else [])), False
    shown = (f"{_count(total, 'line')} with all the words" + (f" (another {inside} inside the entries above)" if inside else "")
             + (f", showing the first {len(hits)}" if total - inside > len(hits) else ""))
    read = "; read with memory_section(file, start_line)" if SECTION_ON else "; open the file at the line shown"
    head = note + shown + ("" if block else read) + "; for more, give limit or add words"
    budget = LOCATE_OUT if args.get("limit") else max(LOCATE_BUDGET - len(block.encode("utf-8")), LOCATE_FLOOR)
    body, cut = _clip_lines(hits, budget)
    if seen is not None and not spans and hits:
        seen["top"] = hits[0].split(":", 1)[0]
    return "\n\n".join(([block] if block else []) + [head + (" (cut)" if cut else "") + "\n" + "\n".join(body)]), True


def t_locate(mem, args):
    text, err, _found = _locate(mem, args, relax=True)
    return text, err


def _locate(mem, args, relax):
    """(text, error, found anything). 1.5.5: with WALLABY_MEMORY_RELAX=1, a query that matches nothing anywhere is
    widened across the entry files and MEMORY.md and NOW.md (with their topic files), not the entry files alone."""
    q = fold(one_line(args.get("query"), 200))
    if not q:
        return "query is empty: say what you are looking for (a file, a topic, a name).", True, False
    terms = [t for t in re.split(r"\s+", q) if t]
    rows = []
    for ln in index_text(mem).splitlines():
        s = ln.strip()
        if not (s.startswith("|") or s.startswith("- ")) or set(s) <= set("|-: "):
            continue
        if s.lower().startswith(("| file", "| path", "| \u6587\u4ef6")):  # the last one is a Chinese "file" header
            continue
        if all(t in fold(s) for t in terms):
            rows.append(s)
    state = "\n\n".join(t for t in (state_text(state_hits(mem, terms)), undated_text(mem, terms)) if t)
    miss = (f"Nothing in INDEX.md matches \"{q}\". If the file exists, register it in INDEX.md the moment "
            "you find it; do not guess a path.")
    files = entry_files(mem)
    big = too_big_note(mem, files)
    seen, entries, found = {}, "", False
    if files:
        try:
            entries, found = locate_entries(files, terms, args, relax=False, logs=log_lines(mem), seen=seen)
        except ValueError as e:
            return f"limit: {e}", True, False
    hint = ""
    if relax and not (rows or found or state) and _relax_on():
        plain = []
        for key in ("NOW", "MEMORY"):
            try:
                plain.append((mem.path(key), FILES[key]))
            except ValueError:
                continue
            plain += topic_files(mem, key)
        groups = _relax_groups(files, terms, plain)
        if len(groups) == 1:
            kept = groups[0][0]
            inner, err, got = _locate(mem, {**args, "query": " ".join(kept)}, relax=False)
            if got and not err:
                dropped = [w for w in dict.fromkeys(terms) if w not in kept]
                return (f"{RELAX_MARK} nothing matched all the words; showing \"{' '.join(kept)}\" without "
                        f"\"{' '.join(dropped)}\"\n\n" + inner), False, True
        elif groups:
            shown = " | ".join(f"\"{' '.join(kept)}\" {_count(cnt, 'line')}" for kept, cnt in groups[:RELAX_HINT_GROUPS])
            more = f", {len(groups) - RELAX_HINT_GROUPS} more" if len(groups) > RELAX_HINT_GROUPS else ""
            hint = (f"{RELAX_HINT_MARK} the words never meet on one line; fewer words would find: {shown}{more}; "
                    "pick one and ask again")
    any_found = bool(rows or found or state)
    if not files:       # no entry file: the answer is what it was before entries existed
        tail = ("\n\n" + state if state else "") + ("\n\n" + hint if hint else "") + ("\n\n" + big if big else "")
        if not rows:
            sentence = ("\nA word here is a whole sentence: split it into 1-5 words, space separated."
                        if not state and any(SENTENCE_RE.search(w) for w in terms) else "")
            return miss + sentence + tail, False, any_found
        return "INDEX.md rows (a lookup, not a search):\n" + "\n".join(rows[:30]) + tail, False, any_found
    parts = [entries] if found else []
    fuse = fuse_line(mem, seen.get("top"))
    if fuse:
        parts.append(fuse)
    if rows:
        parts.append("INDEX.md rows (a lookup, not a search):\n" + "\n".join(rows[:30]))
    elif not found:
        parts += ([miss] if os.path.isfile(mem.path("INDEX")) else []) + [entries]
    return "\n\n".join(parts + ([state] if state else []) + ([hint] if hint else []) + ([big] if big else [])), \
        False, any_found


def too_big_note(mem, files):
    """1.5.4, from an outside review of 1.5.3. memory_locate skips a file above MAX_SCAN_FILE. This names each such
    file it would have searched (the entry files, the memory files with their topic files, the LOG volumes), so a
    miss there is not read as "not there"."""
    searched = list(files)
    for key in ("NOW", "MEMORY", "PROPOSALS"):
        try:
            searched.append((mem.path(key), FILES[key]))
        except ValueError:
            continue
        searched += topic_files(mem, key)
    try:
        searched += [(p, os.path.relpath(p, mem.root).replace(os.sep, "/")) for p in _log_files(mem)]
    except ValueError:
        pass
    big, seen = [], set()
    for path, rel in searched:
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size > MAX_SCAN_FILE and rel not in seen:
            seen.add(rel)
            big.append(f"{rel} ({size / 1048576:.1f} MB)")
    if not big:
        return ""
    return (f"[not searched] {', '.join(big)}: files over {MAX_SCAN_FILE // 1048576} MB are not read, so a match in "
            "them does not show here.")


FUSE_FILE_MAX = 25 * 1024     # a file this small that comes first twice in a row is cheaper to read whole
_LAST_TOP = []                # (root, file) that came first in the last memory_locate of this process


def fuse_line(mem, top):
    """1.5.0: the same small file came first in two memory_locate answers in a row: say reading it whole costs less."""
    key = (mem.root, top)
    again = bool(top) and _LAST_TOP == [key]
    _LAST_TOP[:] = [key]
    if not again:
        return ""
    try:
        size = os.path.getsize(os.path.join(mem.root, top))
    except OSError:
        return ""
    if size > FUSE_FILE_MAX:
        return ""
    how = "memory_section with start_line=1" if SECTION_ON else "your file reader"
    return (f"[read it whole] {top} came first twice in a row and is {size / 1024:.1f} KB: reading it whole "
            f"({how}) costs less than more lookups.")


SECTION_EXT = (".md", ".yaml", ".yml", ".json", ".txt", ".csv")
SECTION_LINES = 400
SECTION_BYTES, SECTION_BYTES_MAX = 12 * 1024, 24 * 1024

def _norm(text):
    return re.sub(r"[^\w]+", "", text or "", flags=re.UNICODE).lower()


def t_section(mem, args):
    try:
        path, rel = project_file(mem, args.get("file"))
    except (ValueError, OSError) as e:
        return f"file: {e}", True
    if off_limits(rel):
        return f"not read here: {rel} (.memory/, .git/ and files named like secrets are off limits)", True
    if os.path.splitext(rel)[1].lower() not in SECTION_EXT:
        return f"only text files are read here ({', '.join(SECTION_EXT)}): {rel}", True
    try:
        max_lines = _cap_int(args.get("max_lines"), SECTION_LINES, SECTION_LINES)
        max_bytes = _cap_int(args.get("max_bytes"), SECTION_BYTES, SECTION_BYTES_MAX)
        lines = _read_lines(path)
        total = len(lines)
        anchor = str(args.get("heading") or "").strip()
        if anchor:
            hs = _headings(lines)
            target = _norm(anchor)
            found = [h for h in hs if target and target in _norm(h[2])]
            if len(found) > 1:
                exact = [h for h in found if _norm(h[2]) == target]
                found = exact if len(exact) == 1 else found
            if not found:
                return (f"no heading matches \"{anchor}\"; the first 15 (line:heading): "
                        + "; ".join(f"{i + 1}:{t[:40]}" for i, _, t in hs[:15])), True
            if len(found) > 1:
                return (f"\"{anchor}\" matches {len(found)} headings; write it out in full or use start_line: "
                        + "; ".join(f"{i + 1}:{t[:40]}" for i, _, t in found[:10])), True
            start, level, _ = found[0]
            end = next((i for i, lv, _ in hs if i > start and lv <= level), total)
        elif args.get("start_line") not in (None, ""):
            start = _cap_int(args.get("start_line"), 1, max(total, 1)) - 1
            end = total
        else:
            return "give heading (a section) or start_line (a span of lines); there is no whole-file read", True
    except ValueError as e:
        return str(e), True
    except OSError as e:
        return f"file: {e}", True
    kept, cut = _clip_lines(lines[start:min(end, start + max_lines)], max_bytes)
    last = start + len(kept)
    more = last < end
    head = (f"[file] {rel}  [lines] {start + 1}\u2013{last} / {total}  [fingerprint] {seen_fingerprint(path)}"
            + ("  [truncated]" if more or cut else "") + (f"  [continue] start_line={last + 1}" if more else ""))
    return head + "\n" + "\n".join(kept), False


# 1.5.5: a new ID comes from the CLI, never from the agent's own count. take names a series (D for decisions); the CLI
# takes the next free ID of it under a lock and puts it in front. A new ID typed into the text is refused by the CLI.
TAKE_DOC = {"type": "string", "description": "series, e.g. D, to prepend a new ID"}


def take_args(args):
    """(["--take=D"], None), ([], None) without take, or (None, error)."""
    take = str(args.get("take") or "").strip().upper()
    if not take:
        return [], None
    if not re.fullmatch(r"[A-Z]{1,4}", take):
        return None, "take is a series of one to four capital letters, for example D."
    return ["--take=" + take], None


NO_TAKE = "take needs the governance CLI and .memory/, which hand out IDs under a lock. Nothing was written."


def t_propose(mem, args):
    fact = redact(one_line(args.get("fact")))
    source = redact(one_line(args.get("source"), 200))
    if not fact:
        return "fact is empty.", True
    if not source:
        return "source is required: where does this fact come from (a file path, a commit, the user's words)?", True
    low = fact.lower()
    for key in ("MEMORY", "PROPOSALS"):
        if any(low == x["text"].split(" — source:")[0].strip().lower() for x in mem.lines(key)):
            return f"Already in {FILES[key]}: nothing added.", False
    origin = re.sub(r"[^A-Za-z0-9_.:-]", "", ORIGIN)[:64]
    take, err = take_args(args)
    if err:
        return err, True
    res, err = cli_write(mem, ["propose", "--text=" + fact, "--source=" + source] + (["--origin=" + origin] if origin else [])
                         + take)
    if err:
        return err, True
    if res is None and take:
        return NO_TAKE, True
    if res is not None:
        if res.get("skipped"):
            return res["skipped"][:1].upper() + res["skipped"][1:] + ".", False
        return f"Proposed (not a fact until a person approves it):\n{written_line(res)}{journal_note(mem, res)}", False
    d, _ = today()
    line = f"- [{d}] {fact} — source: {source} (proposed" + (f" · from {origin}" if origin else "") + ")"
    with mem.locked():   # read and write as one step, or two writers at once lose a line
        text = mem.read("PROPOSALS") or PROPOSALS_HEADER
        mem.write("PROPOSALS", text.rstrip("\n") + "\n" + line + "\n")
    return f"Proposed (not a fact until a person approves it):\n{line}{journal_note(mem, None)}", False


def document_entry(args, meta, **entry):
    """Validate once for both log and close. Only copy fields from this call."""
    files = args.get("files", [])
    if not isinstance(files, list) or len(files) > 10:
        return None, "files must be a list of up to 10 project paths."
    if not files:
        return None, None
    for path in files:
        if (not isinstance(path, str) or not path or path != one_line(path, 300) or path != redact(path)
                or re.search(r'[\\:*?<>|#]', path) or off_limits(path)
                or any(not p or p.startswith(".") for p in path.split("/"))):
            return None, "Use relative file paths without hidden or sensitive names."
    entry["files"] = files
    fields = ("model", "modelId", "reasoning_effort", "reasoningEffort", "reasoning")
    from_meta = isinstance(meta, dict) and any(k in meta for k in fields)
    report = meta if from_meta else args
    # A long-lived server cannot use its startup environment as evidence about a later call.
    if meta is not None or any(k in args for k in fields):
        model = report.get("model", report.get("modelId"))
        effort = report.get("reasoning_effort", report.get("reasoningEffort"))
        if effort is None and isinstance(report.get("reasoning"), dict):
            effort = report["reasoning"].get("effort")
        entry.update(model=model if isinstance(model, str) and len(model) <= 80 else None,
                     reasoning_effort=effort if isinstance(effort, str) and len(effort) <= 24 else None,
                     _mcp_meta=from_meta)
    return entry, None


def t_note(mem, args, meta=None):
    text = redact(one_line(args.get("text")))
    if not text:
        return "text is empty.", True
    who = redact(one_line(args.get("source") or "agent", 80))
    take, err = take_args(args)
    if err:
        return err, True
    entry, err = document_entry(args, meta, face="log", text=text, source=who)
    if err:
        return err, True
    if entry and take:
        entry["take"] = take[0].split("=", 1)[1]
    res, err = cli_write(mem, ["log", "--text=" + text, "--source=" + who] + take, entry)
    if err:
        return err, True
    if res is None and take:
        return NO_TAKE, True
    if res is not None:
        return f"Logged in LOG.md:\n{written_line(res)}{journal_note(mem, res)}", False
    d, month = today()
    line = f"- [{d}] {text} — {who}"
    with mem.locked():
        mem.insert_log(month, line)
    return f"Logged in LOG.md:\n{line}{journal_note(mem, None)}", False


def t_now(mem, args):
    item = redact(one_line(args.get("item")))
    pointer = redact(one_line(args.get("pointer"), 200))
    if not item:
        return "item is empty.", True
    if not pointer:
        return "pointer is required: where the detail lives (a path or a link).", True
    res, err = cli_write(mem, ["now", "--text=" + item, "--pointer=" + pointer])
    if err:
        return err, True
    if res is not None:
        return f"NOW.md updated:\n{written_line(res)}{journal_note(mem, res)}", False
    d, _ = today()
    line = f"- [{d}] {item}; details: {pointer}"
    with mem.locked():
        mem.insert_after("NOW", now_heading(mem), line)
    return f"NOW.md updated:\n{line}{journal_note(mem, None)}", False


def now_heading(mem):
    for ln in (mem.read("NOW") or "").splitlines():
        s = ln.strip()
        if s.startswith("## ") and any(n in s[3:].lower() for n in NOW_IN_FLIGHT):
            return s
    return "## In flight"


def t_close(mem, args, meta=None):
    """1.5.5: tracked work finished, in one action: its line leaves NOW.md and LOG.md gets the entry with the evidence.
    The evidence is checked when it is written (a path that exists, a commit, a link, an ID, the user's quoted words),
    so a weekly scan of the wording is no longer the only thing that notices a NOW.md left behind."""
    match = one_line(args.get("match"), 200)
    text = redact(one_line(args.get("text")))
    pointer = redact(one_line(args.get("pointer"), 200))
    if not match or not text:
        return "match (words in NOW.md) and text (what happened) are both needed.", True
    if not pointer:
        return ("pointer is required: evidence a person can check, such as a path in this project, a commit, a link, "
                "an ID, or the user's words in quotes."), True
    entry, err = document_entry(args, meta, face="close", match=match, text=text, pointer=pointer)
    if err:
        return err, True
    res, err = cli_write(mem, ["close", "--match=" + match, "--text=" + text, "--pointer=" + pointer], entry)
    if err:
        return err, True
    if res is None:
        return ("memory_close needs the governance CLI and .memory/, which make the two edits one action. Without "
                "them, remove the line from NOW.md yourself, then call memory_note with the evidence."), True
    out = []
    for f in res.get("files") or []:
        out += [f"{f.get('file')}: - {r}" for r in f.get("removed") or []]
        out += [f"{f.get('file')}: + {r.get('text', '')}" for r in f.get("added") or []]
    return "Closed:\n" + "\n".join(out) + journal_note(mem, res), False


def t_check(mem, args):
    out, ran = [], 0
    present = [n for n in ("health_check.py", "reconcile.py") if os.path.exists(os.path.join(mem.root, "scripts", n))]
    notes = {n: script_note(mem, n) for n in present}
    gov_note = script_note(mem, "memory_governance.py")
    if project_copy(mem) and gov_note and os.path.exists(os.path.join(mem.root, "scripts", "memory_governance.py")):
        out.append(f"== memory_governance.py == {gov_note}")
    if os.path.isdir(os.path.join(mem.root, ".memory")):
        all_ok = not any(notes.values())
        r = run_governance(mem, ["doctor"] + ([] if all_ok else ["--skip-scripts"]))
        if r is not None:
            text = (r.stdout + r.stderr).strip()
            head = f"== doctor (exit {r.returncode}) ==\n{text[:4000]}"
            if not all_ok or "HEALTH exit=" in text or "RECONCILE exit=" in text or not present:
                return "\n\n".join(out + [head] + [f"== {n} == {notes[n]}" for n in present if notes[n]]), False
            out.append(head)   # an older CLI: add the scripts below
    for script in present:
        if notes[script]:
            out.append(f"== {script} == {notes[script]}")
            continue
        ran += 1
        try:
            r = subprocess.run([sys.executable, os.path.join(mem.root, "scripts", script)], cwd=mem.root,
                               capture_output=True, text=True, timeout=120)
            out.append(f"== {script} (exit {r.returncode}) ==\n{(r.stdout + r.stderr).strip()[:4000]}")
        except subprocess.TimeoutExpired:
            out.append(f"== {script} == timed out after 120 s")
    if not ran:
        return "\n\n".join(out) or "No scripts/health_check.py or scripts/reconcile.py under this memory root; nothing was run.", False
    return "\n\n".join(out), False


def t_lookup(mem, args):
    registry = one_line(args.get("registry") or "capability", 20).lower()
    if registry not in ("capability", "map", "goal", "docs"):
        return "registry must be 'capability', 'map', 'goal' or 'docs'.", True
    argv = ["lookup", "--json", "--registry", registry, "--query=" + one_line(args.get("query"), 200)]
    if args.get("status"):
        argv += ["--status=" + one_line(args.get("status"), 40)]
    try:
        limit = max(1, min(50, int(args.get("limit") or 10)))
    except (TypeError, ValueError):
        return "limit must be a number from 1 to 50.", True
    argv += ["--limit", str(limit)] + (["--detail"] if args.get("detail") else [])
    r = run_governance(mem, argv)
    if r is None:
        if registry == "docs":
            return "Document lookup needs memory_governance.py 1.5.5 or newer. Check both scripts with doctor.", True
        return NO_GOVERNANCE, True
    return (r.stdout.strip(), False) if r.returncode == 0 else ((r.stderr or r.stdout).strip()[:2000], True)


def t_route(mem, args):
    intent = one_line(args.get("intent"), 500)
    paths = [one_line(p, 300) for p in (args.get("paths") or []) if str(p).strip()][:50]
    if not intent and not paths:
        return "say what the change is (intent) or list the paths it touches.", True
    argv = ["route", "--json"]
    for e in (args.get("events") or [])[:9]:
        argv += ["--event=" + one_line(e, 40)]
    if args.get("reversible"):
        argv.append("--reversible")
    if args.get("single_area"):
        argv.append("--single-area")
    if args.get("detail"):
        argv.append("--detail")
    if paths:
        argv += ["--paths"] + [safe_arg(x) for x in paths]
    argv += ["--", intent]
    r = run_governance(mem, argv)
    if r is None:
        return NO_GOVERNANCE, True
    return (r.stdout.strip(), False) if r.returncode == 0 else ((r.stderr or r.stdout).strip()[:2000], True)


def t_status(mem, args):
    installed = mem.installed_version()
    memory = mem.read("MEMORY")
    facts = mem.lines("MEMORY")
    st = {"root": mem.root, "files_version": installed, "server_version": SERVER_VERSION,
          "identity": writer_identity(mem),
          "rules_release": RULES_VERSION, "writes_format": CORE_FORMAT, "facts": len(facts),
          "release_checks": update_status(),
          "facts_by_section": {s: sum(1 for f in facts if f["section"] == s) for s in sorted({f["section"] for f in facts})},
          "pending_proposals": len(mem.lines("PROPOSALS")),
          "in_flight": sum(1 for x in mem.lines("NOW") if x["section"].lower().startswith("in flight")),
          "index_rows": sum(1 for ln in mem.read("INDEX").splitlines() if ln.strip().startswith(("|", "- "))),
          "memory_tokens_est": est_tokens(memory),
          "memory_soft_wall": "~150 dated lines or ~8k estimated tokens"}
    hint = upgrade_hint(installed)
    if hint:
        st["upgrade"] = hint
    return json.dumps(st, ensure_ascii=False, indent=2), False


def t_changes(mem, args):
    refs, files = args.get("refs"), args.get("files")
    if refs:
        if not isinstance(refs, list):
            return 'refs is a list: [{"file": path, "fingerprint": what you saw}, ...]', True
        if len(refs) > MAX_REFS:
            return f"at most {MAX_REFS} files per call", True
        out = []
        for r in refs:
            r = r if isinstance(r, dict) else {}
            then = str(r.get("fingerprint") or "")
            try:
                path, name = project_file(mem, r.get("file"))
            except (ValueError, OSError) as e:
                out.append({"file": str(r.get("file") or ""), "status": "missing", "detail": str(e)})
                continue
            now = fingerprint(path)
            out.append({"file": name, "status": "unchanged" if now == then else "changed",
                        "fingerprint_then": then or None, "fingerprint_now": now})
        changed = sum(1 for o in out if o["status"] != "unchanged")
        return json.dumps({"changed": changed, "total": len(out), "refs": out}, ensure_ascii=False), False
    if files:
        if not isinstance(files, list) or len(files) > MAX_REFS:
            return f"files is a list of at most {MAX_REFS} paths", True
        out = []
        for name in files:
            try:
                path, rel = project_file(mem, name)
                out.append({"file": rel, "fingerprint": fingerprint(path)})
            except (ValueError, OSError) as e:
                out.append({"file": str(name), "status": "missing", "detail": str(e)})
        return json.dumps({"fingerprints": out}, ensure_ascii=False), False
    return ("give refs (files you read, with the fingerprints you saw) to see what changed, "
            "or files (paths) to take their fingerprints now"), True


DOCUMENT_ARGS = {
    "files": {"type": "array", "items": {"type": "string"}, "maxItems": 10},
    "model": {"type": "string", "maxLength": 80},
    "reasoning_effort": {"type": "string", "maxLength": 24},
}

TOOLS = {
    "memory_read": (t_read, "Start each task here for MEMORY.md, NOW.md, conflict rules and status. Pass task to find existing work. Use brief for one fact.",
                    {"type": "object", "properties": {
                        "task": {"type": "string", "description": "the user's words for the task"},
                        "paths": {"type": "array", "items": {"type": "string"}, "description": "files the task points to"},
                        "brief": {"type": "boolean"},
                        "full": {"type": "boolean", "description": "all of MEMORY.md"}}}),
    "memory_locate": (t_locate, "Find entries, INDEX.md rows and current status before saying work is done, shipped or pending.",
                      {"type": "object", "properties": {"query": {"type": "string", "description": (
                          "1-5 short words, e.g. 'pricing spec', all on one line or in one entry; not a whole "
                          "question. On a miss, try other words")},
                                                        "limit": {"type": "integer"}},
                       "required": ["query"]}),
    "memory_propose": (t_propose, "Queue a fact or rule in PROPOSALS.md for human approval.",
                       {"type": "object", "properties": {"fact": {"type": "string", "description": "one line"},
                                                         "source": {"type": "string", "description": "path, commit or user's words"},
                                                         "take": TAKE_DOC},
                        "required": ["fact", "source"]}),
    "memory_note": (t_note, "Log work in LOG.md. List changed indexed docs in files. Omit unknown settings.",
                    {"type": "object", "properties": {
                        "text": {"type": "string"}, "source": {"type": "string"}, "take": TAKE_DOC,
                        **DOCUMENT_ARGS}, "required": ["text"]}),
    "memory_now": (t_now, "Add a dated item and pointer to NOW.md (In flight).",
                   {"type": "object", "properties": {"item": {"type": "string"}, "pointer": {"type": "string"}}, "required": ["item", "pointer"]}),
    "memory_close": (t_close, "Move finished work from NOW.md to LOG.md. List changed docs in files.",
                     {"type": "object", "properties": {
                         "match": {"type": "string", "description": "words in NOW.md"},
                         "text": {"type": "string"},
                         "pointer": {"type": "string", "description": "checked path, commit, link, ID or user quote"},
                         **DOCUMENT_ARGS},
                      "required": ["match", "text", "pointer"]}),
    "memory_check": (t_check, "Weekly checks: doctor, else health_check.py and reconcile.py. Runs project scripts; no writes.",
                     {"type": "object", "properties": {}}),
    "memory_status": (t_status, "Client, versions, counts, budget and upgrades.",
                      {"type": "object", "properties": {}}),
    "memory_lookup": (t_lookup, "Check capabilities first. Use docs for model reports and detail for history. Read-only JSON.",
                      {"type": "object", "properties": {
                          "registry": {"type": "string", "enum": ["capability", "map", "goal", "docs"]},
                          "query": {"type": "string", "description": "all words in one row"},
                          "status": {"type": "string", "description": "active, incubating, retired"},
                          "limit": {"type": "integer", "description": "1-50, default 10"},
                          "detail": {"type": "boolean", "description": "full rows"}}}),
    "memory_route": (t_route, "Plan a change. Get reuse options, components, tier and premises as read-only JSON.",
                     {"type": "object", "properties": {
                         "intent": {"type": "string", "description": "planned change"},
                         "paths": {"type": "array", "items": {"type": "string"}, "description": "affected paths"},
                         "events": {"type": "array", "items": {"type": "string"}, "description": "e.g. feature"},
                         "reversible": {"type": "boolean", "description": "can undo locally"},
                         "single_area": {"type": "boolean", "description": "one map area"},
                         "detail": {"type": "boolean", "description": "lift 2 KB limit"}}}),
    "memory_changes": (t_changes, "Before delivery, recheck refs. Pass files for fingerprints. Read-only JSON.",
                       {"type": "object", "properties": {
                           "refs": {"type": "array", "items": {"type": "object", "properties": {
                               "file": {"type": "string"}, "fingerprint": {"type": "string"}},
                               "required": ["file", "fingerprint"]}},
                           "files": {"type": "array", "items": {"type": "string"}, "description": "paths under the root"}}}),
    "memory_section": (t_section, "Read part of a project file: the section under a heading, or lines from start_line. At most 400 lines / 24 KB a call; "
                       "a longer part says where to continue. Gives the fingerprint for memory_changes.",
                       {"type": "object", "properties": {
                           "file": {"type": "string", "description": "path under the root"},
                           "heading": {"type": "string", "description": "must match one heading"},
                           "start_line": {"type": "integer"},
                           "max_lines": {"type": "integer"},
                           "max_bytes": {"type": "integer"}},
                        "required": ["file"]}),
}
DEFAULT_TOOLS = set(TOOLS) - {"memory_section"}   # what --tools all gives; memory_section is there when named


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


# >>> mcp_hot_reload v1 >>>  (source: extras/shared/mcp_hot_reload.py | python3 extras/embed.py sync)
import base64
import contextlib
import tempfile
import os
import subprocess
import sys
import time
from pathlib import Path


class HotReload:
    """Hot reload for a single-file stdio MCP server.

    An MCP server is a child process that reads its code once, at start. After the file on disk changes, a running
    server keeps answering with the old code until someone reconnects it. With this class, the server looks at its
    own source files when a request arrives. For approved changes at least SETTLE seconds old, if the
    new code starts cleanly in a child process, the server replaces itself in place (os.execve): same pid, same
    pipes, so the client notices nothing, and the request in hand plus any bytes already read are handed to the new
    process. The first call after a code change is answered by the new code.

    Limits: in-place restart is POSIX only (elsewhere, and with <PREFIX>_HOT_RELOAD=0, the server only says that a
    reconnect is needed); new code that does not start is left alone and reported; a changed tool list is announced
    with tools/list_changed, which some clients ignore until they reconnect.

        hot = HotReload([__file__], SERVER_VERSION, prefix="MY_MCP")
        for raw in hot.lines(0):                         # instead of: for line in sys.stdin
            hot.check(raw + b"\n", client_name, tools_sig)   # does not return if the code changed
            ... handle raw.decode("utf-8", "replace") ...
            note = hot.take_note(tools_sig)              # one line for the caller, if there is news

    A new single-file server needs a full release hash known to this process or an installer record outside the
    project. Developers can explicitly set <PREFIX>_HOT_RELOAD_DEV=1 when starting a trusted checkout.
    The host must answer `--version` (print, exit 0): that is how new code is tried before the switch.
    """
    SETTLE = 2.0                 # seconds a changed file must have been left alone, so a half-written file is not loaded
    CARRY_MAX = 96 * 1024        # bytes of unread requests that can be handed over (they travel in the environment)
    MSG = {
        "updated": "[hot reload] this server now runs the code on disk: v{old} -> v{new}",
        "same_ver": "[hot reload] this server now runs the code on disk (still v{new})",
        "tools": "; tool descriptions or parameters changed, so reconnect if your client did not refresh them",
        "stale": "[hot reload] the code on disk changed ({files}) but this process still runs v{new}; reconnect to load it",
        "broken": "[hot reload] the new code on disk does not start ({why}); still running v{new}, and it will be loaded once fixed",
    }

    # Execute only the verified bytes. A checkout can swap the path between verification,
    # preflight and exec. Isolated Python keeps project modules off the import path too.
    _BOOT = """import os,sys
fd = int(sys.argv.pop(1))
sys.argv.pop(0)
__file__ = sys.argv[0]
with os.fdopen(fd, 'rb') as source:
    source.seek(0)
    code = source.read()
exec(compile(code, __file__, 'exec'))
"""

    def __init__(self, files, version, prefix="MCP", preflight=("--version",), *, project=None, releases=()):
        self.files = [Path(f).absolute() for f in files]
        self.project = Path(project or os.getcwd()).resolve()
        self.releases = frozenset(releases)
        self.development = os.environ.get(prefix + "_HOT_RELOAD_DEV") == "1"
        self.version, self.prefix, self.preflight = version, prefix, tuple(preflight)
        env = os.environ
        self.old_version = env.pop(prefix + "_HOT_FROM", None)      # set only in a process that just took over
        self.client = env.pop(prefix + "_HOT_CLIENT", None) or ""
        self.old_tools = env.pop(prefix + "_HOT_TOOLS", None)
        carry = env.pop(prefix + "_HOT_CARRY", "")
        try:
            self.buf = base64.b64decode(carry, validate=True) if carry else b""
        except ValueError:     # binascii.Error is a ValueError; only this server sets the variable
            self.buf = b""
        self.note, self.bad = "", None
        self.sig = self._sig()
        if self.old_version is not None:
            key = "updated" if self.old_version != version else "same_ver"
            self.note = self.MSG[key].format(old=self.old_version, new=version)

    def _sig(self):
        out = []
        for p in self.files:
            try:
                st = p.lstat()
                out.append((st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns))
            except OSError:
                out.append((0, 0, 0, 0))
        return tuple(out)

    def enabled(self):
        off = os.environ.get(self.prefix + "_HOT_RELOAD", "").strip().lower() in ("0", "off", "false")
        return os.name == "posix" and not off

    def lines(self, fd=0):
        """Yield one request line at a time (bytes, no newline), reading the pipe ourselves. Bytes read but not yet
        handled stay in self.buf, so they can be handed to the new process."""
        while True:
            i = self.buf.find(b"\n")
            if i >= 0:
                line, self.buf = self.buf[:i], self.buf[i + 1:]
                yield line
                continue
            try:
                chunk = os.read(fd, 65536)
            except InterruptedError:
                continue
            if not chunk:
                if self.buf:
                    line, self.buf = self.buf, b""
                    yield line
                return
            self.buf += chunk

    def check(self, pending=b"", client="", tools_sig=""):
        """Call once per incoming request, before handling it. Returns at once if nothing changed. If the code changed
        and the new code starts, this call does not return: the process becomes the new code, and `pending` (the
        request in hand, with its newline) plus self.buf go with it."""
        sig = self._sig()
        if sig == self.sig or sig == self.bad:
            return
        moved = [(p, a) for p, a, b in zip(self.files, sig, self.sig) if a != b]
        age = time.time() - max(a[0] for _, a in moved) / 1e9          # only the files that changed
        if 0 <= age < self.SETTLE:
            return
        changed = ", ".join(p.name for p, _ in moved)
        stale = self.MSG["stale"].format(files=changed, new=self.version)
        if not self.enabled():
            self.bad, self.note = sig, stale
            return
        carry = pending + self.buf
        if len(carry) > self.CARRY_MAX:
            return
        try:
            with contextlib.ExitStack() as stack:
                snapshot = None
                if not self.development:
                    data = self._approved_bytes()
                    if data is None:
                        self.bad, self.note = sig, stale
                        return
                    snapshot = stack.enter_context(tempfile.TemporaryFile())
                    snapshot.write(data)
                    snapshot.flush()
                why = self._try_start(snapshot)
                if why:
                    self.bad, self.note = sig, self.MSG["broken"].format(why=why, new=self.version)
                    return
                if sig != self._sig() or (snapshot and self._approved_bytes() != data):
                    self.bad, self.note = sig, stale
                    return
                env = dict(os.environ)
                env.update({self.prefix + "_HOT_FROM": self.version, self.prefix + "_HOT_CLIENT": client or "",
                            self.prefix + "_HOT_TOOLS": tools_sig or "",
                            self.prefix + "_HOT_CARRY": base64.b64encode(carry).decode("ascii")})
                argv = self._command(snapshot) + sys.argv[1:]
                if snapshot:
                    os.set_inheritable(snapshot.fileno(), True)
                sys.stdout.flush()
                os.execve(sys.executable, argv, env)
        except (OSError, ValueError, RuntimeError):
            self.bad, self.note = sig, stale

    def _approved_bytes(self):
        if len(self.files) != 1:
            return None  # an unpinned import tree cannot be approved as one script
        path = self.files[0]
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 2 * 1024 * 1024:
            return None
        with path.open("rb") as f:
            if not os.path.samestat(st, os.fstat(f.fileno())):
                return None
            data = f.read(st.st_size + 1)
        if len(data) != st.st_size:
            return None
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.releases:
            return data
        with reload_record(path, self.project).open("rb") as record:
            return data if record.read(66) == (digest + "\n").encode("ascii") else None

    def _command(self, snapshot):
        if snapshot is None:  # explicit development mode, including multi-file servers
            return [sys.executable, str(self.files[0])]
        return [sys.executable, "-I", "-S", "-X", "utf8", "-c", self._BOOT, str(snapshot.fileno()), str(self.files[0])]

    def _try_start(self, snapshot):
        """Try the approved snapshot in a child process before replacing this process."""
        try:
            r = subprocess.run(self._command(snapshot) + list(self.preflight), stdin=subprocess.DEVNULL,
                               pass_fds=(snapshot.fileno(),) if snapshot else (), capture_output=True,
                               text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as e:
            return type(e).__name__
        if r.returncode == 0:
            return ""
        tail = (r.stderr or r.stdout or "").strip().splitlines()
        return (tail[-1] if tail else f"exit code {r.returncode}")[:160]

    def tools_changed(self, tools_sig):
        """True in a process that just took over and whose tool list differs from the old one's."""
        return bool(self.old_tools) and bool(tools_sig) and tools_sig != self.old_tools

    def take_note(self, tools_sig=""):
        """The line for the caller, if any (new code was loaded, or new code does not start). Cleared once taken."""
        note, self.note = self.note, ""
        if note and self.old_version is not None and self.tools_changed(tools_sig):
            note += self.MSG["tools"]
            self.old_tools = None
        return note
# <<< mcp_hot_reload v1 <<<


def _tools_sig(allowed):
    """Fingerprint of the tool list, so a process that took over can tell the client when it changed."""
    listed = [[n, d, s] for n, (_, d, s) in TOOLS.items() if n in allowed]
    return hashlib.sha256(json.dumps(listed, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def serve(mem, allowed):
    if "memory_read" in allowed:
        start_release_checks(mem)
    try:
        _serve(mem, allowed)
    finally:
        if mem.notices:
            mem.notices.stop()


def _serve(mem, allowed):
    global CLIENT

    def send(obj):
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    # On POSIX the next request can run an approved upgrade without a reconnect.
    hot = HotReload([os.path.abspath(__file__)], SERVER_VERSION, prefix="WALLABY_MEMORY_MCP", project=mem.root)
    if hot.client:
        CLIENT = hot.client
    sig = _tools_sig(allowed)
    if hot.tools_changed(sig):
        send({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
    posix = os.name == "posix"
    for raw in (hot.lines(0) if posix else sys.stdin):
        if posix:
            hot.check(raw + b"\n", CLIENT, sig)      # does not return if the code changed: the new process takes this request
            raw = raw.decode("utf-8", "replace")
        else:
            hot.check()                              # elsewhere: only notes that a reconnect is needed
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(msg, dict):   # an array, null, a string or a number: answer, never crash
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request: expected a JSON object"}})
            continue
        rid, method, params = msg.get("id"), msg.get("method"), msg.get("params")
        if rid is None:  # notifications (initialized, cancelled) need no answer
            continue
        if params is None:
            params = {}
        if not isinstance(method, str):
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "invalid request: method must be a string"}})
            continue
        if not isinstance(params, dict):
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "invalid params: params must be an object"}})
            continue
        if method == "initialize":
            info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
            CLIENT = info["name"] if isinstance(info.get("name"), str) else ""
            asked = params.get("protocolVersion")
            send({"jsonrpc": "2.0", "id": rid, "result": {
                # the client's version back, so newer clients connect; only a date-shaped one, else ours
                "protocolVersion": asked if isinstance(asked, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", asked) else PROTOCOL,
                "capabilities": {"tools": {"listChanged": True}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": "Project memory in wallaby-memory files. Call memory_read before taking work; "
                                "propose new durable facts with memory_propose instead of asserting them. "
                                "Show the user any [update] line in the memory_read header. Never install an update automatically."}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": rid, "result": {}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": rid, "result": {"tools": [
                {"name": n, "description": d, "inputSchema": s} for n, (_, d, s) in TOOLS.items() if n in allowed]}})
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in allowed:
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"unknown tool: {name}"}})
                continue
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "invalid params: arguments must be an object"}})
                continue
            _SEEN.clear()
            try:
                if name in ("memory_note", "memory_close"):
                    meta = params.get("_meta")
                    text, is_err = TOOLS[name][0](mem, arguments, meta if isinstance(meta, dict) else {})
                else:
                    text, is_err = TOOLS[name][0](mem, arguments)
            except Exception as e:  # noqa: BLE001 — report, never crash the session
                text, is_err = f"{type(e).__name__}: {e}", True
            content = [{"type": "text", "text": text}]
            note = hot.take_note(sig)                # new code was loaded, or new code on disk does not start
            if note:
                content.append({"type": "text", "text": note})
            send({"jsonrpc": "2.0", "id": rid, "result": {"content": content, "isError": is_err}})
        else:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}})


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.environ.get("WALLABY_MEMORY_ROOT") or os.getcwd())
    ap.add_argument("--tools", default="all", help="comma-separated tool names; 'all' is every tool but memory_section, "
                    "so 'all,memory_section' adds it")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--origin", default=os.environ.get("WALLABY_MEMORY_ORIGIN") or "",
                    help="the piece of work this session does; written into every proposal")
    ap.add_argument("--call", metavar="TOOL", help="run one tool once and print its text, for clients without MCP; "
                    "exit 1 when the tool reports an error")
    ap.add_argument("--args", default="{}", help="with --call: the tool's arguments as one JSON object")
    ap.add_argument("--describe", action="store_true", help="print each tool with its arguments, then exit")
    a = ap.parse_args(argv)
    global ORIGIN, SECTION_ON, CLIENT
    ORIGIN = a.origin
    CLIENT = None if a.call else ""
    if a.version:
        print(f"{SERVER_NAME} {SERVER_VERSION} (wallaby-memory {RULES_VERSION}, core format {CORE_FORMAT})")
        return 0
    allowed = set()
    for t in (x.strip() for x in a.tools.split(",")):
        if t == "all":
            allowed |= DEFAULT_TOOLS
        elif t in TOOLS:
            allowed.add(t)
    SECTION_ON = "memory_section" in allowed
    if a.describe:
        for name, (_, desc, schema) in TOOLS.items():
            if name in allowed:
                props = schema.get("properties", {})
                req = set(schema.get("required", []))
                args_ = ", ".join(f"{k}{'' if k in req else '?'}: {v.get('type', 'any')}" for k, v in props.items())
                print(f"{name}({args_})\n    {desc}")
        return 0
    if a.call:
        if a.call not in allowed:
            print(f"unknown tool: {a.call} (see --describe)", file=sys.stderr)
            return 2
        try:
            call_args = json.loads(a.args or "{}")
            if not isinstance(call_args, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            print(f"--args must be one JSON object: {e}", file=sys.stderr)
            return 2
        try:
            text, is_err = TOOLS[a.call][0](Memory(a.root), call_args)
        except Exception as e:  # noqa: BLE001 — same report as over MCP
            text, is_err = f"{type(e).__name__}: {e}", True
        print(text)
        return 1 if is_err else 0
    serve(Memory(a.root), allowed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
