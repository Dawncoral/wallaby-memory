<!-- wallaby-agent-rules 1.4.5 -->
# Memory MCP

**A second door to the same files.** Your memory stays in `MEMORY.md`, `NOW.md`, `INDEX.md`, and `LOG.md`, read through the entry file. This optional server opens those files to agents that never load the entry file, such as an agent started by a workbench or a remote runner. It keeps no store, cache, or index of its own.

One Python file, standard library only, MCP over stdio. Server version 0.5.3.

## Install

```json
{
  "mcpServers": {
    "wallaby-memory": {
      "command": "python3",
      "args": ["/absolute/path/to/extras/memory-mcp/wallaby_memory_mcp.py", "--root", "/path/to/your-project"]
    }
  }
}
```

Claude Code: `claude mcp add wallaby-memory -- python3 /abs/path/wallaby_memory_mcp.py --root /path/to/your-project`. Other clients that launch stdio servers take the same command and arguments.

| Option | Effect |
|---|---|
| `--root PATH` | Project folder with the memory files. Falls back to `$WALLABY_MEMORY_ROOT`, then the current directory. |
| `--tools a,b` | Expose only these tools. A workbench that writes its own log can run `--tools memory_read,memory_locate,memory_propose`. `all`, the default, is every tool but `memory_section`; `all,memory_section` adds it. |
| `--origin ID` | Tag every proposal with the work that made it, for example a task id. Falls back to `$WALLABY_MEMORY_ORIGIN`. |
| `--call TOOL --args JSON` | Run one tool once and print its text. Useful in a script or in a client without MCP: `python3 wallaby_memory_mcp.py --root . --call memory_read --args '{"task": "add a csv export"}'`. Exit code 1 means the tool reported an error, 2 a bad call. |
| `--describe` | Print each tool with its arguments, then exit. |
| `WALLABY_MEMORY_RELAX=1` | Environment variable. A query that matches nothing in the entry files is answered for fewer words, and the answer says which words it dropped. Off by default. |

## Tools

| Tool | Protocol step | What it does |
|---|---|---|
| `memory_read` | session start | Returns `MEMORY.md` and `NOW.md`, the file version, and the conflict rule: files beat memory, memory beats inference. It ends with a status block of at most 600 bytes: work in flight and the oldest item's age, proposals waiting, the memory budget, whether an upgrade is due, and the fingerprints for `memory_changes`. No `memory_status` call is needed at the start. Pass `task` (the user's words) and, optionally, `paths` (files the task points to) to add a block of `CAPABILITIES.md` rows that may already cover the task: `Already there` when the task or one of the files names a row's entry file, `Maybe` when a row's name or trigger word appears in the task as a whole word. It is a hint from rows a person wrote and never stops the call. No match does not mean the capability is missing. In a project with domains (`.memory/domains.json`), `paths` also adds the domains those paths are in, each with its doc and its lines of the last 14 days, at most 2 KB. |
| `memory_locate` | check INDEX.md first; before you say done | Returns the `INDEX.md` rows that match, including rows in the `INDEX/` parts it points to, and the topic's latest state: the newest lines from `NOW.md`, `MEMORY.md`, `LOG.md` with its volumes, and `PROPOSALS.md`, at most five per file and about 1.5 KB in all. It marks lines that say done and warns when NOW.md and LOG.md disagree. If a project has entry files, it first lists the entries that hold every word, even when the words sit on different lines of one entry, then the lines that hold them all; see [Entries](#entries). If a whole query finds nothing, it says so instead of widening the search; `WALLABY_MEMORY_RELAX=1` turns widening on for entry files. INDEX.md rows still need every word. It never guesses a path. |
| `memory_propose` | trust-building | Queues a dated fact in `PROPOSALS.md`. A source is required. It never writes `MEMORY.md`; a person promotes it. |
| `memory_note` | "note this" | Adds one dated line at the top of this month in `LOG.md`. |
| `memory_now` | tracked work moved | Adds one dated line under `## In flight` in `NOW.md`. A pointer is required. |
| `memory_check` | weekly checks | Runs `doctor` when the governance CLI and `.memory/` are there; otherwise runs `scripts/health_check.py` and `scripts/reconcile.py` when they exist. |
| `memory_status` | upgrades | Reports the file version, counts, and the memory budget, and says when an upgrade is due. |
| `memory_lookup` | search before building | With `registry: capability`, returns rows of `CAPABILITIES.md`; with `registry: map`, rows of `MAP.md`; with `registry: goal`, the goals and values in `MEMORY.md`. Every query word must appear in the row. It also takes `status`, `limit`, and `detail`. Read-only. |
| `memory_route` | before and after a change | Returns the route card as JSON: capabilities to reuse, files to register, map components, events and surfaces, the tier, and the premises the changed paths depend on. About 2 KB. Read-only. |
| `memory_section` | read what locate found | Not in `--tools all`: name it to expose it. Reads the section under `heading`, or up to `max_lines` lines from `start_line`: at most 400 lines and 24 KB a call; if there is more, the answer gives the line to continue from. It gives the file's fingerprint for `memory_changes`. Only text files inside the root; `.memory/`, `.git/` and files named like secrets or credentials are refused. Read-only. |
| `memory_changes` | before you deliver | `memory_read` gives each file's fingerprint. Hand back the files the task read with the fingerprints you saw, and it says which changed since, so you do not act on a stale read. With `files` alone it takes the fingerprints now. Paths outside the root are refused. Read-only. |

`memory_lookup` and `memory_route` run the governance CLI with `--json` and return its output; they hold no logic of their own. They prefer `scripts/memory_governance.py` 1.4.3 or newer under the root and fall back to the copy in `extras/memory-governance/` beside this server. Without either, they say how to install it.

Every write is redacted first: API keys, bearer tokens, `token=` and `password=` values, emails, IPv4 addresses, and home-directory user names.

In a project with a `.memory/` directory, `memory_propose`, `memory_note`, and `memory_now` go through the governance CLI's `write` command. The CLI checks the line, puts it in the right place, and records the write in `.memory/events.jsonl` under the name your MCP client sends when it connects. In a project without `.memory/`, the three tools write the files themselves and create nothing else. Once the project has a domain, the CLI refuses a note or a NOW.md line whose text does not say which domain it belongs to, and lists the domains. End the text with ` · domain: <id>`, or ` · domain: none` for work that belongs to no domain.

## Entries

An entry is a block under a heading `### <ID> · <date> · <title>`, the format of `FAILURES.md`, running to the next `##` or `###` heading. `FAILURES.md` counts when it is there; list other files in `.memory/entry_files.json`:

```json
{"files": ["decisions.md"]}
```

With entry files, `memory_locate` answers in this order. The INDEX.md rows and the latest state follow, unchanged. A project without entry files gets the same answer as before, byte for byte.

1. Up to three entries that hold every word. They are sorted: current before superseded, then all the words in the title or on one line, then more of the words in the title, then newest first. Each line gives the ID, date, title, status, and `file:line, N lines`, so `memory_section` can read exactly that entry. An ID in the query, such as `F-12`, looks that entry up directly.
2. Other lines with every word, outside those entries: about 3 KB of them, or `limit` lines.
3. If nothing matched, a plain miss. With `WALLABY_MEMORY_RELAX=1`, a query of two to eight words that matched nothing is answered for the largest group of words that meet on one line or in one entry, but only when exactly one such group exists. The answer starts with `[fewer words]` and names the words it dropped. When several groups tie, it lists them and their counts and picks none.

## Versions

Each core file carries a first-line marker such as `<!-- wallaby-agent-rules 1.0.1 -->`, and the marker changes only when that file changes. In 1.4.3 the newest core-file marker is still 1.0.1. `memory_status` compares your files against that format, not against the release number. A current install gets no upgrade hint. An install with a pre-1.0 marker (`v1` to `v4.1`) is sent to the L2 upgrade check in [PROMPT.md](../../PROMPT.md), which never overwrites your content.

Agents bind to the tool names, not to the file layout. If the files change shape in a later release, you update this server and leave agent configs alone.

## Updating

On macOS and Linux the server picks up a new version of its own file. No reconnect is needed. When the file on disk
changes, the next request is answered by the new code, in the same process and over the same pipes, and the reply
carries one line saying so. Code that does not start is left alone and reported in the reply. On Windows, and with
`WALLABY_MEMORY_MCP_HOT_RELOAD=0`, the server only says that a reconnect is needed. New tool parameters may still need a
reconnect, because some clients do not refresh their tool list.

```sh
python3 ../hot_reload_test.py   # both servers, started from a temporary copy (macOS and Linux)
```

## Verify

```sh
python3 smoke_test.py   # 81 checks against a live server on temporary projects
```
