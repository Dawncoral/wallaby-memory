<!-- wallaby-agent-rules 1.5.0 -->
# Clients: the memory MCP entry

The memory files are the integration: an agent that reads `AGENTS.md` (or
`CLAUDE.md`, `GEMINI.md`, `.cursorrules`) needs no MCP server. The optional
`wallaby-memory` MCP server is for clients that cannot load an entry file, or
that want the read, locate, and propose tools in their tool list.

## The one-command way

`wallaby-memory init` (see [Quickstart](quickstart.md#one-command)) adds the
entry to the project-level config of each client it finds in the project. It
keeps a backup of any config it changes, and `wallaby-memory restore` puts the
backups back.

| Client | File | Where the entry goes |
|---|---|---|
| Claude Code | `.mcp.json` | `mcpServers` |
| Cursor | `.cursor/mcp.json` | `mcpServers` |
| VS Code | `.vscode/mcp.json` | `servers`, with `"type": "stdio"` |
| Codex | `.codex/config.toml` | a `[mcp_servers.wallaby-memory]` table |
| Gemini CLI | `.gemini/settings.json` | `mcpServers` |
| Pi | `.pi/mcp.json` | `mcpServers` |
| Kimi Code | `.kimi-code/mcp.json` | `mcpServers` |
| OpenCode | `opencode.json` | `mcp.servers`, with `"type": "local"` and the command and its arguments in one list |
| Kilo Code | `.kilo/kilo.json` | `mcp`, with `"type": "local"` and the command and its arguments in one list |
| Kiro | `.kiro/settings/mcp.json` | `mcpServers` |
| Factory Droid | `.factory/mcp.json` | `mcpServers` |
| Devin Desktop, formerly Windsurf, and Devin CLI | `.devin/mcp_config.json` | `mcpServers` |
| Amp | `.amp/settings.json` | `amp.mcpServers` |
| WorkBuddy | `.workbuddy/mcp.json` | `mcpServers` |
| Antigravity | `.agents/mcp_config.json`, only with `--hosts antigravity` | `mcpServers`, under a name of its own per project, plus the rule `.agents/rules/wallaby-memory.md` |

[`extras/memory-cli/`](../extras/memory-cli/) lists what each client still asks
of you and which ones we have tested. The rest of this page is the manual way,
for a clone or for a client that is not in the table.

## Generate the entry

```bash
python3 extras/memory-governance/quickstart.py --target /path/to/project mcp-config --print
```

The command prints one JSON object on stdout and writes nothing:

```json
{
  "mcpServers": {
    "wallaby-memory": {
      "command": "/usr/bin/python3",
      "args": [
        "/path/to/wallaby-memory/extras/memory-mcp/wallaby_memory_mcp.py",
        "--root",
        "/path/to/project"
      ]
    }
  }
}
```

`command` is the absolute path of the Python that ran quickstart. `args` holds
the absolute path of the Memory MCP server, `--root`, and the absolute target
path. Paths with spaces or non-ASCII characters need no escaping inside JSON.
If you move the repository or the project, regenerate and merge the entry again
so those absolute paths stay valid.

## Merge, do not replace

Open the client's configuration and add the `wallaby-memory` key to the
existing `mcpServers` object. Keep every other server entry as it is. Replacing
the whole file would drop the other servers.

| Client | Where the `mcpServers` object usually lives |
|---|---|
| Claude Code | The project or user MCP configuration for the client |
| Claude Desktop | `claude_desktop_config.json` |
| Cursor | `.cursor/mcp.json` (project) or the user MCP file |
| Gemini CLI | `.gemini/settings.json` (project) or `~/.gemini/settings.json` (user) |
| Antigravity | `.agents/mcp_config.json` (project) or `~/.gemini/config/mcp_config.json` (global). Give each project's entry its own name: the desktop app runs one server per name for all open projects. |
| WorkBuddy | `.workbuddy/mcp.json` (project) or `~/.workbuddy/mcp.json` (user). Its WorkBuddy Code CLI reads `.mcp.json` (project), the Claude Code row. |
| Codex and other CLI agents | The client's own MCP configuration |

These locations change between client releases. The command that matters is
the one above; it prints the entry, and a person merges it. `quickstart` does
not scan, discover, or edit any client file, and has no `--write` mode.

## Verify

1. Restart the client so it starts the new server.
2. Ask the agent to call `memory_read`. It should return `MEMORY.md`, `NOW.md`,
   and a short status block.
3. If the tool is missing, check the client's log for the process failing to
   start, then run `command args...` by hand. `python3
   extras/memory-mcp/wallaby_memory_mcp.py --root /path/to/project --version`
   should print one line and exit 0.

## Make the first real lookup

Start is not recall. A configuration merge proves that the server starts; it
does not prove that a fresh session can find and reopen a real decision. To
check recall:

1. Ask the agent to record one real decision and its source. If it creates a
   proposal, read and approve that entry first.
2. Start a fresh session and ask it to call `memory_locate` for that decision.
3. Ask for the source entry, then open the named memory entry or linked source
   document. `memory_read` alone is the session-start read; `memory_locate` is
   the lookup that should find the decision.
4. If the decision is absent, expect an explicit miss. Do not broaden the query
   just to make the demonstration pass.

An agent that reads `AGENTS.md` or another entry file can use the same Markdown
files without MCP. In that case, check the fresh session's answer and source
path directly; no tool call is required.

## Notes

- The server reads only the project memory files. It does not need a network
  connection, an API key, or a model.
- The three write tools (`memory_propose`, `memory_note`, `memory_now`) go
  through the governance CLI when the project has `.memory/`, so each write is
  checked and recorded. Proposals still wait for a person in `PROPOSALS.md`.
- `--tools memory_locate` limits the tool list, for a workbench that should
  only look things up. `memory_section`, which reads one section of a file by
  heading or line, is off by default; `--tools all,memory_section` adds it.
- In a project with domains (`.memory/domains.json`), `memory_read` with
  `paths` also returns the domain each path belongs to, with its doc and its
  recent lines, at most 2 KB.
- The server's version and the installed memory files' version are reported
  separately by `memory_status`. On macOS and Linux, after
  `uvx wallaby-memory upgrade --apply` replaces `wallaby_memory_mcp.py`, the
  server loads it on the next request, with no reconnect. A copy that arrives
  any other way, such as `git pull`, needs a reconnect. On Windows, or with hot
  reload disabled, restart the client after replacing the file; the tool names
  do not change.
- Never put a credential in `MEMORY.md`, `NOW.md`, `LOG.md`, or a client
  configuration. `.credentials/` is skipped by quickstart and by the weekly
  checks; that is a convention, not a place to store a token in a client file.
