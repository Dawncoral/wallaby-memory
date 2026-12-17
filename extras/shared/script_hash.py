# >>> script_hash v1 >>>  (source: extras/shared/script_hash.py | python3 extras/embed.py sync)
def _script_digest(data: bytes) -> str:
    """Match entire script releases across Git LF and CRLF checkouts."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
# <<< script_hash v1 <<<
