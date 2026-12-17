# >>> paths v1 >>>  (source: extras/shared/paths.py | python3 extras/embed.py sync)
def is_inside_root(root, path):
    """Compare resolved paths, including on systems where drives can differ."""
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False
# <<< paths v1 <<<
