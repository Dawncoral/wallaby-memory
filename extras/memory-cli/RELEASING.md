<!-- wallaby-agent-rules 1.5.5 -->
# Releasing wallaby-memory (for maintainers)

Status: 1.5.5 published to PyPI and npm on 2026-12-17 through `release.yml`, each file with a provenance attestation, and listed in the MCP Registry as `io.github.Dawncoral/wallaby-memory`.

## Build

    python3 extras/memory-cli/pack.py

Offline. Writes the wheel, the sdist and the npm tarball to `extras/memory-cli/dist/` (ignored by git) and prints a short SHA-256 for each.

## Checked so far

- `python3 -m unittest discover -s extras/memory-cli/tests`: 34 tests, including both packages installed into a fresh project with `uvx --offline` and `npm exec --offline`.
- In the clients, with a project set up by `uvx wallaby-memory init`: Claude Code lists the server as waiting for approval; Codex reads `.codex/config.toml` only after the project is trusted; Cursor shows the server switched off and, once switched on, connected with ten tools; VS Code lists it under MCP Servers after the folder is trusted; Gemini CLI lists it as disabled until you trust the folder, then as connected. Antigravity desktop app 2.39.0 and IDE 2.10.0: the server starts and its 10 tools show under the project's Customizations → MCP Tools, not on the MCP Servers page. Each project's entry has its own name, and each project's calls reach its own server. With `.agents/rules/wallaby-memory.md` in place, the first new chat in a project calls `memory_read`, through a helper subagent that the agent defines on its own. Without it, the second chat does. Antigravity CLI: `agy mcp list` does not list the project file (1.5.25). `pi mcp list` in Pi 1.6.0 and `opencode mcp list` in OpenCode 1.19.6 show the server connected. The README says which clients we have not run.
- Windows: the `memory-cli` workflow passes on `windows-latest` with Python 3.9 and 3.12. Not checked yet: a real install from PyPI and npm.

## To publish 1.5.0

1. Let `.github/workflows/memory-cli.yml` pass on all six jobs.
2. Work through `RELEASE_CHECKLIST.md`, including the copy gates and the CHANGELOG date.
3. Remove `"private": true` from `npm/package.json`, then build again.
4. `uv publish extras/memory-cli/dist/wallaby_memory-1.5.0*` and `npm publish extras/memory-cli/dist/wallaby-memory-1.5.0.tgz`. Both names were free on 2026-12-09.
5. Confirm the wording and the link that `init --connect-wallaby` prints. Confirmed on 2026-12-11.

## Publishing the next version

1. Bump the version, in `server.json` too, date the final CHANGELOG entry and remove any candidate label, and let both workflows pass on `main`.
2. Push a tag `vX.Y.Z` that matches the version in `npm/package.json`.
3. `.github/workflows/release.yml` checks the tag against that version, runs the memory-cli tests and builds the three packages.
4. Approve the run on GitHub. It waits in the `release` environment until you do, then publishes to PyPI and npm without a stored token, because both registries trust this workflow through OpenID Connect.
5. The same run then publishes `server.json` to the MCP Registry. It waits until PyPI and npm serve the new version, signs in with the workflow's GitHub identity, and skips the step if the registry already lists that version. The registry accepts the entry only because the npm package carries `mcpName` and the PyPI README carries the `mcp-name` line.
6. Create the GitHub Release from the CHANGELOG section, then attach what the registries serve: download the wheel, the sdist and the npm tarball, check them against the registry digests, and upload them with their attestations (PyPI's integrity API, `<file>.pypi-provenance.json`; npm's attestations endpoint, `<file>.provenance.sigstore.json` and `<file>.publish.sigstore.json`) and a `SHA256SUMS` file. `pypi-attestations verify pypi` and `npm audit signatures` check them first.
   For a stable release, verify that `GET /repos/Dawncoral/wallaby-memory/releases/latest` returns its tag and that `wallaby-memory updates check` agrees. Run the check with an earlier CLI that supports it when one exists. Drafts and prereleases should leave the previous stable version in place.
7. If a publish step fails for a reason outside the workflow, such as a registry outage, run `release` by hand from the Actions tab. Pick the tag under "Use workflow from" and give the same tag as input: the `release` environment takes runs from `v*` tags only. The run builds from that tag and skips a registry that already has the version. If npm answers 404, open the package settings on npmjs.com: a trusted publisher whose status is Expired has to be deleted and set up again.
