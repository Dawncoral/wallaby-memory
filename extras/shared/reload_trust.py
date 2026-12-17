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
