# SPDX-License-Identifier: Apache-2.0
"""Read project notes on demand. Import the mod's own copy of each engine."""
import datetime
from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / part) for part in
                ("extras/memory-mcp", "extras/memory-governance", "templates")]
import wallaby_memory_mcp as memory
import memory_governance as governance
import health_check

LIMIT = 4800
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clip(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n[Shortened. Open the source file for the rest.]"


def check_file(root, name):
    path = root / name
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("linked input")
    if path.exists() and (not path.is_file() or path.stat().st_size > memory.MAX_SCAN_FILE):
        raise ValueError("unsupported input")


def check_inputs(root):
    # Optional files are fine. Never follow a replacement for a main file.
    for name in (*memory.FILES.values(), "FAILURES.md", memory.ENTRY_FILES_CONFIG,
                 ".memory/contradictions.json", ".memory/receipts.jsonl"):
        check_file(root, name)
    for name in ("INDEX", "LOG"):
        if (root / name).is_symlink():
            raise ValueError("linked volume")
    for part in memory.index_part_refs(memory.Memory(str(root)).read("INDEX")):
        if memory.off_limits(part):
            raise ValueError("private index part")
        check_file(root, part)
    if (root / "LOG").is_dir():
        for path in (root / "LOG").glob("????-??.md"):
            check_file(root, path)


def recall(mem, query):
    text, error = memory.t_locate(mem, {"query": query})
    # Reserve room for dated evidence even when the index has many matches.
    blocks = text.split("\n\n")
    for i, block in enumerate(blocks):
        if block.startswith("INDEX.md rows "):
            lines = block.splitlines()
            blocks[i] = clip("\n".join(lines[:7]), 840)
            if len(lines) > 7:
                blocks[i] += "\n[Showing up to six index rows. Narrow the search for more.]"
    return ("Lookup failed. " if error else "") + "\n\n".join(blocks)


def handoff(mem, query):
    parts = ["Project handoff · saved notes only"]
    cutoff = (datetime.date.today() - datetime.timedelta(days=memory.NOW_IDLE_DAYS)).isoformat()

    def section(label, rows, cap):
        if rows:
            parts.append(label + (f" (showing {cap} of {len(rows)})" if len(rows) > cap else ""))
            for row in sorted(rows, key=lambda r: r["date"], reverse=True)[:cap]:
                ref = f"{row.get('file', 'NOW.md')}:{row['line']}"
                parts.append(f"- {ref} [{row['date']}] {clip(row['text'], 175)}")

    now = memory._dated_hits(mem.path("NOW"), [])
    active = [row for row in now if row["date"] >= cutoff]
    flight, other = [], []
    for row in active:
        in_flight = any(s in row["section"].lower() for s in memory.NOW_IN_FLIGHT)
        (flight if in_flight else other).append(row)
    section("In flight", flight, 4)
    section("Other current notes", other, 2)
    if len(active) < len(now):
        parts.append(f"Older NOW.md entries omitted · {len(now) - len(active)}. Review /memory-check.")
    recent = memory.log_lines(mem)
    section("Recent log", recent, 3)
    if not active and not recent:
        parts.append("No recent dated work. Check NOW.md or try /recall with a topic.")
    if query:
        parts.append("\nTopic · " + query + "\n" + recall(mem, query))
    return "\n".join(parts)


def index_issues(root):
    if not (root / "INDEX.md").is_file():
        return None
    issues = []
    for line in memory.index_text(memory.Memory(str(root))).splitlines():
        if line.lstrip().startswith("#"):
            continue
        cell = health_check._FIRST_CELL_RX.match(line)
        bare = [cell[1]] if cell and health_check._BARE_PATH_RX.search(cell[1]) else []
        for name in health_check._TOKEN_RX.findall(line) + bare:
            if name.startswith(("http://", "https://", "#", "<")) or not health_check._BARE_PATH_RX.search(name):
                continue
            path = Path(name)
            if path.anchor or ".." in path.parts or memory.off_limits(name):
                issues.append("Skipped a private or out-of-project path")
            elif not memory.is_inside_root(root, root / path):
                issues.append("Skipped a link outside the project")
            elif not (root / path).exists():
                issues.append(name)
    return issues


def check(root):
    lines = ["Wallaby Memory · project checks"]

    def report(label, items):
        if items is None:
            lines.append(label + " · skipped (file missing)")
            return
        lines.append(f"{label} · {len(items)}")
        lines.extend("- " + clip(str(item), 180) for item in items[:4])
        if len(items) > 4:
            lines.append(f"  and {len(items) - 4} more")

    stale = health_check.scan_stale_now(root)
    report(f"NOW.md older than {health_check.STALE_DAYS} days",
           None if stale is None else [f"{days} days · {note}" for days, note in stale])
    report("INDEX.md missing or skipped targets", index_issues(root))
    conflicts = None
    if (root / ".memory/contradictions.json").is_file():
        rows = governance.contradiction_data(root)["contradictions"]
        conflicts = [row.get("id") or "Unnamed entry" for row in rows if row.get("status") != "resolved"]
    report("Recorded open contradictions", conflicts)
    pending = None
    if (root / ".memory/receipts.jsonl").is_file():
        pending = [row.get("receipt") or "Unnamed receipt"
                   for row in governance.pending_receipts(governance.read_receipts(root))]
    report("Pending verification receipts", pending)
    return "\n".join(lines)


def release_notice():
    """Use the MCP worker for one check, including its lock and cross-client acknowledgement."""
    notices = memory.ReleaseNotices()
    notices.worker.start()
    try:
        if notices.ready.wait(memory.CHECK_TIMEOUT + 1):
            return notices.take()
        return ""
    finally:
        notices.stop()


def main():
    action, directory = sys.argv[1:]
    root = Path(directory).resolve(strict=True)
    check_inputs(root)
    if not any((root / name).is_file() for name in ("MEMORY.md", "NOW.md", "INDEX.md", "LOG.md")):
        return ("No Wallaby Memory files here. Open the project root or run "
                "'uvx wallaby-memory init --hosts none' there to create them.")
    mem = memory.Memory(str(root))
    query = " ".join(sys.stdin.read(1024).split())
    if action == "recall":
        return recall(mem, query)
    if action == "handoff":
        return handoff(mem, query)
    if action == "memory-check":
        return check(root)
    raise ValueError("unknown action")


if __name__ == "__main__":
    if sys.argv[1:] == ["notice"]:
        # This process gets no project path, memory or query.
        print(release_notice())
        sys.exit(0)
    try:
        output = main()
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError, governance.GovernanceError):
        output = ("Could not read project memory. Check for links, oversized files, "
                  "invalid records or missing read permissions.")
    print(clip(memory.redact(CONTROL.sub("", output)), LIMIT))
