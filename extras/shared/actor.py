# >>> actor v1 >>>  (source: extras/shared/actor.py | python3 extras/embed.py sync)
ACTOR_ENV = "WALLABY_MEMORY_ACTOR"
_ACTOR_BAD = re.compile(r"[^A-Za-z0-9_.:@/-]")


def actor_identity(value=None):
    """Who writes, and how we know: --actor, $WALLABY_MEMORY_ACTOR, AI_AGENT, or the host's own variables.
    The generic log label cli is not an identity, and the operating-system user name is never used."""
    if value:
        raw, source = value, "argument"
    elif os.environ.get(ACTOR_ENV):
        raw, source = os.environ[ACTOR_ENV], ACTOR_ENV
    else:
        raw, source = _detect(os.environ)
    raw = str(raw or "").strip()
    if redact(raw) != raw or raw.startswith(("/", "\\")):
        raw = ""
    actor = _ACTOR_BAD.sub("", raw)[:64] or None
    return {"actor": actor, "source": source if actor else None}


def resolve_actor(value=None):
    """--actor, else $WALLABY_MEMORY_ACTOR, else the agent this command runs under (actor_identity), else "cli"."""
    return actor_identity(value)["actor"] or "cli"
# <<< actor v1 <<<
