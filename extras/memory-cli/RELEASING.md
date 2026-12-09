<!-- wallaby-agent-rules 1.5.0 -->
# Releasing wallaby-memory (for maintainers)

Status: built and tested locally on macOS; not published.

## Build

    python3 extras/memory-cli/pack.py

Offline. Writes the wheel, the sdist and the npm tarball to `extras/memory-cli/dist/` (ignored by git) and prints a short SHA-256 for each.

## Checked so far

- `python3 -m unittest discover -s extras/memory-cli/tests`: 20 tests, including both packages installed into a fresh project with `uvx --offline` and `npm exec --offline`.
- In the clients, with a project set up by `uvx wallaby-memory init`: Claude Code lists the server as waiting for approval; Codex reads `.codex/config.toml` only after the project is trusted; Cursor shows the server switched off and, once switched on, connected with ten tools; VS Code lists it under MCP Servers after the folder is trusted. Antigravity: not checked.
- Not checked yet: Windows (the `memory-cli` workflow covers it once the branch is pushed), and a real install from PyPI and npm.

## To publish 1.5.0

1. Let `.github/workflows/memory-cli.yml` pass on all six jobs.
1. Bump the Memory MCP for 1.5.0: `RULES_VERSION` in `extras/memory-mcp/wallaby_memory_mcp.py` still says 1.4.5, so memory files marked 1.4.6 already make its status line ask for a server update. Change it with the server version, the MCP README, `smoke_test.py` and `test_release_metadata.py`, then build again.
2. Work through `RELEASE_CHECKLIST.md`, including the copy gates and the CHANGELOG date.
3. Remove `"private": true` from `npm/package.json`, then build again.
4. `uv publish extras/memory-cli/dist/wallaby_memory-1.5.0*` and `npm publish extras/memory-cli/dist/wallaby-memory-1.5.0.tgz`. Both names were free on 2026-12-09.
5. Confirm the wording and the link that `init --connect-wallaby` prints.
