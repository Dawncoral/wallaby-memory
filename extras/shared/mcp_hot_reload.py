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
