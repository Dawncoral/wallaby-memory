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
