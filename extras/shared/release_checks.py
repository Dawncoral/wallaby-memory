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
