# >>> redaction v1 >>>  (source: extras/shared/redaction.py | python3 extras/embed.py sync)
REDACT_RULES = [(rx, repl) for _, rx, repl in SECRET_RULES] + [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<![A-Za-z0-9_])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![A-Za-z0-9_])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"(?<![A-Za-z0-9_:])(?:[0-9A-Fa-f]{1,4}:){1,6}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,5})?"
                r"(?![A-Za-z0-9_:])"), "[REDACTED_IP]"),
    (re.compile(r"/(?:Users|home)/[^/\s]+/"), "~/"),
    (re.compile(r"(?i)(?<![A-Za-z0-9_])[A-Z]:\\Users\\[^\\\s]+\\"), r"~\\"),
]


def redact(text):
    text = str(text)
    for rx, repl in REDACT_RULES:
        text = rx.sub(repl, text)
    return text
# <<< redaction v1 <<<
