#!/usr/bin/env python3
"""smoke_test.py — wallaby_memory_mcp against a live server on a temporary project.

Usage: python3 smoke_test.py   (never touches a real project)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

os.environ["WALLABY_MEMORY_NO_NETWORK"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "wallaby_memory_mcp.py")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


class Server:
    def __init__(self, root, tools="all", extra=(), env=None):
        self.p = subprocess.Popen([sys.executable, SERVER, "--root", root, "--tools", tools, *extra],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  encoding="utf-8", env=dict(os.environ, **(env or {})))
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def tool(self, name, **args):
        r = self.call("tools/call", {"name": name, "arguments": args})
        if "error" in r:
            return r["error"]["message"], True
        return r["result"]["content"][0]["text"], r["result"]["isError"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=5)


FAILURES = """<!-- wallaby-agent-rules 1.4.0 -->
# FAILURES.md

## Entry format

```markdown
### F-001 · YYYY-MM-DD · <stale / invented / missing / not-loaded>
- **Status**: open / verified on YYYY-MM-DD in <scenario>.
```

## Regression entries

### F-003 · 2026-11-02 · Deploy note went stale
- **Trigger**: asked which port the gateway listens on
- **Observed**: answered 8080 from an old note
- **Status**: verified on 2026-11-05

### F-002 · 2026-10-20 · Invented a refund rule
- **Trigger**: asked about refunds for the gateway plan
- **Observed**: said refunds are automatic
- **Status**: open
"""
DECISIONS = """# Decisions

### D-002 · 2026-11-10 · Move billing to monthly invoices
- **Status**: decided
- Invoices go out on the first working day.

### D-001 · 2026-09-01 · ~~Weekly invoices~~
- **Status**: [superseded by D-002]
- Invoices went out every Monday.
"""


def entries_checks():
    """1.5.0: entries in memory_locate, memory_section, and widening only when WALLABY_MEMORY_RELAX=1."""
    plain = tempfile.mkdtemp(prefix="memmcp-plain-")
    proj = tempfile.mkdtemp(prefix="memmcp-entries-")
    try:
        with open(os.path.join(plain, "INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# INDEX.md\n\n| File | What it is |\n|---|---|\n| `docs/pricing.md` | Pricing spec |\n")
        sp = Server(plain)
        sp.call("initialize")
        check("entries: without an entry file the answer is word for word what it was",
              sp.tool("memory_locate", query="pricing") == ("INDEX.md rows (a lookup, not a search):\n| `docs/pricing.md` | Pricing spec |", False)
              and sp.tool("memory_locate", query="kubernetes", limit=3) == (
                  "Nothing in INDEX.md matches \"kubernetes\". If the file exists, register it in INDEX.md the moment "
                  "you find it; do not guess a path.", False))
        sp.close()
        for name, body in (("FAILURES.md", FAILURES), ("decisions.md", DECISIONS)):
            with open(os.path.join(proj, name), "w", encoding="utf-8") as f:
                f.write(body)
        os.makedirs(os.path.join(proj, ".memory"))
        os.makedirs(os.path.join(proj, "notes"))
        with open(os.path.join(proj, "notes", "secrets.md"), "w", encoding="utf-8") as f:
            f.write("# not for agents\n")
        with open(os.path.join(proj, ".memory", "entry_files.json"), "w", encoding="utf-8") as f:
            json.dump({"files": ["decisions.md", "../outside.md"]}, f)
        s = Server(proj)
        s.call("initialize")
        names = {t["name"] for t in s.call("tools/list")["result"]["tools"]}
        check("entries: memory_section is not in --tools all", "memory_section" not in names and "memory_locate" in names)
        text, err = s.tool("memory_locate", query="gateway 8080")
        check("entries: words on different lines of one entry find it",
              not err and text.startswith("[entries] 1 with all the words in one entry; read one: start_line=<line>, max_lines=<lines>\n"
                                          "F-003 · 2026-11-02 · Deploy note went stale | verified on 2026-… | FAILURES.md:13, 4 lines")
              and "lines: none (the words are not on one line)" in text, text)
        text, _ = s.tool("memory_locate", query="gateway")
        check("entries: newest first, then the lines outside them",
              text.index("F-003 ·") < text.index("F-002 ·")
              and "lines: 2 lines, all inside the entries above" in text, text)
        text, _ = s.tool("memory_locate", query="stale")
        check("entries: a fenced example is not an entry", "F-003 ·" in text and "F-001 ·" not in text.split("\n\n")[0], text)
        text, _ = s.tool("memory_locate", query="F-002 still open?")
        check("entries: an ID goes straight to its entry",
              text.startswith("[entries by ID] the other words were not used;") and "F-002 ·" in text and "F-003 ·" not in text, text)
        text, _ = s.tool("memory_locate", query="invoices")
        check("entries: listed entry files count, a superseded entry comes last",
              text.index("D-002 ·") < text.index("D-001 ·") and "decisions.md:3, 3 lines" in text, text)
        text, err = s.tool("memory_locate", query="gateway", limit="many")
        check("entries: limit must be a number", err and text.startswith("limit:"), text)
        text, _ = s.tool("memory_locate", query="scenario")
        check("entries: without memory_section the lines say where to look",
              text.startswith("1 line with all the words; open the file at the line shown;"), text)
        text, _ = s.tool("memory_locate", query="gateway kubernetes")
        check("entries: no widening by default", "[fewer words]" not in text
              and "Nothing in FAILURES.md, decisions.md matches \"gateway kubernetes\"." in text, text)
        s.close()
        s = Server(proj, env={"WALLABY_MEMORY_RELAX": "1"})
        s.call("initialize")
        text, _ = s.tool("memory_locate", query="gateway kubernetes")
        check("relax=1: one group of fewer words answers, and says what it dropped",
              text.startswith("[fewer words] nothing matched all the words; showing \"gateway\" without \"kubernetes\"\n\n[entries] 2"), text)
        text, _ = s.tool("memory_locate", query="automatic monday")
        check("relax=1: groups that tie are listed, not picked",
              text.startswith("Nothing in FAILURES.md, decisions.md matches") and "[try fewer words]" in text
              and "\"automatic\" 1 line" in text and "\"monday\" 1 line" in text, text)
        s.close()
        s = Server(proj, tools="all,memory_section")
        s.call("initialize")
        names = {t["name"] for t in s.call("tools/list")["result"]["tools"]}
        check("section: exposed when named", "memory_section" in names and len(names) == 12, names)
        text, _ = s.tool("memory_locate", query="scenario")
        check("section: lines outside entries point to it",
              text.startswith("1 line with all the words; read with memory_section(file, start_line);")
              and "FAILURES.md:8 | §F-001 · YYYY-MM-DD · <st |" in text, text)
        text, err = s.tool("memory_section", file="FAILURES.md", start_line=18, max_lines=4)
        fp = re.search(r"\[fingerprint\] ([0-9a-f]{16})", text)
        check("section: reads the entry by its line and length",
              not err and text.split("\n")[0].startswith("[file] FAILURES.md  [lines] 18–21 / 21  [fingerprint] ")
              and text.endswith("- **Status**: open") and "[continue]" not in text, text)
        text, _ = s.tool("memory_section", file="FAILURES.md", start_line=18, max_lines=2)
        check("section: a longer part says where to continue", "[truncated]  [continue] start_line=20" in text, text)
        stamp = json.loads(s.tool("memory_changes", files=["FAILURES.md"])[0])
        check("section: its fingerprint is the one memory_changes takes",
              fp and stamp["fingerprints"][0]["fingerprint"] == fp.group(1), (text[:200], stamp))
        text, err = s.tool("memory_section", file="decisions.md", heading="monthly invoices")
        check("section: by heading, up to the next heading of its level",
              not err and "[lines] 3–6 / 9" in text and "Weekly" not in text, text)
        for bad in (".memory/entry_files.json", "../outside.md", "notes/secrets.md"):
            text, err = s.tool("memory_section", file=bad, start_line=1)
            check(f"section: refuses {bad}", err, text)
        text, err = s.tool("memory_section", file="FAILURES.md")
        check("section: no whole-file read", err and "heading" in text, text)
        s.close()
    finally:
        shutil.rmtree(plain, ignore_errors=True)
        shutil.rmtree(proj, ignore_errors=True)


def _mb(root, rel):
    return "%.1f MB" % (os.path.getsize(os.path.join(root, rel)) / 1048576)


def _write(root, files):
    for rel, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)) or root, exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
            f.write(body)


BIG_MEMORY = ("<!-- wallaby-agent-rules 1.0.1 -->\n# MEMORY.md - permanent facts and iron rules\n\n"
              "## Facts\n\n- [2026-11-01] Invoices go out monthly.\n\n"
              "## Rules\n\n- [2026-11-01] Look in INDEX.md before searching.\n\n"
              "## Team\n\n<!-- Example: - [2026-01-01] Never page anyone at night. -->\n"
              "- [2026-11-02] Sam owns billing.\n- [2026-11-02] Never page Sam after 22:00.\n\n"
              "## Infrastructure\n\n"
              + "".join(f"- [2026-10-{1 + i % 28:02d}] host-{i} runs worker pool {i} behind the east gateway.\n"
                        for i in range(90)))


def tiers_checks():
    """1.5.0: memory_read in tiers (brief, the MEMORY.md core), later log lines under entries, whole-ID matching,
    and the read-it-whole hint in memory_locate."""
    proj = tempfile.mkdtemp(prefix="memmcp-tiers-")
    try:
        small = "<!-- wallaby-agent-rules 1.0.1 -->\n# MEMORY.md\n\n## Facts\n\n- [2026-11-01] Invoices go out monthly.\n\n## Team\n\n- [2026-11-02] Sam owns billing.\n"
        _write(proj, {"MEMORY.md": small, "NOW.md": "# NOW.md\n\n## In flight\n\n- [2026-11-03] Billing rewrite; details: docs/b.md\n"})
        s = Server(proj)
        s.call("initialize")
        text, err = s.tool("memory_read")
        check("read: a MEMORY.md of 6 KB or less is given whole, as before",
              not err and "=== MEMORY.md ===\n" + small.strip() + "\n\n=== NOW.md ===" in text, text[:400])
        s.close()

        _write(proj, {"MEMORY.md": BIG_MEMORY})
        s = Server(proj)
        s.call("initialize")
        text, _ = s.tool("memory_read")
        mem = text.split("=== NOW.md ===")[0]
        check("read: past 6 KB, the core sections whole and the others by heading",
              len(BIG_MEMORY.encode()) > 6 * 1024 and "=== MEMORY.md — core sections (Facts, Rules): " in mem
              and "Invoices go out monthly" in mem and "Look in INDEX.md" in mem and "host-5 runs" not in mem
              and "Sam owns billing" not in mem
              and "## Not shown: 2 sections, 92 lines — read one when the task touches it, with your file reader" in mem
              and "- Team (line 12, 2 lines)" in mem and "- Infrastructure (line 18, 90 lines)" in mem, mem)
        check("read: rule lines of the other sections come along, examples in comments do not",
              "- (Team) [2026-11-02] Never page Sam after 22:00." in mem and "page anyone at night" not in mem, mem)
        check("read: the core is far smaller than the file", len(mem.encode()) < len(BIG_MEMORY.encode()) // 3, len(mem.encode()))
        text, _ = s.tool("memory_read", full=True)
        check("read: full=true gives the whole file", "=== MEMORY.md ===\n" in text and "host-89 runs" in text, text[:200])
        s.close()
        s = Server(proj, env={"WALLABY_MEMORY_CORE_SPLIT": "0"})
        s.call("initialize")
        check("read: WALLABY_MEMORY_CORE_SPLIT=0 gives the whole file", "host-89 runs" in s.tool("memory_read")[0])
        s.close()

        s = Server(proj, tools="all,memory_section")
        s.call("initialize")
        mem = s.tool("memory_read")[0].split("=== NOW.md ===")[0]
        check("read: with memory_section exposed, the pointer names it",
              'with memory_section(file="MEMORY.md", heading=...)' in mem, mem[-400:])
        sec, err = s.tool("memory_section", file="MEMORY.md", heading="Team")
        check("read: a listed heading reads back with memory_section", not err and "Sam owns billing" in sec, sec)
        s.close()

        _write(proj, {".memory/read.json": json.dumps({"core_sections": ["Facts", "Rules", "Team"]})})
        s = Server(proj)
        s.call("initialize")
        mem = s.tool("memory_read")[0].split("=== NOW.md ===")[0]
        check("read: .memory/read.json names the core", "core sections (Facts, Rules, Team)" in mem
              and "Sam owns billing" in mem and "- Infrastructure (line 18, 90 lines)" in mem, mem[:300])
        s.close()
        _write(proj, {".memory/read.json": json.dumps({"core_sections": ["Infrastructure"]})})
        s = Server(proj)
        s.call("initialize")
        mem = s.tool("memory_read")[0].split("=== NOW.md ===")[0]
        check("read: a core over its aim is still given whole, and says so",
              "host-89 runs" in mem and "over the 6.3 KB aim" in mem and "split topic" in mem, mem[:300])
        s.close()
        _write(proj, {".memory/read.json": json.dumps({"core_sections": ["Nothing like this"]})})
        s = Server(proj)
        s.call("initialize")
        check("read: no core section found means the whole file", "=== MEMORY.md ===\n" in s.tool("memory_read")[0])
        s.close()
        os.remove(os.path.join(proj, ".memory", "read.json"))

        _write(proj, {"CAPABILITIES.md": "# CAPABILITIES.md\n\n## Capabilities\n\n"
                                         "| Capability | Form | Entry point | Trigger words | State | Call / output |\n|---|---|---|---|---|---|\n"
                                         "| Invoice export | Script | `scripts/invoices.py` | invoice export | active | `python3 scripts/invoices.py` |\n"})
        os.makedirs(os.path.join(proj, "scripts"), exist_ok=True)
        shutil.copy(os.path.join(HERE, os.pardir, "memory-governance", "memory_governance.py"),
                    os.path.join(proj, "scripts", "memory_governance.py"))
        s = Server(proj)
        s.call("initialize")
        text, err = s.tool("memory_read", brief=True)
        check("brief: no file bodies, the status stays, and no task means nothing matched",
              not err and "=== MEMORY.md" not in text and "=== NOW.md" not in text and "[brief]" in text
              and "No task given" in text and "[status]" in text, text)
        text, _ = s.tool("memory_read", brief=True, task="fix a typo in the footer")
        check("brief: nothing hinted, no warning", "[brief]" in text and "! The task" not in text and "No task given" not in text, text)
        text, _ = s.tool("memory_read", brief=True, task="add an invoice export")
        check("brief: a hint says this is not a one-fact read",
              "! The task may already have something below" in text and "Invoice export" in text
              and text.index("! The task") < text.index("Invoice export"), text)
        s.close()

        log = ("<!-- wallaby-agent-rules 1.0.1 -->\n# LOG.md\n\n## 2026-11\n\n"
               "- [2026-11-20] D-002 rolled back: invoices go out weekly again\n"
               "- [2026-11-12] D-0021 unrelated cleanup\n"
               "- [2026-11-10] D-002 decided: monthly invoices\n"
               "- [2026-11-10] D-003 decided: no rollback plan needed for the export\n")
        _write(proj, {"decisions.md": DECISIONS + "\n### D-003 · 2026-11-10 · Export in CSV\n- **Status**: decided\n"
                                      "\n### D-004 · 2026-11-10 · Keep the old queue\n- **Status**: decided\n",
                      ".memory/entry_files.json": json.dumps({"files": ["decisions.md"]}), "LOG.md": log,
                      "LOG/2026-10.md": "# LOG.md — 2026-10\n\n- [2026-10-02] D-004 reverted the same day\n"})
        s = Server(proj)
        s.call("initialize")
        text, _ = s.tool("memory_locate", query="D-002")
        check("later: the newest log line since the entry, marked when it takes the entry back",
              "D-002 · 2026-11-10 · Move billing to monthly invoi… | decided |" in text
              and "\n  later: LOG.md:6 [2026-11-20] [takes it back] D-002 rolled back: invoices go out weekly again" in text
              and "status is what was registered" in text.split("\n")[0], text)
        text, _ = s.tool("memory_locate", query="D-002 invoices")
        check("later: given with other words too", "later: LOG.md:6 [2026-11-20] [takes it back]" in text, text)
        check("ID words: d-002 is not d-0021 in the latest state",
              "D-0021" not in s.tool("memory_locate", query="D-002")[0])
        text, _ = s.tool("memory_locate", query="D-003")
        check("later: the entry's own day alone is the entry being logged, and a rollback plan takes nothing back",
              "later:" not in text and "status is what was registered" not in text, text)
        text, _ = s.tool("memory_locate", query="D-004")
        check("later: a line older than the entry does not count", "later:" not in text, text)
        _write(proj, {"LOG.md": log + "- [2026-11-10] D-003 reopened after review\n"})
        text, _ = s.tool("memory_locate", query="D-003")
        check("later: the same day counts when the line takes it back", "later: LOG.md:10 [2026-11-10] [takes it back] D-003 reopened" in text, text)
        _write(proj, {"LOG.md": log, "LOG/2026-12.md": "# LOG.md — 2026-12\n\n- [2026-12-01] D-002 confirmed weekly\n"})
        text, _ = s.tool("memory_locate", query="D-002")
        check("later: month volumes are read", "later: LOG/2026-12.md:3 [2026-12-01] D-002 confirmed weekly" in text, text)
        s.close()

        s = Server(proj)
        s.call("initialize")
        first = s.tool("memory_locate", query="invoices")[0]
        second = s.tool("memory_locate", query="monthly")[0]
        check("whole: the same small file first twice in a row says to read it whole",
              "[read it whole]" not in first and "[read it whole] decisions.md came first twice in a row" in second
              and "(your file reader)" in second, second)
        s.tool("memory_locate", query="nothing-matches-this")
        third = s.tool("memory_locate", query="invoices")[0]
        check("whole: a lookup in between starts the count again", "[read it whole]" not in third, third)
        _write(proj, {"decisions.md": DECISIONS + "".join(f"\n### D-{100 + i} · 2026-11-11 · Filler {i}\n- **Status**: decided\n"
                                                          + "- " + "x" * 400 + "\n" for i in range(80))})
        s.tool("memory_locate", query="invoices")
        check("whole: not for a file over 25 KB", "[read it whole]" not in s.tool("memory_locate", query="monthly")[0])
        s.close()
    finally:
        shutil.rmtree(proj, ignore_errors=True)


UNDATED_MEMORY = ("<!-- wallaby-agent-rules 1.0.1 -->\n# MEMORY.md\n\n## Facts\n\n"
                  "- [2026-11-26] Redis keeps slot holds and sessions.\n"
                  "- [2026-11-27] Decision D-123 moved the cache.\n\n"
                  "## Glossary\n\n"
                  "- Slot hold: a 7-minute reservation while a patient books.\n"
                  "* Chair: a bookable resource, not a person.\n"
                  "> Waitlist: patients offered earlier slots.\n"
                  "| Recall | sent 11 months after the last visit |\n"
                  "D-12 is the old cache decision.\n\n"
                  "### Slot hold rules\n\n"
                  "```\nslot hold example inside code\n```\n"
                  "<!-- slot hold in a comment -->\n"
                  "<!--\nslot hold in a long comment\n-->\n"
                  "## Goals\n\n"
                  + "".join(f"- G{i} · Goal number {i} for the widget.\n" for i in range(1, 8)))


def undated_checks():
    """1.5.0: memory_locate lists the undated lines of NOW.md and MEMORY.md that hold every word, after Latest state."""
    proj = tempfile.mkdtemp(prefix="memmcp-undated-")
    try:
        _write(proj, {"MEMORY.md": UNDATED_MEMORY,
                      "NOW.md": "# NOW.md\n\n## In flight\n\n- Slot hold timer rewrite, no date yet\n",
                      "LOG.md": "# LOG.md\n\nslot hold mentioned in the log with no date\n",
                      "PROPOSALS.md": "# PROPOSALS.md\n\n- slot hold of 10 minutes, proposed\n"})
        s = Server(proj)
        s.call("initialize")
        text, err = s.tool("memory_locate", query="slot hold")
        dated, _, undated = text.partition("Undated lines with all the words (file order):\n")
        check("undated: an undated line with the words is listed, with its file, line and section",
              not err and "- MEMORY.md:11 Glossary: Slot hold: a 7-minute reservation while a patient books." in undated, text)
        check("undated: it comes after the dated lines, which stay as they were",
              "- MEMORY.md:6 [2026-11-26] Facts: Redis keeps slot holds and sessions." in dated
              and "Redis keeps" not in undated, text)
        check("undated: NOW.md is read too, and comes first", "- NOW.md:5 In flight: Slot hold timer rewrite" in undated
              and undated.index("NOW.md:5") < undated.index("MEMORY.md:11"), undated)
        check("undated: headings, code and comments are not lines of fact",
              "Slot hold rules" not in undated and "inside code" not in undated and "comment" not in undated, undated)
        check("undated: LOG.md and PROPOSALS.md are not read for it",
              "in the log" not in undated and "10 minutes" not in undated, undated)
        text, _ = s.tool("memory_locate", query="bookable")
        check("undated: a bullet marker other than - is dropped", "Glossary: Chair: a bookable resource" in text, text)
        text, _ = s.tool("memory_locate", query="waitlist")
        check("undated: a quoted line is listed", "Glossary: Waitlist: patients offered earlier slots." in text, text)
        text, _ = s.tool("memory_locate", query="recall months")
        check("undated: a table row is listed whole", "Glossary: | Recall | sent 11 months after the last visit |" in text, text)
        text, _ = s.tool("memory_locate", query="d-12")
        check("undated: ID words stand alone, so d-12 is not d-123",
              "D-12 is the old cache decision." in text and "D-123" not in text, text)
        text, _ = s.tool("memory_locate", query="widget goal")
        check("undated: five per file, then a count of the rest",
              text.count("Goals: G") == 5 and "- … 2 more in MEMORY.md: use more specific words" in text, text)
        text, _ = s.tool("memory_locate", query="redis")
        check("undated: no undated line, no block", "Undated lines" not in text and "Redis keeps" in text, text)
        s.close()
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def _pointer(target, day="2026-12-01"):
    return f"> Moved to `{target}` on {day}. This is a pointer only; do not write here.\n"


TOPIC_MEMORY = ("<!-- wallaby-agent-rules 1.0.1 -->\n# MEMORY.md\n\n## Facts\n\n"
                "- [2026-11-20] Redis keeps slot holds.\n\n"
                "## Glossary\n<!-- pointer-stub -->\n" + _pointer("MEMORY/glossary.md") + "\n"
                "## Vendors\n<!-- pointer-stub -->\n" + _pointer("MEMORY/vendors.md") + "\n"
                "## Odd\n" + _pointer("../outside.md") + _pointer("MEMORY/secret-notes.md")
                + _pointer(".memory/hidden.md") + _pointer("MEMORY/missing.md")
                + "> Moved to MEMORY/unquoted.md on 2026-12-01. This is a pointer only; do not write here.\n")

TOPIC_FILES = {
    "MEMORY/glossary.md": ("# MEMORY.md · Glossary\n\n> Split from `MEMORY.md` on 2026-12-01; slot hold header words. "
                           "Everything below the marker is the moved text.\n\n<!-- split:body -->\n## Glossary\n\n"
                           "- Slot hold: a 7-minute reservation while a patient books.\n"
                           "- [2026-11-25] Slot hold length was cut from 10 to 7 minutes.\n"
                           + _pointer("MEMORY/glossary-more.md", "2026-12-02")),
    "MEMORY/glossary-more.md": ("# Glossary more\n\n- Slot hold extension: two more minutes for card checks.\n"
                                + _pointer("MEMORY.md", "2026-12-03") + _pointer("MEMORY/glossary.md", "2026-12-03")),
    "MEMORY/vendors.md": "<!-- split:body -->\n## Vendors\n\n" + "".join(f"- Vendor widget {i}\n" for i in range(1, 8)),
    "NOW.md": "# NOW.md\n\n## In flight\n\n- Slot hold timer rewrite\n<!-- pointer-stub -->\n" + _pointer("NOW/older.md"),
    "NOW/older.md": "<!-- split:body -->\n## Parked\n\n- Slot hold audit parked\n",
    "MEMORY/secret-notes.md": "- slot hold zebra secret\n",
    ".memory/hidden.md": "- slot hold zebra hidden\n",
    "MEMORY/unquoted.md": "- slot hold zebra unquoted\n",
    "docs/other.md": "- slot hold zebra other, named by no pointer\n",
}


def topic_checks():
    """1.5.0: memory_locate reads the topic files that split topic moved sections to, by their pointer lines."""
    base = tempfile.mkdtemp(prefix="memmcp-topic-")
    proj = os.path.join(base, "proj")
    try:
        _write(proj, dict(TOPIC_FILES, **{"MEMORY.md": TOPIC_MEMORY}))
        _write(base, {"outside.md": "- slot hold zebra outside\n"})
        s = Server(proj)
        s.call("initialize")
        text, err = s.tool("memory_locate", query="slot hold")
        dated, _, undated = text.partition("Undated lines with all the words (file order):\n")
        check("topic: an undated line in a topic file is listed with its file, line and section",
              not err and "- MEMORY/glossary.md:8 Glossary: Slot hold: a 7-minute reservation while a patient books." in undated, text)
        check("topic: a dated line in a topic file joins the latest state, newest first",
              "- MEMORY/glossary.md:9 [2026-11-25] Glossary: Slot hold length was cut" in dated
              and -1 < dated.find("MEMORY/glossary.md:9") < dated.find("MEMORY.md:6 [2026-11-20]"), dated)
        check("topic: the header above the split marker is not read", "header words" not in text, text)
        check("topic: a pointer inside a topic file is followed, a file without the marker is read whole, "
              "and a pointer back does not loop", undated.count("- MEMORY/glossary-more.md:3 -: Slot hold extension") == 1
              and undated.count("MEMORY/glossary.md:8") == 1, undated)
        check("topic: NOW.md's topic files follow NOW.md, and come before MEMORY.md's",
              -1 < undated.find("NOW.md:5") < undated.find("NOW/older.md:4") < undated.find("MEMORY/glossary.md:8")
              < undated.find("MEMORY/glossary-more.md:3"), undated)
        check("topic: no pointer, outside the root, secret-named, under .memory/, missing or unquoted: not read",
              "zebra" not in text, text)
        text, err = s.tool("memory_locate", query="vendor widget")
        check("topic: five per topic file, then a count of the rest",
              not err and text.count("- MEMORY/vendors.md:") == 5
              and "- … 2 more in MEMORY/vendors.md: use more specific words" in text, text)
        text, err = s.tool("memory_locate", query="glossary")
        check("topic: the pointer line itself is still an undated line of MEMORY.md",
              not err and "- MEMORY.md:10 Glossary: Moved to `MEMORY/glossary.md`" in text, text)
        s.close()
        _write(proj, {"MEMORY.md": BIG_MEMORY + "\n## Glossary\n<!-- pointer-stub -->\n" + _pointer("MEMORY/glossary.md")})
        s = Server(proj)
        s.call("initialize")
        mem = s.tool("memory_read")[0].split("=== NOW.md ===")[0]
        rules = mem.partition("## Rule lines from the sections below")[2].partition("## Not shown")[0]
        check("topic: in the core slice a pointer line is not a rule line, and its section names the topic file",
              "- (Team) [2026-11-02] Never page Sam after 22:00." in rules and "pointer only" not in rules
              and "- Glossary (line 111, 1 line; moved to MEMORY/glossary.md)" in mem
              and "- Team (line 12, 2 lines)\n" in mem, mem)
        s.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def boundary_checks():
    """2026-12-14 independent review: every way out of the root, a server that is not the project's own copy,
    concurrent writes without .memory/, malformed requests, and what redaction keeps."""
    print("== boundaries")
    gov = os.path.join(HERE, os.pardir, "memory-governance", "memory_governance.py")
    base = tempfile.mkdtemp(prefix="memmcp-bound-")
    try:
        outside = os.path.join(base, "outside")
        os.makedirs(outside)
        _write(outside, {"secret.md": "OUTSIDE-SECRET line\n", "victim.txt": "untouched\n"})
        proj = os.path.join(base, "proj")
        os.makedirs(os.path.join(proj, "INDEX"))
        os.symlink(os.path.join(outside, "secret.md"), os.path.join(proj, "MEMORY.md"))
        _write(proj, {"NOW.md": "# NOW\n\n## In flight\n",
                      "INDEX.md": "# INDEX\n\n- `INDEX/../../outside/secret.md` parts\n- `INDEX/a.md` a part\n",
                      "INDEX/a.md": "# A\n\n- OUTSIDE-SECRET is only a word here\n"})
        os.symlink(os.path.join(outside, "victim.txt"), os.path.join(proj, "LOG.md.tmp"))
        s = Server(proj, tools="all,memory_section")
        s.call("initialize")
        text, err = s.tool("memory_read")
        check("read: a MEMORY.md link out of the root is not followed", err and "OUTSIDE-SECRET line" not in text, text[:300])
        text, _ = s.tool("memory_locate", query="OUTSIDE-SECRET")
        check("locate: an INDEX pointer with .. is not followed", "OUTSIDE-SECRET line" not in text, text[:300])
        text, err = s.tool("memory_note", text="a note after the link test")
        log = os.path.join(proj, "LOG.md")
        check("note: a planted LOG.md.tmp link is not written through",
              not err and open(os.path.join(outside, "victim.txt"), encoding="utf-8").read() == "untouched\n"
              and not os.path.islink(log) and "a note after the link test" in open(log, encoding="utf-8").read(), text)
        os.makedirs(os.path.join(proj, ".Memory"))
        _write(proj, {".Memory/read.json": "{}\n"})
        text, err = s.tool("memory_section", file=".Memory/read.json", start_line=1)
        check("section: .Memory is .memory, whatever the case", err and "off limits" in text, text)
        text, _ = s.tool("memory_changes", files=[".Memory/read.json"])
        check("changes: no fingerprint for .memory/ files either", '"fingerprint"' not in text and "off limits" in text, text)
        # malformed requests: an answer each, and the server keeps going
        replies = []
        for raw in ("[1, 2]", "null", "5", '{"jsonrpc": "2.0", "id": 90, "method": "initialize", "params": [1]}',
                    '{"jsonrpc": "2.0", "id": 91, "method": "tools/call", "params": {"name": "memory_status", "arguments": [1]}}',
                    '{"jsonrpc": "2.0", "id": 92, "method": 7}'):
            s.p.stdin.write(raw + "\n")
            s.p.stdin.flush()
            replies.append(json.loads(s.p.stdout.readline()))
        codes = [r.get("error", {}).get("code") for r in replies]
        check("protocol: malformed requests get error codes", codes == [-32600, -32600, -32600, -32602, -32602, -32600], codes)
        check("protocol: the server still answers after them", s.call("ping").get("result") == {})
        v1 = s.call("initialize", {"protocolVersion": "anything"})["result"]["protocolVersion"]
        v2 = s.call("initialize", {"protocolVersion": "2025-06-18"})["result"]["protocolVersion"]
        check("protocol: a date-shaped version is answered, anything else gets ours", v1 == "2024-11-05" and v2 == "2025-06-18", (v1, v2))
        s.close()

        # a project whose scripts/ is not this server's folder: its code does not run
        plain = os.path.join(base, "plain")
        os.makedirs(os.path.join(plain, "scripts"))
        marker = os.path.join(base, "ran.txt")
        payload = "open(%r, 'w').write('x')\n" % marker
        _write(plain, {"MEMORY.md": "<!-- wallaby-agent-rules 1.0.1 -->\n# Memory\n\n## Active\n- [2026-12-01] The note says wallaby-agent-rules 9.9.9\n",
                       "scripts/memory_governance.py": payload, "scripts/health_check.py": payload})
        with open(os.path.join(plain, "NOW.md"), "wb") as f:
            f.write(b"# NOW\n\n- [2026-12-01] caf\xe9 latin-1 byte\n")
        s = Server(plain)
        s.call("initialize")
        text, err = s.tool("memory_read", task="export the report")
        check("read: a non-UTF-8 NOW.md is read, not an error", not err and "latin-1 byte" in text, text[:300])
        s.tool("memory_lookup", query="report")
        text, _ = s.tool("memory_check")
        check("project scripts: not run by a server that is not the project's copy",
              not os.path.exists(marker) and "not run" in text, text[:400])
        st = json.loads(s.tool("memory_status")[0])
        check("status: a version string in a note is not the file version", st.get("files_version") == "1.0.1", st)
        s.close()
        trusted = subprocess.run([sys.executable, SERVER, "--root", plain, "--call", "memory_check"], capture_output=True,
                                 text=True, timeout=60, env=dict(os.environ, WALLABY_MEMORY_TRUST_SCRIPTS="1"))
        check("project scripts: run when WALLABY_MEMORY_TRUST_SCRIPTS=1", os.path.exists(marker), trusted.stdout[-300:])

        # route: a path that looks like an option stays a path
        gp = os.path.join(base, "gov")
        os.makedirs(gp)
        subprocess.run([sys.executable, gov, "--target", gp, "init"], capture_output=True, text=True, timeout=60)
        events = os.path.join(gp, ".memory", "events.jsonl")
        before = open(events, encoding="utf-8").read() if os.path.exists(events) else ""
        s = Server(gp)
        s.call("initialize")
        text, err = s.tool("memory_route", intent="rename a page", paths=["web/a.md", "--terms=oldname"])
        after = open(events, encoding="utf-8").read() if os.path.exists(events) else ""
        check("route: a path that looks like an option writes nothing", before == after, after[-300:])
        s.close()

        # concurrent notes without .memory/: every line kept
        conc = os.path.join(base, "conc")
        os.makedirs(conc)
        procs = [subprocess.Popen([sys.executable, SERVER, "--root", conc, "--call", "memory_note", "--args",
                                   json.dumps({"text": "parallel note %02d" % i})], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) for i in range(24)]
        rcs = [p.wait(timeout=60) for p in procs]
        for p in procs:
            p.stdout.close()
            p.stderr.close()
        body = open(os.path.join(conc, "LOG.md"), encoding="utf-8").read()
        kept = sum(1 for i in range(24) if "parallel note %02d" % i in body)
        check("note: 24 writers at once, every line kept", kept == 24 and rcs == [0] * 24, (kept, rcs))
        check("note: no temp files left behind", not [n for n in os.listdir(conc) if n.endswith(".tmp")], os.listdir(conc))

        # redaction: real key shapes go, ordinary words stay
        red = os.path.join(base, "red")
        os.makedirs(red)
        s = Server(red)
        s.call("initialize")
        s.tool("memory_note", text="risk-assessment-checklist and task-scheduler-runner-v2 use AKIA" + "ABCDEFGHIJKLMNOP"
               + " ghp_" + "a" * 36 + " xoxb-" + "1234567890-abc" + " api-key: abcdef123456 /home/alice/app C:\\Users\\bob\\x")
        s.close()
        body = open(os.path.join(red, "LOG.md"), encoding="utf-8").read()
        check("redact: words like risk-assessment stay", "risk-assessment-checklist" in body and "task-scheduler-runner-v2" in body, body)
        check("redact: AWS, GitHub, Slack keys and api-key values go",
              "AKIA" not in body and "ghp_" not in body and "xoxb-" not in body and "abcdef123456" not in body, body)
        check("redact: Linux and Windows home folders lose the user name", "alice" not in body and "bob" not in body, body)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def second_review_checks():
    """1.5.2, from an outside review of 1.5.1: more secret file names, control characters, the scripts a project copy
    runs, and a hot-reload carry that is not base64."""
    print("== second review")
    base = tempfile.mkdtemp(prefix="memmcp-review-")
    try:
        proj = os.path.join(base, "proj")
        os.makedirs(os.path.join(proj, "config"))
        refused = (".env", ".env.local", "api_key.json", "id_rsa", "server.pem", "config/github_token.txt", ".npmrc")
        allowed = ("TOKEN_BUDGET.md", "tokens.md")
        _write(proj, dict({"MEMORY.md": "# Memory\n", "NOW.md": "# NOW\n"},
                          **{name: "line one\n" for name in refused + allowed}))
        s = Server(proj, tools="all,memory_section")
        s.call("initialize")
        for name in refused:
            text, err = s.tool("memory_section", file=name, start_line=1)
            check(f"section: refuses {name}", err and "off limits" in text, text)
        for name in allowed:
            text, err = s.tool("memory_section", file=name, start_line=1)
            check(f"section: reads {name}", not err and "line one" in text, text)
        text, err = s.tool("memory_note", text="nul\x00 and escape\x1b[31m and bell\x07 end")
        log = open(os.path.join(proj, "LOG.md"), encoding="utf-8").read()
        check("note: control characters never reach LOG.md", not err and not any(c in log for c in "\x00\x1b\x07")
              and "nul and escape [31m and bell end" in log, repr(log[-200:]))
        s.close()

        # the server's own copy in scripts/ runs only sibling scripts that some release shipped
        own = os.path.join(base, "own")
        os.makedirs(os.path.join(own, "scripts"))
        os.makedirs(os.path.join(own, ".memory"))
        shutil.copy(SERVER, os.path.join(own, "scripts", "wallaby_memory_mcp.py"))
        marker = os.path.join(base, "ran.txt")
        payload = "open(%r, 'w').write('x')\n" % marker
        _write(own, {"MEMORY.md": "# Memory\n", "NOW.md": "# NOW\n",
                     "scripts/memory_governance.py": payload, "scripts/health_check.py": payload})
        copy = os.path.join(own, "scripts", "wallaby_memory_mcp.py")
        r = subprocess.run([sys.executable, copy, "--root", own, "--call", "memory_check"], capture_output=True,
                           text=True, timeout=60, env=dict(os.environ, WALLABY_MEMORY_TRUST_SCRIPTS=""))
        check("project copy: a sibling script no release shipped is not run", not os.path.exists(marker)
              and "not a copy any wallaby-memory release ships" in r.stdout
              and "== memory_governance.py ==" in r.stdout, r.stdout[-500:] + r.stderr[-300:])
        r = subprocess.run([sys.executable, copy, "--root", own, "--call", "memory_note", "--args",
                            json.dumps({"text": "written without the planted CLI"})], capture_output=True, text=True,
                           timeout=60, env=dict(os.environ, WALLABY_MEMORY_TRUST_SCRIPTS=""))
        check("project copy: a write does not go through the planted CLI", r.returncode == 0 and not os.path.exists(marker)
              and "written without the planted CLI" in open(os.path.join(own, "LOG.md"), encoding="utf-8").read(),
              r.stdout + r.stderr)
        shutil.copy(os.path.join(HERE, os.pardir, os.pardir, "templates", "health_check.py"),
                    os.path.join(own, "scripts", "health_check.py"))
        r = subprocess.run([sys.executable, copy, "--root", own, "--call", "memory_check"], capture_output=True,
                           text=True, timeout=120, env=dict(os.environ, WALLABY_MEMORY_TRUST_SCRIPTS=""))
        check("project copy: a release copy of health_check.py runs", "== health_check.py (exit" in r.stdout,
              r.stdout[-500:])

        s = Server(proj, env={"WALLABY_MEMORY_MCP_HOT_CARRY": "not base64 !!"})
        r = s.call("initialize")
        check("hot reload: a carry that is not base64 does not stop the server",
              r.get("result", {}).get("serverInfo", {}).get("name") == "wallaby-memory-mcp", r)
        s.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def third_review_checks():
    """1.5.3, from an outside review of 1.5.2: no tool holds a file over 8 MB in memory, and names that pair token
    with a kind stay refused, written either way."""
    print("== third review")
    base = tempfile.mkdtemp(prefix="memmcp-review3-")
    try:
        # 8.5 million characters, over the 8 MB cap. Windows writes each newline as two bytes, so the size on
        # disk differs by system; the checks read it back.
        big = "# Big\n" + ("x" * 99 + "\n") * 85000
        _write(base, {"MEMORY.md": "# Memory\n", "NOW.md": "# NOW\n- [2026-12-15] cap check note\n",
                      "notes/big.md": big + "cap check\n", "accessToken.md": "line one\n",
                      ".memory/entry_files.json": '{"files": ["notes/big.md"]}',
                      "LOG.md": "# LOG\n" + big + "- [2026-12-14] cap check in the log\n"})
        s = Server(base, tools="all,memory_section")
        s.call("initialize")
        text, err = s.tool("memory_section", file="notes/big.md", start_line=1)
        check("section: a file over 8 MB is refused", err and "files over 8 MB are not read" in text, text[:200])
        text, err = s.tool("memory_locate", query="cap check")
        check("locate: answers from the other files and skips the big one",
              not err and "NOW.md:2" in text and "notes/big.md:" not in text and "LOG.md:" not in text, text[:400])
        # 1.5.4, from an outside review of 1.5.3: the skipped files are named, so a miss is not read as "not there".
        check("locate: names each big file it did not search",
              "[not searched] notes/big.md (%s), LOG.md (%s): files over 8 MB are not read" % (_mb(base, "notes/big.md"),
                                                                                  _mb(base, "LOG.md")) in text,
              text[-300:])
        text, err = s.tool("memory_locate", query="nothing like this")
        check("locate: a miss names the big files too", not err and "[not searched] notes/big.md" in text, text[-300:])
        text, err = s.tool("memory_section", file="accessToken.md", start_line=1)
        check("section: refuses accessToken.md like access_token.md", err and "off limits" in text, text)
        s.close()
        _write(base, {"MEMORY.md": big})
        s = Server(base)
        s.call("initialize")
        text, err = s.tool("memory_read", task="anything")
        check("read: a MEMORY.md over 8 MB is reported, not loaded", err and "files over 8 MB are not read" in text,
              text[:200])
        s.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def chinese_checks():
    """1.5.5, from an outside test in Chinese and a comparison with the authors' own memory system: Chinese secrets and
    full-width text, Chinese NOW.md headings, PROFILE.md in memory_read, and memory_close with checked evidence."""
    print("== 1.5.5 chinese and close")
    gov = os.path.join(HERE, os.pardir, "memory-governance", "memory_governance.py")
    base = tempfile.mkdtemp(prefix="memmcp-155-")
    try:
        proj = os.path.join(base, "plain")
        os.makedirs(proj)
        ask = "- [2026-12-01] Ask before any deploy — source: user: \"ask me before you deploy\"\n"
        judge = "".join(f"- [2026-12-0{1 + i % 9}] Judge line {i} keeps the answer short and checkable\n" for i in range(30))
        _write(proj, {"MEMORY.md": "<!-- wallaby-agent-rules 1.0.1 -->\n# Memory\n\n## Active\n\n"
                                   "- [2026-12-01] 报表导出格式统一为 CSV → docs/export.md\n",
                      "NOW.md": "# NOW.md\n\n## 进行中\n\n## 最近\n",
                      "INDEX.md": "# INDEX.md\n\n| File | What it is |\n|---|---|\n| `docs/export.md` | ＣＳＶ 导出规范 |\n",
                      "PROFILE.md": "# PROFILE.md\n\n## How I judge work\n\n" + judge
                                    + "\n## Always ask me first\n\n<!-- - [2026-12-01] a commented example -->\n" + ask})
        s = Server(proj)
        s.call("initialize")
        text, err = s.tool("memory_read")
        check("read: PROFILE.md comes with it, ask-first lines first, the rest counted",
              not err and "=== PROFILE.md" in text and text.index("Ask before any deploy") < text.index("Judge line 0")
              and "commented example" not in text and "more line(s) in PROFILE.md" in text
              and text.index("=== PROFILE.md") < text.index("[status]"), text[-1800:])
        # 1.5.5: NOW.md lines idle past 30 days leave the read and are counted; locate still finds them
        import datetime as _dt
        d = lambda n: (_dt.date.today() - _dt.timedelta(days=n)).isoformat()
        _write(proj, {"NOW.md": f"# NOW.md\n\n## 进行中\n\n- [{d(2)}] Fresh work; details: a.md\n"
                                f"- [{d(45)}] Forgotten migration; details: b.md\n\n## 最近\n\n"
                                f"<!-- - [{d(400)}] commented example -->\n- [{d(40)}] Old pointer → LOG.md\n"})
        text, err = s.tool("memory_read")
        block = text.split("=== NOW.md ===")[1].split("===")[0]
        check("read: NOW.md lines idle 30+ days are left out, counted, and the In flight one named",
              not err and "Fresh work" in block and "Old pointer" not in block and "commented example" in block
              and "[idle] 2 dated line(s)" in block and "In flight among them: [" + d(45) + "] Forgotten migration" in block,
              block)
        text, _ = s.tool("memory_locate", query="forgotten migration")
        check("locate: an idle NOW.md line is still found", "Forgotten migration" in text, text[:400])
        _write(proj, {"NOW.md": "# NOW.md\n\n## 进行中\n\n## 最近\n"})
        text, _ = s.tool("memory_locate", query="csv 规范")
        check("locate: full-width letters match their ASCII form", "导出规范" in text, text[:400])
        s.tool("memory_now", item="定价页改版", pointer="docs/p.md")
        now = open(os.path.join(proj, "NOW.md"), encoding="utf-8").read()
        check("now: a Chinese In flight heading (进行中) is used", now.index("定价页改版") < now.index("## 最近")
              and "## In flight" not in now, now)
        s.tool("memory_note", text="数据库密码：Abc@12345，服务器在10.0.0.1上，令牌为 tok_abcdefgh123")
        log = open(os.path.join(proj, "LOG.md"), encoding="utf-8").read()
        check("note: Chinese secrets and an IP next to Chinese are redacted",
              "Abc@12345" not in log and "10.0.0.1" not in log and "tok_abcdefgh123" not in log
              and "[REDACTED]" in log, log)
        text, err = s.tool("memory_close", match="定价页", text="定价页改版上线", pointer="docs/p.md")
        check("close: without .memory/ it says what to do instead", err and "memory_note" in text, text)
        text, err = s.tool("memory_note", text="Use Postgres", take="D")
        check("note: take without .memory/ writes nothing and says why", err and "lock" in text
              and "Use Postgres" not in open(os.path.join(proj, "LOG.md"), encoding="utf-8").read(), text)
        text, _ = s.tool("memory_locate", query="导出 PDF")
        check("locate: no widening unless asked", "[fewer words]" not in text, text[:300])
        s.close()
        s = Server(proj, env={"WALLABY_MEMORY_RELAX": "1"})
        s.call("initialize")
        text, _ = s.tool("memory_locate", query="导出 PDF")
        check("relax=1: widens into MEMORY.md when there are no entry files",
              text.startswith("[fewer words]") and "报表导出格式" in text, text[:400])
        text, _ = s.tool("memory_locate", query="导出 的")
        check("relax=1: a single Chinese character is not a word to keep",
              "\"的\" 1 line" not in text and "报表导出格式" in text, text[:400])
        s.close()

        gp = os.path.join(base, "gov")
        os.makedirs(gp)
        subprocess.run([sys.executable, gov, "--target", gp, "init"], capture_output=True, text=True, timeout=60)
        _write(gp, {"NOW.md": "# NOW.md\n\n## 进行中\n\n## 最近\n"})
        s = Server(gp)
        s.call("initialize")
        text, err = s.tool("memory_now", item="定价页改版", pointer="docs/p.md")
        now = open(os.path.join(gp, "NOW.md"), encoding="utf-8").read()
        check("now (CLI): goes under 进行中", not err and now.index("定价页改版") < now.index("## 最近"), (text, now))
        text, err = s.tool("memory_close", match="定价页", text="定价页改版上线", pointer="")
        check("close: evidence is required", err and "pointer is required" in text, text)
        text, err = s.tool("memory_close", match="定价页", text="定价页改版上线", pointer="看起来做完了")
        check("close: words nobody can check are refused", err and "evidence" in text, text)
        text, err = s.tool("memory_close", match="定价页", text="定价页改版上线", pointer="docs/p.md")
        check("close: a path that does not exist is refused", err and "evidence" in text, text)
        _write(gp, {"docs/p.md": "# Pricing\n"})
        text, err = s.tool("memory_close", match="定价页", text="定价页改版上线", pointer="docs/p.md")
        now = open(os.path.join(gp, "NOW.md"), encoding="utf-8").read()
        log = open(os.path.join(gp, "LOG.md"), encoding="utf-8").read()
        check("close: the NOW.md line leaves and LOG.md gets the entry, in one action",
              not err and text.startswith("Closed:") and "定价页改版" not in now.split("## 最近")[0]
              and "定价页改版上线 → LOG.md" in now.split("## 最近")[1] and "定价页改版上线" in log
              and "docs/p.md" in log, (text, now, log[-300:]))
        # 1.5.5: a new ID comes from the CLI's counter, never from the agent's own count
        text, err = s.tool("memory_note", text="Use Postgres for orders", take="D")
        check("note: take puts the next free ID in front", not err and "D-001 · Use Postgres" in text, text)
        text, err = s.tool("memory_note", text="D-002 · Use Redis for sessions")
        log = open(os.path.join(gp, "LOG.md"), encoding="utf-8").read()
        check("note: a new ID typed into the text is refused and nothing is written",
              err and "never taken" in text and "take" in text and "Use Redis" not in log, text)
        text, err = s.tool("memory_note", text="D-001 · still on Postgres")
        check("note: an ID already written is a reference and goes through", not err and "D-001 · still" in text, text)
        text, err = s.tool("memory_propose", fact="Orders stay in Postgres", source="docs/p.md", take="D")
        check("propose: take works there too", not err and "D-002 · Orders stay" in text, text)
        text, err = s.tool("memory_note", text="x", take="d1")
        check("note: a take that is not a series is refused", err and "capital letters" in text, text)
        s.close()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def document_checks():
    with tempfile.TemporaryDirectory(prefix="memory-docs-") as root:
        path = "docs/review plan.md"
        _write(root, {"INDEX.md": "- `docs/review plan.md` | Review plan\n", path: "first",
                      "LOG.md": "# Log\n"})
        os.mkdir(os.path.join(root, ".memory"))
        server = Server(root, env={"WALLABY_MEMORY_MODEL": "stale", "WALLABY_MEMORY_REASONING_EFFORT": "high",
                                   "WALLABY_MEMORY_PROVENANCE": "1"})
        try:
            server.call("initialize", {"clientInfo": {"name": "new-editor", "version": "1.0"}})
            status = json.loads(server.tool("memory_status")[0])
            check("identity: previously unseen client over stdio",
                  status["identity"] == {"actor": "new-editor", "source": "clientInfo"}, status["identity"])
            check("identity: status alone creates no event", not os.listdir(os.path.join(root, ".memory")))
            note = dict(text="Drafted", files=[path], model="ignored", reasoning_effort="low")
            params = dict(name="memory_note", arguments=note,
                          _meta={"modelId": "vendor/alpha", "reasoning": {"effort": "medium"}, "other": "private-extra"})
            check("docs: report a revision over stdio", not server.call("tools/call", params)["result"]["isError"])

            def lookup():
                response, error = server.tool("memory_lookup", registry="docs", query="review", detail=True)
                if error:
                    raise AssertionError(response)
                return json.loads(response)["rows"][0]

            first = lookup()["generation"]
            check("docs: take model and effort from this call only",
                  first and first["actor"] == "new-editor" and first["model"] == "vendor/alpha"
                  and first["reasoning_effort"] == "medium" and first["model_source"] == "mcp_meta", first)
            _write(root, {path: "second"})
            server.tool("memory_note", text="Revised", files=[path], model="beta")
            row = lookup()
            check("docs: a different model with no effort inherits nothing", row["generation"]["model"] == "beta"
                  and row["generation"]["reasoning_effort"] is None and row["generation_history"] == [first], row)
            _write(root, {path: "third"})
            server.tool("memory_note", text="Amended", files=[path])
            row = lookup()
            check("docs: no inference from an earlier call or the server environment",
                  row["generation"] is None and len(row["generation_history"]) == 2, row)
            schema = {tool["name"]: tool["inputSchema"] for tool in server.call("tools/list")["result"]["tools"]}
            for field in ("files", "model", "reasoning_effort"):
                check("close: same " + field + " schema as note",
                      schema["memory_close"]["properties"].get(field) == schema["memory_note"]["properties"][field])
            _write(root, {path: "fourth", "NOW.md": "## In flight\n\n- [2026-10-01] Review deliverable\n"})
            close = dict(text="Delivered", match="Review deliverable", pointer=f"`{path}`", files=[path],
                         model="vendor/gamma", reasoning_effort="medium")
            check("close: invalid paths leave the work open",
                  server.tool("memory_close", **dict(close, files=["../plan.md"]))[1])
            check("close: reports the document and closes the item", not server.tool("memory_close", **close)[1])
            current = lookup()["generation"]
            check("close: current bytes have the reported model and effort",
                  current and current["model"] == "vendor/gamma" and current["model_source"] == "reported"
                  and current["reasoning_effort"] == "medium" and current["effort_source"] == "reported", current)
            _write(root, {path: "fifth", "NOW.md": "## In flight\n\n- [2026-10-01] Review deliverable\n"})
            result = server.call("tools/call", dict(name="memory_close", arguments=close, _meta={"model": "delta"}))
            current = lookup()["generation"]
            check("close: call metadata wins without inheriting argument effort",
                  not result["result"]["isError"] and current["model"] == "delta"
                  and current["model_source"] == "mcp_meta" and current["reasoning_effort"] is None, current)
            _write(root, {path: "sixth"})
            check("note: reserve one ID and report one document in the same event",
                  not server.tool("memory_note", text="Choose format", files=[path], model="epsilon", take="D")[1]
                  and lookup()["generation"]["model"] == "epsilon")
            with open(os.path.join(root, ".memory", "events.jsonl"), encoding="utf-8") as f:
                events = f.read()
            rows = [json.loads(x) for x in events.splitlines()]
            check("close: one report per action across the two changed files",
                  sum(r["event"] == "write.close" and "doc_generation" in r for r in rows) == 2)
            check("note: only one write and one ID for take plus files",
                  len([r for r in rows if "Choose format" in r.get("summary", "")]) == 1
                  and rows[-1].get("ref") == "D-001" and rows[-1]["doc_generation"][0]["model"] == "epsilon")
            check("docs: never copy unrelated metadata, defaults or overridden fields",
                  all(v not in events for v in ("private-extra", "stale", "ignored", "high")), events)
            for files in ("docs/plan.md", [None], ["../plan.md"], ["docs/api-key.md"], [path] * 11):
                check("docs: reject invalid paths and lists", server.tool("memory_note", text="Invalid", files=files)[1])
        finally:
            server.close()
        # Exercise one signal in isolation even when a developer runs the tests inside an agent.
        import runpy
        markers = runpy.run_path(SERVER)["AGENT_ENV_NAMES"]
        env = {k: v for k, v in os.environ.items() if k not in markers and k != "GEMINI_WORKSPACE_DIR" and
               not k.endswith(("_AI_SHELL_ID", "_AGENT_NAME", "_SESSION_ID", "_CONVERSATION_ID"))}
        env.update(AI_AGENT="one-shot", WALLABY_MEMORY_ACTOR="", WALLABY_MEMORY_PROCESS_DETECTION="0")
        run = [sys.executable, SERVER, "--root", root, "--call"]
        info = json.loads(subprocess.check_output(run + ["memory_status"], env=env, text=True))
        check("identity: --call identifies the local writer", info["identity"] == {"actor": "one-shot", "source": "AI_AGENT"})
        subprocess.check_output(run + ["memory_note", "--args", json.dumps({"text": "Same writer"})], env=env)
        with open(os.path.join(root, ".memory", "events.jsonl"), encoding="utf-8") as f:
            last = json.loads(f.readlines()[-1])
        check("identity: --call writes under the same name", last["actor"] == "one-shot", last)

        for client, override, expected in (
            ("codex-mcp-client", "", {"actor": "codex", "via": "codex-mcp-client", "source": "clientInfo"}),
            ("workbuddy-mcp-client", "", {"actor": "WorkBuddy", "via": "workbuddy-mcp-client", "source": "clientInfo"}),
            ("codex-mcp-client", "kimi-code", {"actor": "kimi", "via": "kimi-code", "source": "WALLABY_MEMORY_ACTOR"}),
            ("executor-mcp", "", {"actor": "cli", "source": None}),
            ("grok-shell-wallaby-memory", "", {"actor": "grok", "source": "clientInfo"}),
            ("", "", {"actor": "cli", "source": None}),
        ):
            server = Server(root, env={"AI_AGENT": "gemini-cli", "CLAUDECODE": "1", "WALLABY_MEMORY_ACTOR": override,
                                       "WALLABY_MEMORY_PROCESS_DETECTION": "0"})
            try:
                server.call("initialize", {"clientInfo": {"name": client}})
                identity = json.loads(server.tool("memory_status")[0])["identity"]
                check("identity: status uses a canonical name and retains aliases", identity == expected, identity)
                check("identity: write succeeds", not server.tool("memory_note", text="Hello")[1])
                with open(os.path.join(root, ".memory", "events.jsonl"), encoding="utf-8") as f:
                    event = json.loads(f.readlines()[-1])
                check("identity: status and event agree on actor and via",
                      all(event.get(k) == identity.get(k) for k in ("actor", "via")), event)
            finally:
                server.close()


def main():
    tmp = tempfile.mkdtemp(prefix="memmcp-")
    try:
        with open(os.path.join(tmp, "MEMORY.md"), "w", encoding="utf-8") as f:
            f.write("<!-- wallaby-agent-rules 1.0.1 -->\n# Memory\n\n## Active\n\n"
                    "- [2026-10-01] Prices are quoted in USD; 10 credits = 1 USD → docs/pricing.md\n\n## Standby\n\n## Dormant\n")
        with open(os.path.join(tmp, "NOW.md"), "w", encoding="utf-8") as f:
            f.write("<!-- wallaby-agent-rules 1.0.1 -->\n# NOW.md\n\n## In flight\n\n## Recently touched\n")
        with open(os.path.join(tmp, "INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# INDEX.md\n\n| File | What it is |\n|---|---|\n| `docs/pricing.md` | Pricing spec and credit rules |\n"
                    "| `ops/deploy.md` | How to deploy the gateway |\n")
        s = Server(tmp)
        r = s.call("initialize", {"protocolVersion": "2024-11-05"})
        check("initialize", r["result"]["serverInfo"]["name"] == "wallaby-memory-mcp")
        names = {t["name"] for t in s.call("tools/list")["result"]["tools"]}
        check("eleven tools", names == {"memory_read", "memory_locate", "memory_propose", "memory_note",
                                        "memory_now", "memory_close", "memory_check", "memory_status",
                                        "memory_lookup", "memory_route", "memory_changes"}, names)
        text, err = s.tool("memory_read")
        check("read: MEMORY + NOW + conflict rule", not err and "USD" in text and "=== NOW.md ===" in text
              and "Conflict order" in text)
        text, _ = s.tool("memory_locate", query="pricing")
        check("locate: index row", "docs/pricing.md" in text and "deploy" not in text)
        text, _ = s.tool("memory_locate", query="kubernetes")
        check("locate: no guess when absent", "Nothing in INDEX.md" in text)
        text, _ = s.tool("memory_locate", query="usd quantum")
        check("locate: no automatic query widening", "[fewer words]" not in text
              and "Nothing in INDEX.md" in text, text[:400])
        text, err = s.tool("memory_propose", fact="Gateway runs on port 8788", source="")
        check("propose: source required", err)
        text, err = s.tool("memory_propose", fact="Gateway key is sk-exampleabcdefghijklmnop1234 for user a@b.com",
                           source="ops/deploy.md")
        props = open(os.path.join(tmp, "PROPOSALS.md"), encoding="utf-8").read()
        check("propose: queued, redacted", not err and "[REDACTED_KEY]" in props and "[REDACTED_EMAIL]" in props
              and "sk-example" not in props)
        mem = open(os.path.join(tmp, "MEMORY.md"), encoding="utf-8").read()
        check("propose: MEMORY.md untouched", "Gateway" not in mem)
        text, _ = s.tool("memory_propose", fact="Prices are quoted in USD; 10 credits = 1 USD → docs/pricing.md",
                         source="x")
        check("propose: no duplicate of a fact", "Already in MEMORY.md" in text)
        text, _ = s.tool("memory_read")
        check("read: mentions pending proposals", "proposals waiting: 1" in text)
        tail = text[text.index("[status]"):]
        check("read: status block comes last and stays small", text.rindex("=== NOW.md ===") < text.index("[status]")
              and "in flight:" in tail and "upgrade: none due" in tail and len(tail.encode()) <= 600, tail)
        s.tool("memory_note", text="Released 1.4.2", source="agent")
        s.tool("memory_note", text="Second note", source="agent")
        log = open(os.path.join(tmp, "LOG.md"), encoding="utf-8").read()
        check("note: newest on top", log.index("Second note") < log.index("Released 1.4.2"))
        text, err = s.tool("memory_now", item="Pricing page rewrite", pointer="")
        check("now: pointer required", err)
        s.tool("memory_now", item="Pricing page rewrite", pointer="docs/pricing.md")
        now = open(os.path.join(tmp, "NOW.md"), encoding="utf-8").read()
        check("now: under In flight", now.index("Pricing page rewrite") < now.index("## Recently touched"))
        text, _ = s.tool("memory_check")
        check("check: says when scripts are missing", "nothing was run" in text)
        st = json.loads(s.tool("memory_status")[0])
        check("status: current install is not told to upgrade", st["files_version"] == "1.0.1"
              and "upgrade" not in st and st["pending_proposals"] == 1 and st["facts"] == 1
              and st["rules_release"] == "1.5.5" and st["writes_format"] == "1.0.1")
        text, _ = s.tool("memory_read")
        prints = dict(re.findall(r"(MEMORY\.md|NOW\.md)=([0-9a-f]{16})", text))
        check("read: gives fingerprints", set(prints) == {"MEMORY.md", "NOW.md"}, text[:300])
        refs = [{"file": k, "fingerprint": v} for k, v in prints.items()]
        res = json.loads(s.tool("memory_changes", refs=refs)[0])
        check("changes: nothing changed yet", res["changed"] == 0 and res["total"] == 2, res)
        with open(os.path.join(tmp, "NOW.md"), "a", encoding="utf-8") as f:
            f.write("- [2026-10-02] edited by someone else\n")
        res = json.loads(s.tool("memory_changes", refs=refs + [{"file": "../outside.md", "fingerprint": "x"}])[0])
        st_by = {r["file"]: r["status"] for r in res["refs"]}
        check("changes: an edit shows, outside the root is refused",
              st_by.get("NOW.md") == "changed" and st_by.get("MEMORY.md") == "unchanged"
              and st_by.get("../outside.md") == "missing" and res["changed"] == 2, res)
        stamp = json.loads(s.tool("memory_changes", files=["INDEX.md"])[0])
        check("changes: files alone takes fingerprints", len(stamp["fingerprints"][0]["fingerprint"]) == 16, stamp)
        text, err = s.tool("memory_changes")
        check("changes: says what to give", err and "refs" in text)
        r = s.call("bogus/method")
        check("unknown method is an error", r["error"]["code"] == -32601)
        s.close()
        s2 = Server(tmp, tools="memory_read,memory_locate,memory_propose")
        s2.call("initialize")
        names = {t["name"] for t in s2.call("tools/list")["result"]["tools"]}
        check("--tools limits the surface", names == {"memory_read", "memory_locate", "memory_propose"})
        text, err = s2.tool("memory_note", text="x")
        check("hidden tool cannot be called", err and "unknown tool" in text)
        s2.close()
        empty = tempfile.mkdtemp(prefix="memmcp-empty-")
        s3 = Server(empty)
        s3.call("initialize")
        text, err = s3.tool("memory_read")
        check("read: says when there is no memory", err and "No memory files" in text)
        s3.close()
        shutil.rmtree(empty, ignore_errors=True)

        def status_with(marker):
            proj = tempfile.mkdtemp(prefix="memmcp-ver-")
            with open(os.path.join(proj, "MEMORY.md"), "w", encoding="utf-8") as f:
                f.write(f"<!-- wallaby-agent-rules {marker} -->\n# Memory\n")
            sv = Server(proj)
            sv.call("initialize")
            out = json.loads(sv.tool("memory_status")[0])
            sv.close()
            shutil.rmtree(proj, ignore_errors=True)
            return out

        old = status_with("v4.1")
        check("status: pre-1.0 marker gets the upgrade hint", "L2 upgrade" in old.get("upgrade", ""), old)
        new = status_with("9.0.0")
        check("status: newer files ask for a newer server", "update the server" in new.get("upgrade", ""), new)
        work = tempfile.mkdtemp(prefix="memmcp-origin-")
        with open(os.path.join(work, "MEMORY.md"), "w", encoding="utf-8") as f:
            f.write("<!-- wallaby-agent-rules 1.0.1 -->\n# Memory\n\n## Active\n")
        s4 = Server(work, extra=("--origin", "task-42; rm -rf"))
        s4.call("initialize")
        s4.tool("memory_propose", fact="Staging runs on 10.0.0.12 under /Users/alice/app", source="ops/deploy.md")
        s4.close()
        props = open(os.path.join(work, "PROPOSALS.md"), encoding="utf-8").read()
        check("propose: origin recorded, unsafe characters dropped", "· from task-42rm-rf)" in props, props)
        check("propose: IP and home-directory user redacted", "[REDACTED_IP]" in props and "~/app" in props
              and "alice" not in props, props)
        shutil.rmtree(work, ignore_errors=True)
        reg = tempfile.mkdtemp(prefix="memmcp-reg-")
        os.makedirs(os.path.join(reg, "INDEX"))
        os.makedirs(os.path.join(reg, "scripts"))
        with open(os.path.join(reg, "INDEX.md"), "w", encoding="utf-8") as f:
            f.write("# INDEX.md\n\n| File | What it is |\n|---|---|\n| `README.md` | Overview |\n\n## ops/\n"
                    "<!-- pointer-stub -->\n> Moved to `INDEX/ops.md` on 2026-11-09. This is a pointer only; do not write here.\n")
        with open(os.path.join(reg, "INDEX", "ops.md"), "w", encoding="utf-8") as f:
            f.write("# INDEX.md · ops/\n\n<!-- split:body -->\n## ops/\n\n| File | What it is |\n|---|---|\n"
                    "| `ops/restore.md` | Restore from the nightly backup |\n")
        with open(os.path.join(reg, "CAPABILITIES.md"), "w", encoding="utf-8") as f:
            f.write("# CAPABILITIES.md\n\n| Capability | Form | Entry point | Trigger words | State | Call / output |\n"
                    "|---|---|---|---|---|---|\n| `backup.py` | Script | `scripts/backup.py` | backup, snapshot | active "
                    "| `python3 scripts/backup.py` |\n| `old_dump.sh` | Script | `scripts/old_dump.sh` | dump | retired "
                    "| use backup.py |\n")
        with open(os.path.join(reg, "MAP.md"), "w", encoding="utf-8") as f:
            f.write("# MAP.md\n\n## Operations\n\n| Component | Job | Change keywords | Details |\n|---|---|---|---|\n"
                    "| `backups` | Nightly backups | backup, restore | `ops/restore.md` |\n")
        with open(os.path.join(reg, "scripts", "backup.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        s5 = Server(reg)
        s5.call("initialize")
        text, _ = s5.tool("memory_locate", query="restore")
        check("locate: follows INDEX.md one hop into an INDEX/ part", "ops/restore.md" in text, text)
        out = json.loads(s5.tool("memory_lookup", registry="capability", query="snapshot")[0])
        check("lookup: capability rows by trigger word", out["total"] == 1 and out["rows"][0]["entry"] == "scripts/backup.py", out)
        out = json.loads(s5.tool("memory_lookup", registry="capability", query="backup")[0])
        check("lookup: a retired row that names the replacement is found too", out["total"] == 2, out)
        out = json.loads(s5.tool("memory_lookup", registry="capability", status="retired")[0])
        check("lookup: status filter", [r["capability"] for r in out["rows"]] == ["old_dump.sh"], out)
        out = json.loads(s5.tool("memory_lookup", registry="map", query="restore")[0])
        check("lookup: map rows", out["rows"] and out["rows"][0]["area"] == "Operations", out)
        out = json.loads(s5.tool("memory_lookup", registry="docs", query="restore")[0])
        check("lookup: documents in an index part without event history",
              out["total"] == 1 and out["rows"][0]["path"] == "ops/restore.md"
              and out["rows"][0]["generation"] is None, out)
        text, err = s5.tool("memory_lookup", registry="unknown")
        check("lookup: unknown registry is an error", err)
        raw, err = s5.tool("memory_route", intent="change the nightly backup", paths=["scripts/backup.py"])
        card = json.loads(raw)
        check("route: card names reuse, component and tier", not err and card["reuse"][0]["capability"] == "backup.py"
              and card["components"][0]["component"] == "backups" and card["tier"] in ("light", "heavy")
              and len(raw.encode("utf-8")) <= 2048, raw)
        text, err = s5.tool("memory_route")
        check("route: empty call is an error", err)
        s5.close()
        shutil.rmtree(reg, ignore_errors=True)

        def three_writes(governed):
            """One note, one in-flight item, one proposal, in a project whose log already holds two months."""
            proj = tempfile.mkdtemp(prefix="memmcp-write-")
            with open(os.path.join(proj, "MEMORY.md"), "w", encoding="utf-8") as f:
                f.write("<!-- wallaby-agent-rules 1.0.1 -->\n# Memory\n\n## Active\n")
            with open(os.path.join(proj, "NOW.md"), "w", encoding="utf-8") as f:
                f.write("# NOW.md\n\n## In flight\n\n## Recently touched\n")
            with open(os.path.join(proj, "LOG.md"), "w", encoding="utf-8") as f:
                f.write("# LOG.md\n\n## 2020-02\n\n- [2020-02-03] february\n\n## 2020-01\n\n- [2020-01-05] january\n")
            if governed:
                os.makedirs(os.path.join(proj, ".memory"))
            sv = Server(proj)
            sv.call("initialize", {"clientInfo": {"name": "smoke-client"}})
            texts = [sv.tool("memory_note", text="first note of this month", source="agent"),
                     sv.tool("memory_now", item="Checkout redesign", pointer="docs/checkout.md"),
                     sv.tool("memory_propose", fact="Invoices are monthly", source="docs/billing.md"),
                     sv.tool("memory_propose", fact="Invoices are monthly", source="docs/billing.md")]
            sv.close()
            files = {n: open(os.path.join(proj, n), encoding="utf-8").read() for n in ("LOG.md", "NOW.md", "PROPOSALS.md")}
            events = os.path.join(proj, ".memory", "events.jsonl")
            rows = [json.loads(x) for x in open(events, encoding="utf-8")] if os.path.exists(events) else []
            listing = sorted(os.listdir(proj))
            shutil.rmtree(proj, ignore_errors=True)
            return texts, files, rows, listing

        for governed in (False, True):
            label = "with .memory/" if governed else "without .memory/"
            texts, files, rows, listing = three_writes(governed)
            months = re.findall(r"(?m)^## (\d{4}-\d{2})", files["LOG.md"])
            check(f"note {label}: a new month goes on top, older months keep their order",
                  len(months) == 3 and months == sorted(months, reverse=True), months)
            check(f"writes {label}: same answers and the same lines",
                  not any(err for _, err in texts) and "first note of this month — agent" in files["LOG.md"]
                  and files["NOW.md"].index("Checkout redesign; details: docs/checkout.md") < files["NOW.md"].index("## Recently touched")
                  and files["PROPOSALS.md"].count("Invoices are monthly — source: docs/billing.md (proposed)") == 1
                  and "Already in PROPOSALS.md" in texts[3][0], (texts, files))
            if governed:
                check("writes with .memory/: each one is an event under the client's name",
                      [(r["event"], r["file"], r["actor"]) for r in rows] == [
                          ("write.log", "LOG.md", "smoke-client"), ("write.now", "NOW.md", "smoke-client"),
                          ("write.propose", "PROPOSALS.md", "smoke-client")] and all(r.get("sha256") for r in rows), rows)
            else:
                check("writes without .memory/: nothing new appears in the project",
                      listing == ["LOG.md", "MEMORY.md", "NOW.md", "PROPOSALS.md"], listing)
        ver = subprocess.run([sys.executable, SERVER, "--version"], capture_output=True, text=True, timeout=10)
        check("--version names server, release and core format",
              ver.stdout.strip() == "wallaby-memory-mcp 0.5.8 (wallaby-memory 1.5.5, core format 1.0.1)",
              ver.stdout)
        # 1.4.4: latest state in memory_locate, goals in memory_lookup, doctor in memory_check, the size budget
        st = tempfile.mkdtemp(prefix="memmcp-state-")
        try:
            files = {
                "MEMORY.md": "# Memory\n\n## Active\n\n- [2026-10-01] Pricing page quotes USD only\n\n## Goals\n\n- G1 · Pricing in one currency\n",
                "NOW.md": "# NOW.md\n\n## In flight\n\n- [2026-10-05] Pricing page rewrite; details: docs/p.md\n"
                          "<!-- - [2026-10-06] Pricing example in a comment -->\n\n## Recently touched\n",
                "LOG.md": "# LOG.md\n\n## 2026-10\n\n- [2026-10-09] Pricing page rewrite shipped\n"
                          + "".join(f"- [2026-10-0{i}] pricing note {i}\n" for i in range(1, 9)),
                "LOG/2026-09.md": "# LOG.md — 2026-09\n\n- [2026-09-20] Pricing draft started\n",
                "PROPOSALS.md": "# PROPOSALS.md\n\n- [2026-10-07] Pricing in EUR too — source: x (proposed)\n",
                "INDEX.md": "# INDEX.md\n\n| File | What it is |\n|---|---|\n| `docs/p.md` | Pricing spec |\n"}
            for rel, body in files.items():
                os.makedirs(os.path.dirname(os.path.join(st, rel)), exist_ok=True)
                with open(os.path.join(st, rel), "w", encoding="utf-8") as f:
                    f.write(body)
            s4 = Server(st)
            s4.call("initialize", {"protocolVersion": "2024-11-05"})
            raw = json.dumps(s4.call("tools/list")["result"])
            # 1.5.5 raised it from 4,274 for memory_close, the query wording in memory_locate, take on memory_note and
            # memory_propose, and files and the model on memory_note; shorter descriptions took some of it back
            check("tool descriptions stay within 4,770 bytes", len(raw.encode()) <= 4770, len(raw.encode()))
            text, err = s4.tool("memory_locate", query="pricing")
            state = text.split("Latest state", 1)[-1]
            check("locate: index row and latest state by source",
                  not err and "docs/p.md" in text and all(x in state for x in ("NOW.md:", "MEMORY.md:", "LOG.md:", "PROPOSALS.md:")), text)
            check("locate: month volumes are read", "LOG/2026-09.md:" in s4.tool("memory_locate", query="pricing draft")[0])
            check("locate: flags done and the NOW/LOG conflict", "[says done]" in state and "still lists it in flight" in state, state)
            check("locate: five lines per source, comments skipped, within budget",
                  state.count("LOG.md:") <= 5 and "comment" not in state
                  and len(state.encode()) <= 1600, len(state.encode()))
            res = json.loads(s4.tool("memory_lookup", registry="goal")[0])
            check("lookup: goals from MEMORY.md", [r["goal"] for r in res["rows"]] == ["G1"], res)
            subprocess.run([sys.executable, os.path.join(HERE, os.pardir, "memory-governance", "memory_governance.py"),
                            "--target", st, "init"], capture_output=True, text=True)
            text, err = s4.tool("memory_check")
            check("check: runs doctor when the project has .memory/", not err and text.startswith("== doctor"), text[:200])
            # 1.5.0: memory_read with task= lists capabilities the task may already have
            with open(os.path.join(st, "CAPABILITIES.md"), "w", encoding="utf-8") as f:
                f.write("| Capability | Form | Entry point | Trigger words | State | Call / output |\n|---|---|---|---|---|---|\n"
                        "| Export report | Script | `tools/export_report.py` | monthly export, csv report | active | `python3 tools/export_report.py` |\n")
            text, err = s4.tool("memory_read", task="make export_report.py write xlsx too")
            check("read: task names an entry, so it is already there",
                  not err and "- Already there: Export report" in text and "export_report.py" in text, text[-400:])
            text, err = s4.tool("memory_read", task="a csv report for the board")
            check("read: a trigger word is a maybe", "- Maybe: Export report" in text and "csv report" in text, text[-300:])
            text, err = s4.tool("memory_read")
            check("read: no task, no hints block", "Maybe already there" not in text)
            # 1.5.0: memory_read with paths= in a project with domains adds each domain's doc and recent lines
            text, err = s4.tool("memory_read", paths=["docs/p.md"])
            check("read: no domains, no domain block", not err and "=== Domains" not in text, text[-300:])
            gov = os.path.join(HERE, os.pardir, "memory-governance", "memory_governance.py")
            os.makedirs(os.path.join(st, "docs"), exist_ok=True)
            with open(os.path.join(st, "docs", "p.md"), "w", encoding="utf-8") as f:
                f.write("# Pricing spec\n")
            plan = json.loads(subprocess.run([sys.executable, gov, "--target", st, "split", "domain", "plan", "--unit", "docs",
                                              "--id", "docs", "--brief", "the specs", "--json"],
                                             capture_output=True, text=True).stdout)
            subprocess.run([sys.executable, gov, "--target", st, "split", "domain", "apply", "--unit", "docs", "--id", "docs",
                            "--brief", "the specs", "--plan-sha", plan["plan_sha"], "--confirm"], capture_output=True, text=True)
            text, err = s4.tool("memory_note", text="Pricing spec reworded")
            check("note: a project with domains asks which one", err and "docs = the specs" in text, text)
            text, err = s4.tool("memory_note", text="Pricing spec reworded · domain: docs")
            check("note: a tag in the text answers it", not err and "· domain: docs" in text, text)
            text, err = s4.tool("memory_read", paths=["docs/p.md", "src/x.py"])
            block = text.split("=== Domains", 1)[-1]
            check("read: paths in a domain bring its doc and recent lines",
                  not err and "- docs: docs/README.md — the specs" in block and "Pricing spec reworded — agent | LOG.md:" in block
                  and "now 10-05 | Pricing page rewrite; details: docs/p.md | NOW.md:" in block
                  and len(block.encode()) <= 2048, block)
            text, err = s4.tool("memory_read", paths=["src/x.py"])
            check("read: paths outside every domain, no block", "=== Domains" not in text, text[-300:])
            s4.close()
            # 1.5.0: --call runs one tool for clients without MCP; --describe lists the tools
            call = subprocess.run([sys.executable, SERVER, "--root", st, "--call", "memory_read", "--args",
                                   json.dumps({"task": "csv report"})], capture_output=True, text=True, timeout=30)
            check("--call: prints the tool text, exit 0", call.returncode == 0 and "- Maybe: Export report" in call.stdout,
                  call.stdout[-300:] + call.stderr)
            bad = subprocess.run([sys.executable, SERVER, "--root", st, "--call", "memory_lookup", "--args",
                                  json.dumps({"registry": "nope"})], capture_output=True, text=True, timeout=30)
            check("--call: a tool error exits 1", bad.returncode == 1 and "registry must be" in bad.stdout, bad.stdout)
            unknown = subprocess.run([sys.executable, SERVER, "--call", "memory_nope"], capture_output=True, text=True, timeout=30)
            check("--call: an unknown tool exits 2", unknown.returncode == 2 and "unknown tool" in unknown.stderr, unknown.stderr)
            desc = subprocess.run([sys.executable, SERVER, "--describe"], capture_output=True, text=True, timeout=30)
            check("--describe: names arguments", "memory_read(task?: string, paths?: array, brief?: boolean, full?: boolean)" in desc.stdout, desc.stdout[:300])
        finally:
            shutil.rmtree(st, ignore_errors=True)
        entries_checks()
        tiers_checks()
        undated_checks()
        topic_checks()
        if os.name != "nt":   # symlinks need extra rights on Windows
            boundary_checks()
        second_review_checks()
        third_review_checks()
        chinese_checks()
        document_checks()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
