# >>> memory_text v1 >>>  (source: extras/shared/memory_text.py | python3 extras/embed.py sync)
LOG_HEADER = "# LOG.md — dated log\n\n> Append-only. Newest entry on top. One line per thing that happened.\n\n"
PROPOSALS_HEADER = ("# PROPOSALS.md — trust-building queue\n\n> New durable facts wait here until a human (or an approving tool) moves them\n"
                    "> into MEMORY.md. One dated, sourced line per proposal.\n\n")

NOW_IN_FLIGHT = ("in flight", "进行中", "正在做")
NOW_IDLE_DAYS = 30

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
_FENCE = re.compile(r"^\s*(```|~~~)")

CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
DATED_LINE = re.compile(r"^- \[(\d{4}-\d{2}-\d{2})\]\s+(.*)$")
TOPIC_MARK = "<!-- split:body -->"


def one_line(text, limit=500):
    """One line of plain text: control characters (NUL among them) become spaces, runs of space become one."""
    return " ".join(CONTROL_RE.sub(" ", str(text or "")).split())[:limit]


def est_tokens(text):
    cjk = len(re.findall("[\u3000-\u9fff\uac00-\ud7af]", text))
    return cjk + (len(text) - cjk) // 4


def _hidden_lines(lines):
    """Indices of lines inside an HTML comment or a fenced code block: examples, not entries."""
    out, fence, comment = set(), False, False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if comment:
            out.add(i)
            if "-->" in s:
                comment = False
            continue
        if _FENCE.match(ln):
            out.add(i)
            fence = not fence
            continue
        if fence:
            out.add(i)
            continue
        if s.startswith("<!--"):
            out.add(i)
            if "-->" not in s:
                comment = True
    return out


def _headings(lines):
    """(index, level, title) of every Markdown heading outside comments and fenced code."""
    hidden = _hidden_lines(lines)
    out = []
    for i, ln in enumerate(lines):
        if i in hidden:
            continue
        m = _HEADING.match(ln.rstrip("\r\n"))
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out
# <<< memory_text v1 <<<
