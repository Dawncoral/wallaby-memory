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
