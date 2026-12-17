#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Keep standalone scripts in sync with extras/shared/*.py. Run from any directory.

    python3 extras/embed.py check
    python3 extras/embed.py sync
    python3 extras/embed.py check --target mcp_hot_reload=/path/to/another/server.py

Edit the source, never a copy. Each target needs one pair of markers for each
listed block. External consumers can name their own targets without importing
or running the scripts. The shipped files need neither this tool nor the sources.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOV = "extras/memory-governance/memory_governance.py"
MCP = "extras/memory-mcp/wallaby_memory_mcp.py"
CLI = "extras/memory-cli/wallaby_memory.py"
FORGE = "extras/skill-forge/mcp/wallaby_skill_forge_mcp.py"
TARGETS = {
    "paths": (GOV, MCP, CLI, FORGE),
    "secret_patterns": (GOV, MCP, FORGE, "templates/health_check.py",
                        "skills/agent-memory-rules/scripts/health_check.py"),
    "redaction": (GOV, MCP, FORGE),
    "memory_text": (GOV, MCP),
    "index_parts": (GOV, MCP, "templates/health_check.py", "skills/agent-memory-rules/scripts/health_check.py"),
    "agent_names": (GOV, MCP),
    "actor": (GOV, MCP),
    "document_fields": (GOV,),
    "file_lock": (GOV, MCP, CLI, FORGE),
    "write_lock": (GOV, MCP),
    "script_hash": (CLI, MCP),
    "release_checks": (MCP, CLI),
    "reload_trust": (MCP, FORGE, CLI),
    "mcp_hot_reload": (MCP, FORGE),
}
MARK = re.compile(r"^# (>>>|<<<) (\w+) v1 \1(?: .*)?$", re.M)


def blocks(text):
    spans, start = {}, None
    for marker in MARK.finditer(text):
        arrow, name = marker.groups()
        if arrow == ">>>":
            if start or name in spans:
                raise ValueError("nested or duplicate marker for " + name)
            start = marker
        else:
            if start is None or start.group(2) != name:
                raise ValueError("unexpected closing marker for " + name)
            spans[name] = (start.start(), marker.end())
            start = None
    if start:
        raise ValueError("missing closing marker for " + start.group(2))
    return spans


def render(text, sources, strict=True):
    spans = blocks(text)
    if strict and spans.keys() != sources.keys():
        raise ValueError("missing or unexpected markers: " + ", ".join(sorted(spans.keys() ^ sources.keys())))
    if not sources.keys() <= spans.keys():
        raise ValueError("missing markers: " + ", ".join(sorted(sources.keys() - spans.keys())))
    for name in sorted(sources, key=lambda key: spans[key][0], reverse=True):
        i, j = spans[name]
        text = text[:i] + sources[name] + text[j:]
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "sync"))
    parser.add_argument("--target", action="append", metavar="BLOCK=PATH")
    args = parser.parse_args(argv)
    targets = {}
    if args.target:
        for pair in args.target:
            name, _, path = pair.partition("=")
            if name not in TARGETS or not path:
                parser.error("expected a known block and path: " + pair)
            targets.setdefault(Path(path), []).append(name)
    else:
        for name, paths in TARGETS.items():
            for rel in paths:
                targets.setdefault(ROOT / rel, []).append(name)
    sources, changes = {}, {}
    for path, names in targets.items():
        for name in names:
            if name not in sources:
                src = ROOT / "extras" / "shared" / (name + ".py")
                source = src.read_text(encoding="utf-8").rstrip("\n")
                if blocks(source) != {name: (0, len(source))}:
                    raise ValueError(f"{src}: source must contain exactly its own block")
                sources[name] = source
        if path.is_symlink():
            raise ValueError(f"{path}: refusing a symlink")
        text = path.read_text(encoding="utf-8")
        try:
            updated = render(text, {n: sources[n] for n in names}, strict=not args.target)
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from exc
        if updated != text:
            changes[path] = updated
    if changes and args.action == "check":
        for path in changes:
            print("out of sync:", path, file=sys.stderr)
        print("Run python3 extras/embed.py sync with the same targets.", file=sys.stderr)
        return 1
    for path, updated in changes.items():
        path.write_bytes(updated.encode("utf-8"))
    print(f"{len(sources)} shared blocks in {len(targets)} files, {len(changes)} updated")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
