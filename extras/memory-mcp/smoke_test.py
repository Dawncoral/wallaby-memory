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
        check("section: exposed when named", "memory_section" in names and len(names) == 11, names)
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
        check("ten tools", names == {"memory_read", "memory_locate", "memory_propose", "memory_note",
                                     "memory_now", "memory_check", "memory_status", "memory_lookup",
                                     "memory_route", "memory_changes"}, names)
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
              and st["rules_release"] == "1.5.0" and st["writes_format"] == "1.0.1")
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
        text, err = s5.tool("memory_lookup", registry="docs")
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
              ver.stdout.strip() == "wallaby-memory-mcp 0.5.3 (wallaby-agent-rules 1.5.0, core format 1.0.1)",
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
            check("tool descriptions stay within 4,274 bytes", len(raw.encode()) <= 4274, len(raw.encode()))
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
            check("--describe: names arguments", "memory_read(task?: string, paths?: array)" in desc.stdout, desc.stdout[:300])
        finally:
            shutil.rmtree(st, ignore_errors=True)
        entries_checks()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
