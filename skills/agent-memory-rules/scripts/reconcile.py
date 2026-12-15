#!/usr/bin/env python3
# wallaby-agent-rules 1.5.5
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 WALLABY DATA PTY LTD (https://github.com/Dawncoral/wallaby-memory)
"""reconcile.py — weekly consistency audit between the dated log and current state.

Zero dependencies, Python 3.9+. Two scans:

  1. Closure contradictions: LOG.md entries that claim something is done
     (shipped / fixed / merged / published / resolved / ...) while the same
     topic still sits in NOW.md's "In flight" section. One of the two files
     is stale — most often NOW.md was never updated.
  2. Evidence-free closures: LOG.md entries that claim done but point at
     nothing — no file path, no ticket, no link, no backtick reference.
     A "done" you cannot verify is a rumor.

The health check catches structural drift; this script catches *narrative*
drift — the gap between what the log claims and what the state file shows.
Write discipline always loosens. The audit is what catches it.

Usage:
  python3 reconcile.py [target_dir] [--days N]   # default: cwd, 30 days

Exit code: 0 when clean, 1 when any scan reports findings.

Chinese: an entry with no Latin topic word is matched to an open line by the longest run of
Chinese characters the two share (CJK_MIN_RUN, default 4), once the completion words and the
generic words in CJK_GENERIC are left out of it. "In flight" may be headed 进行中 or 正在做.

Month volumes: when LOG.md has been split (`memory_governance.py split volume`), finished
months live in LOG/YYYY-MM.md beside it. The audit reads those volumes too, so a window that
reaches into last month still sees last month.
Tune the constants below to your project — they are configuration, not law.
"""

import re
import sys
from datetime import date
from pathlib import Path

# --- Configuration -----------------------------------------------------------

LOG_NAME = "LOG.md"
NOW_NAME = "NOW.md"

# Scan window: only log entries dated within the last N days are audited.
WINDOW_DAYS = 30

# Words that mark a log entry as a closure claim ("this got done"). Python's \b counts a Chinese character as part
# of a word, so "fixed了" would not match \b(fixed)\b; the boundaries below are ASCII-only for that reason.
_A = r"(?<![A-Za-z0-9_])"
_Z = r"(?![A-Za-z0-9_])"
CLOSURE_WORDS = re.compile(
    _A + r"(shipped|ships|done|closed|closes|fixed|fixes|merged|published|"
    r"released|resolved|launched|completed|landed|deployed|closed out)" + _Z +
    r"|已上线|已发布|已完成|已修复|已合并|已交付|已销|闭环"
    r"|做完了|完成了|上线了|修复了|搞定了|解决了|已解决|已关闭",
    re.I,
)

# A closure entry "has evidence" when it contains any of these.
BACKTICK = re.compile(r"`[^`]+`")
URL = re.compile(r"https?://\S+")
PATH_LIKE = re.compile(r"[\w.-]+/[\w./#-]+")         # dir/file or ops/runbook.md#anchor
FILE_LIKE = re.compile(_A + r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:md|py|js|ts|json|ya?ml|toml|sh|sql|pdf)" + _Z, re.I)
TICKET_LIKE = re.compile(r"#\d+" + _Z + "|" + _A + r"[A-Z]+-\d+" + _Z)     # #123, PROJ-123
ASCII_ALNUM = re.compile(r"[A-Za-z0-9]")

# Topic tokens: which words in a closure entry identify *what* was closed.
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
QUOTED_CJK = re.compile(r"[「『]([^」』]{2,8})[」』]|[《〈]([^》〉]{2,8})[》〉]")
CJK = "\u3400-\u9fff\uf900-\ufaff"
CJK_RUN = re.compile("[" + CJK + "]+")

# Chinese topics: a run of Chinese characters an entry and an open line share counts when it is at least CJK_MIN_RUN
# long and still has CJK_MIN_SPECIFIC characters once the generic words below are taken out (extend freely).
CJK_MIN_RUN = 4
CJK_MIN_SPECIFIC = 2
CJK_GENERIC = ("性能", "优化", "问题", "功能", "页面", "模块", "修复", "完成", "上线", "改版", "重构", "系统",
               "服务", "接口", "数据", "文档", "测试", "更新", "调整", "处理", "相关", "工作", "方案")

# Tokens too generic to identify a topic (extend freely).
STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "now",
    "via", "per", "our", "your", "its", "his", "her", "their", "after",
    "before", "update", "updated", "new", "v1", "v2", "v3",
}
VERSION_FRAG = re.compile(r"^v?\d+(\.\d+)*$", re.I)

# LOG entry format: - [YYYY-MM-DD] text   (newest on top, per template)
LOG_ENTRY = re.compile(r"^[-*]\s*\[(\d{4})-(\d{2})-(\d{2})\]\s*(.*)$")
# A bullet that starts with some other date (2026/12/01, [12-01], 2026年12月1日) is counted and named, not audited.
OTHER_DATE = re.compile(r"^[-*]\s*\[?\s*\d{1,4}\s*[-/.年月]\s*\d{1,2}")

# NOW.md's open section: "In flight", or a Chinese heading for it.
IN_FLIGHT_NAMES = ("in flight", "进行中", "正在做")


# --- Parsing -----------------------------------------------------------------

VOLUME_NAME = re.compile(r"^\d{4}-\d{2}\.md$")


def log_texts(path):
    """LOG.md plus its month volumes (LOG/YYYY-MM.md), if any."""
    texts = [path.read_text(encoding="utf-8", errors="replace")]
    vdir = path.with_name(path.stem)
    if vdir.is_dir():
        for vol in sorted(vdir.iterdir()):
            if vol.is_file() and VOLUME_NAME.match(vol.name):
                texts.append(vol.read_text(encoding="utf-8", errors="replace"))
    return texts


def parse_log(path, unread=None):
    """Return [(date, text)] for dated bullet entries in LOG.md and its month volumes. Bullets that start with a date
    in another form go to `unread`, when given, so the report can say how many it did not audit."""
    if not path.is_file():
        return None
    out = []
    for line in "\n".join(log_texts(path)).splitlines():
        m = LOG_ENTRY.match(line.strip())
        if not m:
            if unread is not None and OTHER_DATE.match(line.strip()):
                unread.append(line.strip())
            continue
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            if unread is not None:
                unread.append(line.strip())
            continue
        out.append((d, m.group(4).strip()))
    return out


def parse_in_flight(path, found=None):
    """Return the open bullet lines of NOW.md's 'In flight' section (or 进行中 / 正在做).

    Everything still listed under 'In flight' is treated as open — that is
    the convention: finished work leaves the section at the next closeout.
    `found`, when given, gets the heading, so a file without one can be reported.
    """
    if not path.is_file():
        return None
    lines = []
    in_section = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("## "):
            if in_section:
                break  # next section ends 'In flight'
            in_section = any(n in s.lower() for n in IN_FLIGHT_NAMES)
            if in_section and found is not None:
                found.append(s)
            continue
        if in_section and s.startswith(("- ", "* ")) and "~~" not in s:
            lines.append(s[2:])
    return lines


def path_tokens(text):
    """Paths in an entry, whole: "docs/pricing.md" is one topic, not "docs" and "pricing.md", so two entries under
    the same folder are not taken for the same work. Chinese written up against a path is not part of it."""
    out = []
    for m in PATH_LIKE.finditer(URL.sub(" ", text)):
        p = m.group(0).lower().rstrip(".-#/")
        p = re.sub("^[" + CJK + "]+(?=[a-z0-9])", "", p)
        p = re.sub("(?<=[a-z0-9])[" + CJK + "]+$", "", p)
        if "/" in p and ASCII_ALNUM.search(p):
            out.append(p)
    return out


def topic_tokens(text):
    """Extract topic-identifying tokens from a log entry: backticked words,
    quoted CJK names, and Latin tokens of length >= 4 that are not stopwords,
    dates, or version fragments. They keep that order and lose repeats, so the
    topic a finding names is the same on every run."""
    tokens = []
    for m in BACKTICK.finditer(text):
        w = m.group(0).strip("`")
        if "/" not in w and "." not in w and " " not in w and len(w) >= 2:
            tokens.append(w.lower())
    for m in QUOTED_CJK.finditer(text):
        tokens.append(m.group(1) or m.group(2))
    tokens += path_tokens(text)
    for m in TOKEN.finditer(PATH_LIKE.sub(" ", URL.sub(" ", text))):
        w = m.group(0)
        if (len(w) >= 4 and not VERSION_FRAG.match(w) and not w.isdigit()
                and w.lower() not in STOPWORDS
                and not CLOSURE_WORDS.fullmatch(w)):
            tokens.append(w.lower())
    return list(dict.fromkeys(tokens))


def cjk_runs(text, drop_closure=False):
    """The runs of Chinese characters in a line; in an entry, the completion words are left out first."""
    if drop_closure:
        text = CLOSURE_WORDS.sub(" ", text)
    return CJK_RUN.findall(text)


def _specific(run):
    for w in CJK_GENERIC:
        run = run.replace(w, " ")
    return sum(len(x) for x in CJK_RUN.findall(run))


def _common(a, b):
    """Longest run two strings share (both short, so the plain table is fine)."""
    best, end = 0, 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best, end = cur[j], i
        prev = cur
    return a[end - best:end]


def shared_cjk(entry_runs, line):
    """The Chinese topic an entry and an open line share, or "" when no shared run is long and specific enough."""
    for r in entry_runs:
        for o in cjk_runs(line):
            c = _common(r, o)
            if len(c) >= CJK_MIN_RUN and _specific(c) >= CJK_MIN_SPECIFIC:
                return c
    return ""


def has_evidence(text):
    return bool(BACKTICK.search(text) or URL.search(text)
                or any(ASCII_ALNUM.search(m.group(0)) for m in PATH_LIKE.finditer(text))
                or FILE_LIKE.search(text) or TICKET_LIKE.search(text))


# --- Scans -------------------------------------------------------------------

def scan_contradictions(entries, open_lines):
    """Closure entries whose topic still appears in an open NOW.md line."""
    findings = []
    for d, text in entries:
        if not CLOSURE_WORDS.search(text):
            continue
        topics = topic_tokens(text)
        runs = [r for r in cjk_runs(text, drop_closure=True) if len(r) >= CJK_MIN_RUN]
        if not topics and not runs:
            continue
        for line in open_lines:
            low = line.lower()
            hit = next((t for t in topics if t in low), None) or shared_cjk(runs, line)
            if hit:
                findings.append(
                    (d, text[:60], hit, line[:60]))
                break  # one open-line match per entry is enough
    return findings


def scan_evidence(entries):
    """Closure entries with nothing to verify against."""
    return [(d, text[:72]) for d, text in entries
            if CLOSURE_WORDS.search(text) and not has_evidence(text)]


# --- Main --------------------------------------------------------------------

def main(argv):
    target = Path(argv[1]) if len(argv) > 1 and not argv[1].startswith("-") else Path.cwd()
    days = WINDOW_DAYS
    if "--days" in argv:
        days = int(argv[argv.index("--days") + 1])

    unread, heading = [], []
    entries = parse_log(target / LOG_NAME, unread)
    open_lines = parse_in_flight(target / NOW_NAME, heading)
    problems = 0

    if entries is None:
        print("[skip] %s not found — the reconcile audit needs a dated log." % LOG_NAME)
        return 0
    if open_lines is None:
        print("[skip] %s not found — nothing to reconcile against." % NOW_NAME)
        return 0

    today = date.today()
    recent = [(d, t) for d, t in entries if 0 <= (today - d).days <= days]
    print("Auditing %d log entries from the last %d days against %d open line(s) in %s.\n"
          % (len(recent), days, len(open_lines), NOW_NAME))
    if not heading:
        print("[note] %s has no \"## In flight\" section (进行中 and 正在做 count too), so scan 1 compares the log "
              "with nothing.\n" % NOW_NAME)
    if unread:
        print("[note] %d log line(s) start with a date not written [YYYY-MM-DD] and were not audited, e.g. \"%s\".\n"
              % (len(unread), unread[0][:60]))

    contra = scan_contradictions(recent, open_lines)
    if contra:
        problems += len(contra)
        print("[1] Log says done, NOW.md still in flight (%d):" % len(contra))
        for d, entry, token, line in contra:
            print("    %s \"%s...\" — topic \"%s\" still open: \"%s...\"" % (d, entry, token, line))
        print("    One of the two is stale. Usually NOW.md was never updated.\n")
    else:
        print("[1] Log says done, NOW.md still in flight: none.\n")

    rumors = scan_evidence(recent)
    if rumors:
        problems += len(rumors)
        print("[2] \"Done\" with nothing to point at (%d):" % len(rumors))
        for d, entry in rumors:
            print("    %s \"%s...\"" % (d, entry))
        print("    A \"done\" you cannot verify is a rumor. Add a path, ticket, or link.\n")
    else:
        print("[2] \"Done\" with nothing to point at: none.\n")

    if problems:
        print("%d finding(s). Memory is not written, it is audited." % problems)
        return 1
    print("Clean. Log and state agree with each other.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
