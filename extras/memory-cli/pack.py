#!/usr/bin/env python3
# wallaby-agent-rules 1.5.5 (memory-cli)
"""pack.py — build the wheel and sdist (for `uvx wallaby-memory`) and the npm tarball (for `npx wallaby-memory`).

  python3 extras/memory-cli/pack.py [--out DIR]

Offline and local: it stages two package directories in a temporary folder, runs `uv build --offline` and
`npm pack`, and writes the results to --out (default: extras/memory-cli/dist). Nothing is published: `uv publish`
and `npm publish` stay manual steps (see RELEASING.md). The one exception to offline: when uv's cache lacks the
build backend the wheel is pinned to, the build runs once more with the network to fetch it; exit 3 when it cannot.

Both packages carry the files in TREE at the same paths they have in the repository, so the core
(`extras/memory-cli/wallaby_memory.py`) finds what it installs next to itself, unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TREE = (
    "extras/memory-cli/wallaby_memory.py",
    "extras/memory-governance/quickstart.py",
    "extras/memory-governance/memory_governance.py",
    "extras/memory-mcp/wallaby_memory_mcp.py",
    "templates/health_check.py",
    "templates/reconcile.py",
    "templates/NOW.md",
    "templates/LOG.md",
    "templates/INDEX.md",
    "templates/CAPABILITIES.md",
    "templates/MAP.md",
)


def version() -> str:
    m = re.search(r'^VERSION = "([^"]+)"', (HERE / "wallaby_memory.py").read_text(encoding="utf-8"), re.M)
    if not m:
        sys.exit("pack.py: VERSION not found in wallaby_memory.py")
    return m.group(1)


def copy_tree(dst_root: Path) -> None:
    for rel in TREE:
        src = REPO / rel
        if not src.is_file():
            sys.exit("pack.py: missing %s (is it inside the sparse checkout?)" % rel)
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def common(dst: Path) -> None:
    shutil.copyfile(HERE / "README.md", dst / "README.md")
    shutil.copyfile(REPO / "LICENSE", dst / "LICENSE")
    shutil.copyfile(REPO / "NOTICE", dst / "NOTICE")


def stage_python(stage: Path, ver: str) -> Path:
    root = stage / "py"
    pkg = root / "wallaby_memory"
    pkg.mkdir(parents=True)
    shutil.copyfile(HERE / "pypkg" / "wallaby_memory" / "__init__.py", pkg / "__init__.py")
    copy_tree(pkg / "tree")
    text = (HERE / "pypkg" / "pyproject.toml").read_text(encoding="utf-8").replace("@VERSION@", ver)
    (root / "pyproject.toml").write_text(text, encoding="utf-8")
    common(root)
    return root


def stage_npm(stage: Path, ver: str) -> Path:
    root = stage / "npm"
    (root / "bin").mkdir(parents=True)
    shutil.copyfile(HERE / "npm" / "bin" / "wallaby-memory.js", root / "bin" / "wallaby-memory.js")
    shutil.copyfile(HERE / "npm" / "dsh.cordis.yml", root / "dsh.cordis.yml")   # the DeepSeek Harness bundle layer
    shutil.copytree(HERE / "npm" / "locale", root / "locale")   # its title and description in the plugin list, by language
    copy_tree(root / "core")
    data = json.loads((HERE / "npm" / "package.json").read_text(encoding="utf-8"))
    if data.get("version") != ver:
        sys.exit("pack.py: npm/package.json says %s, wallaby_memory.py says %s" % (data.get("version"), ver))
    (root / "package.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    common(root)
    return root


def run(cmd: list, cwd: Path) -> str:
    r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("pack.py: %s failed:\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
    return r.stdout


# 1.5.5: `uv build --offline` needs the build backend (uv_build, pinned in pypkg/pyproject.toml) in uv's cache. A uv
# whose bundled backend is outside that pin, with an empty cache, stops with "not found in the cache". The build then
# runs once more with the network, to fetch the backend; when that fails too, pack.py exits 3 and says why, so a test
# can tell "this machine cannot build offline" from a broken package.
NO_BACKEND = ("not found in the cache", "network was disabled", "offline mode")


def build_python(uv: str, out: Path, py: Path) -> None:
    cmd = [uv, "build", "--out-dir", str(out), str(py)]
    r = subprocess.run(cmd[:2] + ["--offline"] + cmd[2:], cwd=str(py), capture_output=True, text=True)
    if r.returncode == 0:
        return
    if not any(s in (r.stdout + r.stderr) for s in NO_BACKEND):
        sys.exit("pack.py: %s failed:\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
    print("pack.py: uv's cache has no matching uv_build; fetching it once to build the wheel", file=sys.stderr)
    r2 = subprocess.run(cmd, cwd=str(py), capture_output=True, text=True)
    if r2.returncode != 0:
        print("pack.py: the build backend uv_build is not in uv's cache and could not be fetched:\n%s%s\n"
              "Run pack.py once with the network on, or use uv 0.12.x, whose bundled backend matches the pin."
              % (r2.stdout, r2.stderr), file=sys.stderr)
        sys.exit(3)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pack.py", description="Build the wheel, sdist and npm tarball; publish nothing.")
    ap.add_argument("--out", default=str(HERE / "dist"))
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tools = {t: shutil.which(t) for t in ("uv", "npm")}           # full paths: npm is npm.cmd on Windows
    for tool, path in tools.items():
        if not path:
            sys.exit("pack.py: %s is not on PATH" % tool)
    ver = version()
    stage = Path(tempfile.mkdtemp(prefix="wallaby-memory-pack-"))
    try:
        py = stage_python(stage, ver)
        build_python(tools["uv"], out, py)
        npm = stage_npm(stage, ver)
        name = run([tools["npm"], "pack", "--pack-destination", str(out), "--offline"], npm).strip().splitlines()[-1]
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    built = [out / ("wallaby_memory-%s-py3-none-any.whl" % ver), out / ("wallaby_memory-%s.tar.gz" % ver), out / name]
    for p in built:
        if not p.is_file():
            sys.exit("pack.py: expected %s was not produced" % p)
        print("%s  %s  %d bytes" % (hashlib.sha256(p.read_bytes()).hexdigest()[:16], p.name, p.stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
