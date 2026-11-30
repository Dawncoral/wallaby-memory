# memory-cli (draft, not released)

What is here:

- `wallaby_memory.py` — the core: `init`, `connect`, `doctor`, `restore`. Standard library only.
- `npm/` — a thin Node launcher that finds Python and runs the same core. It is marked `private` so it cannot be published by accident.
- `tests/` — empty-directory smoke, idempotent re-run, backup and restore, and the cases the tool must leave alone.

Today it runs from a repo checkout:

    python3 extras/memory-cli/wallaby_memory.py init

Before any release:

1. Pack the resource tree (quickstart, governance CLI, MCP server, templates, examples) next to the core, for both the wheel and the npm tarball. The core finds resources relative to its own location.
2. Add the `uvx` console entry (`wallaby-memory = wallaby_memory:main`) and build the wheel once to check it.
3. Run the tests on Windows without `python3` on PATH.
4. Review every user-facing string.
5. The sign-up link printed by `--connect-wallaby` is a placeholder; its wording and tag are not decided.
