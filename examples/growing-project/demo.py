#!/usr/bin/env python3
# wallaby-agent-rules 1.5.5
"""demo.py: two agents, one project, and the part of it that grows into a domain.

A fictional notes app, Lantern, gets a month of work in a temporary directory. Claude works on the web app and
writes 24 log lines whose files all sit in web/, while Codex writes 8 about the API and its docs. Each line names
its files. Then:

  1. `split domain propose` nominates web/: 24 changes a month, all of them inside it.
  2. `split domain plan` and `apply --confirm` make it a domain. Nothing moves; web/ gets a README and a row in
     .memory/domains.json.
  3. Codex logs API work that leads to no domain. The CLI refuses the line and lists the domains; Codex answers
     with `--domain none`.
  4. Claude logs a line that names a file in web/, and one whose --files are in web/. The CLI tags both
     `· domain: web` by itself.
  5. `domain recent web` lists what happened in the domain lately; the API line is not among them.
  6. The Memory MCP's `memory_read`, given a path in web/, returns the domain's doc and recent lines.
  7. `doctor` passes. The last line is `Demo: PASS`.

Standard library only; no model, API key, network or git. The temporary directory is removed at the end unless
you pass --keep.

  python3 examples/growing-project/demo.py [--keep]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

os.environ["WALLABY_MEMORY_NO_NETWORK"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
QUICKSTART = os.path.join(REPO, "extras", "memory-governance", "quickstart.py")
MCP = os.path.join(REPO, "extras", "memory-mcp", "wallaby_memory_mcp.py")

FILES = {
    "README.md": "# Lantern\n\nA small notes app: a web client in web/ and an API in api/.\n",
    "web/app.tsx": "export function App() { return null }\n",
    "web/notes.tsx": "export function Notes() { return null }\n",
    "web/settings.tsx": "export function Settings() { return null }\n",
    "web/editor.tsx": "export function Editor() { return null }\n",
    "api/notes.py": "def list_notes():\n    return []\n",
    "api/auth.py": "def check(token):\n    return bool(token)\n",
    "docs/api.md": "# API\n\nGET /notes lists the notes.\n",
}

CLAUDE_WORK = [
    ("Notes list: sort by last edit", "web/notes.tsx"), ("Notes list: empty state", "web/notes.tsx"),
    ("Editor: autosave every 5 seconds", "web/editor.tsx"), ("Editor: undo after autosave", "web/editor.tsx"),
    ("Settings: font size", "web/settings.tsx"), ("App shell: keyboard shortcuts", "web/app.tsx"),
    ("Notes list: search box", "web/notes.tsx"), ("Editor: paste images", "web/editor.tsx"),
    ("Settings: export all notes", "web/settings.tsx"), ("App shell: offline banner", "web/app.tsx"),
    ("Notes list: pin a note", "web/notes.tsx"), ("Editor: word count", "web/editor.tsx"),
    ("Notes list: tags filter", "web/notes.tsx"), ("Settings: sign out button", "web/settings.tsx"),
    ("Editor: markdown preview", "web/editor.tsx"), ("App shell: loading skeleton", "web/app.tsx"),
    ("Notes list: keyboard navigation", "web/notes.tsx"), ("Editor: spell check toggle", "web/editor.tsx"),
    ("Settings: language picker", "web/settings.tsx"), ("App shell: error boundary", "web/app.tsx"),
    ("Notes list: bulk delete", "web/notes.tsx"), ("Editor: focus mode", "web/editor.tsx"),
    ("Notes list: archive view", "web/notes.tsx"), ("App shell: route for shared notes", "web/app.tsx"),
]
CODEX_WORK = [
    "List notes with paging", "Token check on every route", "Rate limit on /notes", "Document paging",
    "Return 404 for a deleted note", "Document the token header", "Shared-note links", "Document shared links",
]


class DemoFailed(Exception):
    pass


def step(title):
    print(f"\n== {title}", flush=True)


def run(cmd, root, expect_code=0, show=True):
    words = ["." if a == root else a.replace(root + os.sep, "").replace(REPO + os.sep, "") for a in cmd]
    words = [w for i, w in enumerate(words) if w != "--target" and not (w == "." and i and words[i - 1] == "--target")]
    shown = " ".join(a if " " not in a else repr(a) for a in words)
    if show:
        print(f"$ {shown}", flush=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable] + cmd[1:] if cmd[0] == "python3" else cmd, cwd=root, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    out = (r.stdout or "") + (r.stderr or "")
    if expect_code is not None and r.returncode != expect_code:
        raise DemoFailed(f"{shown} exited {r.returncode}, expected {expect_code}:\n{out[-1500:]}")
    return out


def need(text, out, what):
    if text not in out:
        raise DemoFailed(f"{what}: expected to see {text!r} in:\n{out[-1500:]}")


def gov(root, *args):
    return ["python3", os.path.join(root, "scripts", "memory_governance.py"), "--target", root] + list(args)


def demo(root):
    for rel, text in FILES.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)) or root, exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    step("0. Set up the memory files")
    run(["python3", QUICKSTART, "--target", root, "init"], root)
    print("MEMORY.md, NOW.md, LOG.md, INDEX.md, AGENTS.md, scripts/ and .memory/ are in place")

    step("1. A month of work: Claude on web/, Codex on api/ and docs/")
    for text, path in CLAUDE_WORK:
        run(gov(root, "write", "log", text, "--files", path, "--actor", "claude"), root, show=False)
    for i, text in enumerate(CODEX_WORK):
        files = "api/notes.py,docs/api.md" if i % 2 == 0 else "api/auth.py,docs/api.md"
        run(gov(root, "write", "log", text, "--files", files, "--actor", "codex"), root, show=False)
    print(f"claude wrote {len(CLAUDE_WORK)} lines, codex wrote {len(CODEX_WORK)}; each names the files it changed")

    step("2. Which part of the project has grown into its own area?")
    out = run(gov(root, "split", "domain", "propose", "--json"), root)
    data = json.loads(out)
    nominated = [r["unit"] for r in data["nominate_split"]]
    for r in data["units"]:
        if r.get("unit") in ("web", "api", "docs"):
            print(f"  {r['unit']:<5} {r['monthly_writes']:>5} changes a month, {r['autonomy']} of them inside it")
    print(f"nominated: {', '.join(nominated) or 'none'}")
    if nominated != ["web"]:
        raise DemoFailed(f"expected web/ alone to be nominated, got {nominated}")

    step("3. Promote web/ to a domain")
    out = run(gov(root, "split", "domain", "plan", "--unit", "web", "--id", "web", "--brief", "the web client",
                  "--json"), root)
    sha = json.loads(out)["plan_sha"]
    out = run(gov(root, "split", "domain", "apply", "--unit", "web", "--id", "web", "--brief", "the web client",
                  "--plan-sha", sha, "--confirm"), root)
    print(out.strip().splitlines()[-1])
    if not os.path.isfile(os.path.join(root, "web", "README.md")):
        raise DemoFailed("web/README.md was not written")

    step("4. Codex logs API work: the CLI asks which domain it belongs to")
    out = run(gov(root, "write", "log", "Cache the notes list", "--files", "api/notes.py", "--actor", "codex"),
              root, expect_code=None)
    need("say which this belongs to", out, "refusal")
    print(out.strip().splitlines()[0])
    out = run(gov(root, "write", "log", "Cache the notes list", "--files", "api/notes.py", "--actor", "codex",
                  "--domain", "none"), root)
    need("domain: none", out, "answer with --domain none")

    step("5. Claude logs web work: the tag comes from the path in the line, or from --files")
    out = run(gov(root, "write", "log", "Settings: dark mode toggle in web/settings.tsx", "--actor", "claude"), root)
    need("domain: web", out, "automatic tag")
    print(next(line for line in out.splitlines() if "dark mode" in line).strip())
    out = run(gov(root, "write", "log", "Editor: tables", "--files", "web/editor.tsx", "--actor", "claude"), root)
    need("domain: web", out, "tag from --files")
    print(next(line for line in out.splitlines() if "tables" in line).strip())

    step("6. What happened in the web domain lately")
    out = run(gov(root, "domain", "recent", "web", "--limit", "5"), root)
    need("dark mode toggle", out, "domain recent")
    need("Editor: tables", out, "domain recent")
    if "Cache the notes list" in out:
        raise DemoFailed("the API line should not be in the web domain")
    print(out.rstrip())

    step("7. An agent about to edit web/settings.tsx reads the memory")
    out = run(["python3", MCP, "--root", root, "--call", "memory_read",
               "--args", json.dumps({"paths": ["web/settings.tsx"]})], root)
    need("=== Domains of these paths", out, "memory_read domain block")
    block = out[out.index("=== Domains of these paths"):].splitlines()
    print("\n".join(block[:6]))

    step("8. Check everything")
    out = run(gov(root, "doctor"), root)
    need("DOCTOR OK", out, "doctor")
    print("DOCTOR OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description="two agents, one project, and a part of it that becomes a domain")
    ap.add_argument("--keep", action="store_true", help="keep the temporary project and print its path")
    a = ap.parse_args(argv)
    root = tempfile.mkdtemp(prefix="lantern-")
    try:
        demo(root)
    except DemoFailed as e:
        print(f"\n{e}\nDemo: FAIL")
        return 1
    finally:
        if a.keep:
            print(f"\nkept: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)
    print("\nDemo: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
