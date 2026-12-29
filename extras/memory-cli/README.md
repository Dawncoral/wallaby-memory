<!-- wallaby-agent-rules 1.5.5 -->
<!-- mcp-name: io.github.Dawncoral/wallaby-memory -->
# wallaby-memory

One command sets up [wallaby-memory](https://github.com/Dawncoral/wallaby-memory) in a project: plain Markdown memory files, a governance CLI, and a local MCP server that your coding agent can call.

```bash
uvx wallaby-memory init      # needs uv
npx wallaby-memory init      # needs Node.js and Python 3.9 or newer
```

Run it at the project root. It ends with `Doctor: PASS`, then lists the one step each client still asks of you.

## What it writes

Everything stays inside the project:

- `AGENTS.md` (or the entry file you already have), `MEMORY.md`, `NOW.md`, `LOG.md`, `INDEX.md` — created only if missing
- `CAPABILITIES.md` and `MAP.md` — in a new project, from the templates; a project that keeps its own `INDEX.md` does not get them
- `scripts/memory_governance.py` and `.memory/` — the governance CLI and its data
- `scripts/wallaby_memory_mcp.py` — the MCP server, standard library only
- one `wallaby-memory` entry in the project-level config of each client the project uses (for Antigravity, an entry named for the project):

| Client | File | What the client still asks |
|---|---|---|
| Claude Code | `.mcp.json` | Approve the server once. |
| Cursor | `.cursor/mcp.json` | Switch it on in Cursor's MCP settings. Cursor adds a project's servers switched off. |
| VS Code | `.vscode/mcp.json` | Trust the folder when asked. The server then shows under MCP Servers in the Extensions view. |
| Codex | `.codex/config.toml` | Trust the project once; Codex reads project config only in trusted projects. |
| Gemini CLI | `.gemini/settings.json` | Trust the folder when it asks. Until then Gemini CLI lists the server as disabled. |
| Pi | `.pi/mcp.json` | Trust the project when Pi asks. Until then Pi ignores the file, and `pi mcp list` says so. |
| Kimi Code | `.kimi-code/mcp.json` | Choose Trust and continue when Kimi Code lists the server. It reads this file at the repository root, so run `init` there. |
| OpenCode | `opencode.json`, under `mcp.servers` | Nothing. `opencode mcp list` shows the server as connected. |
| Kilo Code | `.kilo/kilo.json`, under `mcp` | Open the project. |
| Kiro | `.kiro/settings/mcp.json` | Open the folder as the workspace. |
| Factory Droid | `.factory/mcp.json` | Approve the memory tools the first time Droid asks. |
| Devin Desktop and Devin CLI | `.devin/mcp_config.json` | Approve each memory tool the first time it asks. |
| Amp | `.amp/settings.json`, under `amp.mcpServers` | Run `amp mcp approve wallaby-memory`, or approve the server when Amp first asks. |
| WorkBuddy | `.workbuddy/mcp.json` | Open the project in WorkBuddy. |
| Antigravity | `.agents/mcp_config.json` and `.agents/rules/wallaby-memory.md` | Written only with `--hosts antigravity`. The entry is named for the project (`wallaby-memory-<folder>-<4 hex digits>`), because the desktop app runs one server per name for every open project. The rule tells the agent to call the tools through `call_mcp_tool`. Open the project: in the desktop app through New Project and Add Folder, in the IDE by trusting the folder. The server shows under the project's Settings → Customizations → MCP Tools, not on the MCP Servers page, which lists only the global file. If the agent still says the server is not available, ask again in a new chat. |

We checked Claude Code, Cursor, VS Code and Codex on macOS in December 2026. Gemini CLI 0.72.0 listed the same entry, written by hand, and connected once we trusted the folder. The Antigravity desktop app 2.39.0 and IDE 2.10.0 started the server from `.agents/mcp_config.json` and listed its 10 tools. Their agents reach MCP tools through one generic tool, `call_mcp_tool`. When two projects shared the name `wallaby-memory`, the desktop app sent the second project's calls to the first project's server. Hence the per-project name. In four test projects per app, each with its own name, every call reached that project's own server. Two of the four had the rule. In those, the first new chat called `memory_read` every time, through a helper subagent the agent defined itself. In the two without it, the first chat did not call the server and the second chat did. `agy mcp list` in Antigravity CLI 1.5.25 did not list the project file ([issue 60](https://github.com/google-antigravity/antigravity-cli/issues/60)). `pi mcp list` in Pi 1.6.0 and `opencode mcp list` in OpenCode 1.19.6 showed the server connected. In an untrusted folder, Pi said it ignored `.pi/mcp.json`. Kimi Code 2.7.3 has no command that lists servers outside a session; its loader reads the file, but we have not run a session. We wrote the entries for Kilo Code, Kiro, Factory Droid, Devin and Amp from their docs as of December 2026 and have not run those clients. We have not checked any client on Windows yet.

A client counts as used when its folder or file is in the project (`.claude/`, `CLAUDE.md`, `.mcp.json`, `.cursor/`, `.vscode/`, `.codex/`, `.gemini/`, `GEMINI.md`, `.pi/`, `.kimi-code/`, `opencode.json`, `opencode.jsonc`, `.opencode/`, `.kilo/`, `kilo.json`, `kilo.jsonc`, `.kilocode/`, `.kiro/`, `.factory/`, `.devin/`, `.windsurf/`, `.amp/`, `.workbuddy/`). A `.windsurf/` folder counts for Devin Desktop, the editor formerly called Windsurf. Choose clients yourself with `--hosts claude,cursor`. If it finds none, it writes nothing and prints the entry for you to paste. `init` writes nothing for clients whose docs name only a user-wide file for MCP servers, such as Cline and goose. Add the entry by hand as `docs/clients.md` shows.

WorkBuddy's MCP guide lists `.workbuddy/mcp.json` for the desktop app. We haven't tested whether the app picks up that file automatically. WorkBuddy Code uses the same `.mcp.json` file as Claude Code.

## What it will not do

- It never writes a user-wide client config.
- It never overwrites a file or an entry that is already there. If the existing `wallaby-memory` entry differs, or it cannot parse a config, it prints the entry and leaves the file alone. An entry that starts the same server for the same project with another Python counts as there. A Codex config that writes `mcp_servers` as an inline table gets the entry printed in inline form, because TOML lets no table join an inline one.
- Before it first changes an existing config, it keeps a copy named `*.wallaby-backup` next to it, with the same permissions. `wallaby-memory restore` puts the copies back and removes the files it created. It puts a copy back only while the config is still that copy plus the `wallaby-memory` entry, and removes a file only while it holds nothing else. The copies and the manifest sit in the project, where a repository could ship forged ones; this way they can only take our entry out. A config you changed after `connect` is left alone, with a note to remove the entry by hand.
- Once installed, `init`, `doctor`, `connect` and `restore` run locally without a model, API key or network connection.
- It never writes through a link that leads out of the project, and `restore` touches only the files this tool writes, whatever the manifest says.
- It never runs or wires a script in `scripts/` that differs from every copy a wallaby-memory release shipped: `wallaby_memory_mcp.py`, `memory_governance.py`, `health_check.py` and `reconcile.py`. The client config runs the server, the server runs the governance CLI, and `doctor` runs all four, so a changed copy may be your own edit or code that came with someone else's repository. It lists the files and stops. Read them, then run again with `--trust-scripts`. The approval covers that run only and is not stored in the project, where a repository could ship a forged one.

## Commands

```
wallaby-memory init     [--target DIR] [--hosts auto|none|LIST] [--dry-run] [--trust-scripts]
wallaby-memory connect  [--target DIR] [--hosts ...] [--dry-run] [--trust-scripts]   # only the MCP part
wallaby-memory doctor   [--target DIR] [--trust-scripts]          # the checks, including a handshake with the server
wallaby-memory restore  [--target DIR]                             # undo what connect wrote
wallaby-memory serve    [--root DIR] [server options]              # the Memory MCP server, over stdio
wallaby-memory updates [status|on|off|check] [--target DIR]       # release checks for this OS user
wallaby-memory upgrade  [--target DIR] [--apply]                  # replace the project's Memory MCP server
```

`doctor` ends with `Doctor: PASS` when the setup works. When the weekly checks found something to tidy, it lists those lines first and says so on the PASS line, and still exits 0: it checks that the setup works. To gate CI on the weekly checks, run `scripts/health_check.py` and `scripts/reconcile.py` themselves; they exit nonzero when they find something.

An entry written by another Python, say `init` under 3.12 and `doctor` under 3.9, passes when that Python can still start the server; `doctor` starts it to check.

`upgrade` replaces `scripts/wallaby_memory_mcp.py` with the copy in this package. Without `--apply` it only says whether it can. It stops when the installed server differs from every release, since that may be your own edit. It records the new file's SHA-256 in `~/.wallaby-memory/reload/`, outside the project. On macOS and Linux the running server checks that record and loads the new code on the next request. The other scripts in `scripts/` are not touched; the [migration steps](https://github.com/Dawncoral/wallaby-memory/blob/main/CHANGELOG.md) say how to replace them.

`serve` runs the Memory MCP server from the package itself. Clients that install servers from the [MCP Registry](https://registry.modelcontextprotocol.io), where this one is listed as `io.github.Dawncoral/wallaby-memory`, start it as `uvx wallaby-memory serve` or `npx wallaby-memory serve`. It serves `--root`, else `WALLABY_MEMORY_ROOT`, else the folder the client starts it in. It creates no project files, so run `init` in the project first. Started this way, it never runs the project's `scripts/`; it uses the governance CLI shipped with it.

Codex configs on Python 3.9 and 3.10, which have no TOML reader of their own, are read by a small reader that follows the forms Codex accepts: arrays over several lines, inline tables, dotted keys. If it still cannot follow a file, `connect` leaves the file alone and `doctor` says the entry was not checked, instead of calling it different.

The client config starts the server with a Python that stays installed. Under `uvx` that is the interpreter its temporary environment was made from, so clearing the uv cache does not break the config.

## Release checks

The MCP server in 1.5.5 and later checks GitHub for the latest stable release in the background, when it starts and again while it runs. Automatic checks are on by default. They run at most once every six hours across projects for the same OS user. On `memory_read` the server asks the agent to pass on a new version and a link once. A read never waits for GitHub. No update installs itself.

- `wallaby-memory updates status` shows the local setting and the last successful automatic check.
- `wallaby-memory updates off` turns automatic checks off. Run it before the first read to skip all automatic requests. Use `updates on` to resume.
- `wallaby-memory updates check` asks GitHub now, even if automatic checks are off. Run it in your project to compare local scripts with this installer. It leaves the files alone. `doctor` also shows differences, without contacting GitHub.
- Set `WALLABY_MEMORY_NO_NETWORK=1` for the server and CLI to block both kinds of release check. Package managers have their own network settings.

The request sends no project data, memory, or user ID. GitHub sees your IP address. The server saves the setting, versions and times in `~/.wallaby-memory/updates.json`. Older copies under `scripts/` need a manual update. Check [the migration steps](https://github.com/Dawncoral/wallaby-memory/blob/main/CHANGELOG.md) before replacing a script.

## DeepSeek Harness

From 1.5.4, the npm package is also a plugin bundle for [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) (`dsh`). Create the memory files, then install the bundle into a profile:

```sh
npx wallaby-memory init --hosts none     # the memory files only; drop --hosts none to wire other clients too
dsh plugin --profile web add wallaby-memory
dsh web
```

The bundle adds one `@deepseek-ai/dsh-mcp-client` row. dsh then starts the server for the folder it runs in, and the model sees the tools as `mcp__wallaby-memory__memory_read` and so on. `dsh plugin --profile web remove wallaby-memory` takes the row out. We checked this on macOS in December 2026 with dsh 0.2.2-rc.1 and 0.3.0-rc.2: each time the bundle installed, and dsh started the server in the working folder with no errors. A direct MCP handshake also passed. We have not yet run a model session through it.

## License

Apache-2.0. See `LICENSE` and `NOTICE`.
