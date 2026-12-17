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
