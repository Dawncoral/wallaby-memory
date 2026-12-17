# >>> update_lock v1 >>>  (source: extras/shared/update_lock.py | python3 extras/embed.py sync)
LOCK_WAIT = 10.0    # seconds a write waits for another writer
LOCK_STALE = 120    # seconds after which a left-behind lock belongs to a process that died


@contextlib.contextmanager
def _memory_lock(root, wait=LOCK_WAIT, directory=None):
    """One writer at a time for this root, across processes. Without .memory/ the project gets no new file:
    the lock normally lives in the system temp directory, named after the root."""
    name = "wallaby-memory-" + hashlib.sha256(os.path.realpath(root).encode("utf-8")).hexdigest()[:16] + ".lock"
    lock = os.path.join(directory or tempfile.gettempdir(), name)
    deadline = time.time() + wait
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            break
        except FileExistsError:
            try:
                if time.time() - os.lstat(lock).st_mtime > LOCK_STALE:
                    os.unlink(lock)
                    continue
            except OSError:
                pass
        except PermissionError:
            pass   # Windows: the file is still being deleted by the last writer
        if time.time() >= deadline:
            raise RuntimeError("another write to this memory is still running; try again")
        time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)
        try:
            os.unlink(lock)
        except OSError:
            pass
# <<< update_lock v1 <<<
