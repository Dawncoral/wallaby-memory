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
