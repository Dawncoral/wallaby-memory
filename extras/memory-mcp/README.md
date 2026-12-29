<!-- wallaby-agent-rules 1.5.5 -->
# Memory MCP

**A second door to the same files.** Your memory stays in `MEMORY.md`, `NOW.md`, `INDEX.md`, and `LOG.md`, read through the entry file. This optional server opens those files to agents that never load the entry file, such as an agent started by a workbench or a remote runner. It keeps no separate copy or index of your memory.

One Python file, standard library only, MCP over stdio. Server version 0.5.8.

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
| `WALLABY_MEMORY_RELAX=1` | Environment variable. A query that matches nothing anywhere is answered for fewer words, and the answer says which words it dropped. Off by default. |
| `WALLABY_MEMORY_PROCESS_DETECTION=0` | Skip parent process and app bundle checks. The server still accepts an explicit writer, a client name and host environment markers. |

## Tools

| Tool | Protocol step | What it does |
|---|---|---|
| `memory_read` | session start | Returns `MEMORY.md` (only its core sections once it passes 6 KB; see [Reading in tiers](#reading-in-tiers)) and `NOW.md`, the file version, and the conflict rule: files beat memory, memory beats inference. It ends with a status block of at most 600 bytes: work in flight and the oldest item's age, proposals waiting, the memory budget, whether an upgrade is due, and the fingerprints for `memory_changes`. No `memory_status` call is needed at the start. Pass `task` (the user's words) and, optionally, `paths` (files the task points to) to add a block of `CAPABILITIES.md` rows that may already cover the task: `Already there` when the task or one of the files names a row's entry file, `Maybe` when a row's name or trigger word appears in the task as a whole word. It is a hint from rows a person wrote and never stops the call. No match does not mean the capability is missing. In a project with domains (`.memory/domains.json`), `paths` also adds the domains those paths are in, each with its doc and its lines of the last 14 days, at most 2 KB. `brief: true` skips the two files; `full: true` gives all of `MEMORY.md`. When `PROFILE.md` has dated lines, a full read adds them after `NOW.md`: the lines under "Always ask me first" first, at most 1,200 bytes, and a count of the rest. Dated `NOW.md` lines older than 30 days are left out of the read and counted, with the first three In flight ones named; `memory_locate` still finds them. |
| `memory_locate` | check INDEX.md first; before you say done | Returns the `INDEX.md` rows that match, including rows in the `INDEX/` parts it points to, and the topic's latest state: the newest lines from `NOW.md`, `MEMORY.md`, `LOG.md` with its volumes, and `PROPOSALS.md`, at most five per file and about 1.5 KB in all. It marks lines that say done; a rejected proposal, a line that says not done and a PROPOSALS.md line are not marked. When NOW.md and LOG.md disagree, the warning and one line from each come first. Then come the lines of `NOW.md` and `MEMORY.md` that hold every word but carry no date, such as a glossary entry or a goal, at most five per file. Sections that `split topic apply` moved to topic files are read through their pointer lines, and their lines show up under the topic file's name. If a project has entry files, it first lists the entries that hold every word, even when the words sit on different lines of one entry, then the lines that hold them all; see [Entries](#entries). If a whole query finds nothing, it says so instead of widening the search; `WALLABY_MEMORY_RELAX=1` turns widening on for entry files. INDEX.md rows still need every word. A word shaped like an ID matches that ID only: `D-12` does not find `D-123`. When the same file of 25 KB or less comes first in two answers in a row, the answer says reading it whole costs less than more lookups. It never guesses a path. |
| `memory_propose` | trust-building | Queues a dated fact in `PROPOSALS.md`. A source is required. It never writes `MEMORY.md`; a person promotes it. |
| `memory_note` | "note this" | Adds one dated line at the top of this month in `LOG.md`. Include `files` when you deliver an indexed document; `memory_close` takes them too. |
| `memory_now` | tracked work moved | Adds one dated line under `## In flight` in `NOW.md`. A pointer is required. A Chinese heading for in flight counts too. |
| `memory_close` | tracked work finished | Takes the matching line out of In flight, adds a pointer under Recently touched, and writes the `LOG.md` entry, in one action. The evidence is required and checked when it is written: a path in the project that exists, a commit in its repository, a link, an ID from `FAILURES.md` or `MEMORY.md`, or the user's words in quotes. It needs the governance CLI and `.memory/`; without them it says what to do instead. |
| `memory_check` | weekly checks | Runs `doctor` when the governance CLI and `.memory/` are there; otherwise runs `scripts/health_check.py` and `scripts/reconcile.py` when they exist. Those are the project's own scripts, so this tool runs code. It runs one only when this server is the copy in that project's `scripts/` and the script is a copy some wallaby-memory release shipped, or when `WALLABY_MEMORY_TRUST_SCRIPTS=1` is set: approving the server in a client approves that file, not what a repository put next to it. Otherwise `doctor` comes from the CLI shipped with this server, and the answer names each script it did not run and why. It writes nothing. |
| `memory_status` | identity and upgrades | Reports the writer in `identity`, plus versions, counts and the memory budget. If the handshake lacks a specific client name, the server checks the parent processes and then the environment. `WALLABY_MEMORY_ACTOR` overrides detection. |
| `memory_lookup` | search before building | Use `capability` for `CAPABILITIES.md`, `map` for `MAP.md`, `goal` for goals in `MEMORY.md` or `docs` for documents in `INDEX.md`. Every query word must appear in the row. It also takes `status`, `limit` and `detail`. Read-only. |
| `memory_route` | before and after a change | Returns the route card as JSON: capabilities to reuse, files to register, map components, events and surfaces, the tier, and the premises the changed paths depend on. About 2 KB. Read-only. |
| `memory_section` | read what locate found | Not in `--tools all`: name it to expose it. Reads the section under `heading`, or up to `max_lines` lines from `start_line`: at most 400 lines and 24 KB a call; if there is more, the answer gives the line to continue from. It gives the file's fingerprint for `memory_changes`. Only text files inside the root; `.memory/`, `.git/` and files named like secrets or credentials are refused: names with secret, credential, password, private key, API key or access key, `.env` and `.env.*`, `.netrc`, `.npmrc`, `.pypirc`, `.pgpass`, `id_rsa` and the other SSH key names, key files such as `.pem`, `.key`, `.p12`, and names that pair token with a kind or a service, such as `access_token`, `accessToken` or `github_token`. A plain `tokens.md` is still read. Files over 8 MB are not read. What it reads is not redacted, so keep keys out of the memory files. Read-only. |
| `memory_changes` | before you deliver | `memory_read` gives each file's fingerprint. Hand back the files the task read with the fingerprints you saw, and it says which changed since, so you do not act on a stale read. A file that changed while a read was running gets a fingerprint that matches nothing, so it shows as changed. With `files` alone it takes the fingerprints now. Paths outside the root are refused. Read-only. |

`memory_lookup` and `memory_route` run the governance CLI with `--json` and return its output; they hold no logic of their own. They use `scripts/memory_governance.py` 1.4.3 or newer under the root when this server is the copy in that `scripts/` folder and the CLI is a release copy, or when `WALLABY_MEMORY_TRUST_SCRIPTS=1` is set. Otherwise they use the copy in `extras/memory-governance/` beside this server, so a server you start against someone else's project never runs that project's code. Without either, they say how to install it.

Every write is redacted first: private keys; API keys in the common formats (`sk-`, Stripe, GitHub, AWS, Google, Slack, Brevo, Telegram bots); bearer tokens; `password=` and `secret=` values of any length, and the same written in Chinese or with a full-width colon; `token=` and `api_key=` values of 8 characters or more; emails; IPv4 and IPv6 addresses; and the user name in a home-directory path. A key shape needs a boundary before it, so a word such as `risk-assessment-for-q4` stays as it is. The boundary counts letters, digits and `_` only, so a key or an IP address written up against Chinese text is still caught. Phone, ID card and bank card numbers are not redacted.

In a project with a `.memory/` directory, `memory_propose`, `memory_note`, `memory_now` and `memory_close` go through the governance CLI's `write` command. The CLI checks the line, puts it in the right place, and records the write in `.memory/events.jsonl` under the name your MCP client sends when it connects. In a project without `.memory/`, the three tools write the files themselves and create nothing else. They take a lock first, so two servers writing at once do not lose a line, and each write replaces the file in one step. Once the project has a domain, the CLI refuses a note or a NOW.md line whose text does not say which domain it belongs to, and lists the domains. End the text with ` · domain: <id>`, or ` · domain: none` for work that belongs to no domain. To number a line, pass `take` to `memory_note` or `memory_propose` with a series such as `D`. The CLI takes the next free ID under its lock and puts it in front. A new ID typed into the text is refused, since it may be another agent's next number. `take` needs `.memory/`.

## Look up a draft

Pass the paths you changed to `memory_note` or `memory_close`. In a project with `.memory/` and the 1.5.5 governance CLI, the server can attach the model and reasoning setting to that revision.

```json
{"text":"Drafted the plan","files":["docs/plan.md"]}
```

The client can supply `model` and `reasoning_effort` in `tools/call` metadata under `_meta`. These optional fields take precedence over the same arguments to `memory_note` and `memory_close`. Each call stands alone. The server never fills a missing setting from a previous call or from the defaults it inherited at startup.

Use `memory_lookup` with these arguments to see the [document history](../memory-governance/README.md#document-history).

```json
{"registry":"docs","query":"docs/plan.md","detail":true}
```

## Reading in tiers

- **A one-fact read or a small local change**: `memory_read` with `brief: true` and the task's words returns the capability hints, the domains and the status block, without `MEMORY.md` and `NOW.md`. If the hints name something the task may already have, the answer says this is not a one-fact read and asks for the full read.
- **Open-ended or multi-part work**: `memory_read` as usual. Up to 6 KB, `MEMORY.md` comes whole, as before. Past 6 KB, it gives the core sections whole: those whose heading names Active, Rules, Goals, Facts or Red lines, or the same words in Chinese, or the sections you list in `.memory/read.json`:

  ```json
  {"core_sections": ["Facts", "Rules", "Team"]}
  ```

  Every other section is listed by heading, line number and size, so one `memory_section` call, or your own file reader, reads it. Lines in those sections that say "never", "must not" or "do not" come along, up to 20. A section is never cut. A file with no core section, or with nothing but core sections, comes whole. When the core passes 6.5 KB it still comes whole, and the head says by how much, so you can retire lines or let the governance CLI's `split topic` move a section out.
- **Back to the whole file**: `full: true` for one call, or `WALLABY_MEMORY_CORE_SPLIT=0` for the server.

In a zero-model check of two test layouts, 10.4 KB in the three-tier template and 8.9 KB in the quickstart layout with three added sections, the session-start read went from 10.9 KB to 1.8 KB and from 9.4 KB to 4.6 KB. Every fact was either in the read or in a section the read listed. We then ran Pi 1.6.0 with `deepseek-flash` and `deepseek-v4-pro` on a 7.7 KB MEMORY.md, 22 questions asked three times. With the core read, both models answered 66 of 66, as they did with the whole file, and reached the answer in all 42 runs where it sat in a listed section. The cost went the other way. In these one-question sessions the core read cost more, by the cost Pi reports: 44% more on `deepseek-flash` and 16% more on `deepseek-v4-pro`, because the models went on to read the listed sections or the whole file. For `deepseek-v4-pro` the 95% interval runs from 5% less to 39% more. With `memory_section` exposed, the cost was 20% more on `deepseek-flash` and 12% less on `deepseek-v4-pro`. If your model does not read the listed sections, set `WALLABY_MEMORY_CORE_SPLIT=0`.

## Entries

An entry is a block under a heading `### <ID> · <date> · <title>`, the format of `FAILURES.md`, running to the next `##` or `###` heading. `FAILURES.md` counts when it is there; list other files in `.memory/entry_files.json`:

```json
{"files": ["decisions.md"]}
```

With entry files, `memory_locate` answers in this order. The INDEX.md rows, the latest state and the undated lines follow, unchanged. A project without entry files gets only those.

1. Up to three entries that hold every word. They are sorted: current before superseded, then all the words in the title or on one line, then more of the words in the title, then newest first. Each line gives the ID, date, title, status, and `file:line, N lines`, so `memory_section` can read exactly that entry. An ID in the query, such as `F-12`, looks that entry up directly. When the entry was looked up by ID, or three or fewer entries matched, a `later:` line follows it. That line is the newest one in `LOG.md` or its month volumes that names the ID after the entry's date, marked `[takes it back]` when it reverts, rolls back, withdraws or reopens the entry. The status is what was registered; the later line is what happened since. On the entry's own date a line counts only if it takes the entry back or the ID appears twice that day, since the first is usually the entry being logged.
2. Other lines with every word, outside those entries: about 3 KB of them, or `limit` lines.
3. If nothing matched, a plain miss. With `WALLABY_MEMORY_RELAX=1`, a query of two to eight words that matched nothing is answered for the largest group of words that meet on one line or in one entry, but only when exactly one such group exists. The answer starts with `[fewer words]` and names the words it dropped. When several groups tie, it lists them and their counts and picks none. From 1.5.5 it also looks in `NOW.md`, `MEMORY.md` and its topic files, so a project with no entry files gets the same help, and a single Chinese character is not kept as a word of its own.

## Versions

Each core file carries a first-line marker such as `<!-- wallaby-agent-rules 1.0.1 -->`, and the marker changes only when that file changes. The marker keeps the project's old name, so installs from before the rename are still recognized. In 1.5.5 the newest core-file marker is still 1.0.1. `memory_status` compares your files against that format, not against the release number. Release notifications are separate. An install with a pre-1.0 marker (`v1` to `v4.1`) is sent to the L2 upgrade check in [PROMPT.md](../../PROMPT.md), which never overwrites your content.

Agents bind to the tool names, not to the file layout. If the files change shape in a later release, you update this server and leave agent configs alone.

## Updating

The MCP server in 1.5.5 and later checks GitHub for the latest stable release in the background, when it starts and again while it runs. Automatic checks are on by default. They run at most once every six hours across projects for the same OS user. On `memory_read` the server asks the agent to pass on a new version and a link once. A read never waits for GitHub. No update installs itself. A release notice appears as one `[update]` line. `memory_status` reports `release_checks` from disk.

The request sends no project data, memory, or user ID. GitHub sees your IP address. The server saves the setting, versions and times in `~/.wallaby-memory/updates.json`. Run `uvx wallaby-memory updates off` before the first read to opt out, or `uvx wallaby-memory updates on` to resume. Set `WALLABY_MEMORY_NO_NETWORK=1` in the server and CLI environment to block automatic and manual release checks. See the [CLI guide](../memory-cli/README.md#release-checks).

### After you replace the server file

On macOS and Linux the server picks up a new version of its own file that the installer approved. No reconnect is
needed. Run `uvx wallaby-memory upgrade` in the project to see whether `scripts/wallaby_memory_mcp.py` can be replaced,
and `upgrade --apply` to replace it. The installer refuses a server you edited, and records the new file's SHA-256 in
`~/.wallaby-memory/reload/`, outside the project. The next request is then answered by the new code, in the same process
and over the same pipes, and the reply carries one line saying so. The server tries the new code first and runs only the
bytes it checked. Code that does not start is left alone and reported in the reply.

Any other change to the file, from `git pull` or from an agent, gets a note to reconnect instead. To reload code you are
editing, start the server with `WALLABY_MEMORY_MCP_HOT_RELOAD_DEV=1`. Your client still runs the file on disk when it
starts, so review changes to `scripts/` before you reconnect. On Windows, and with `WALLABY_MEMORY_MCP_HOT_RELOAD=0`, the
server only says that a reconnect is needed. New tool parameters may still need a reconnect, because some clients do not
refresh their tool list.

```sh
python3 ../hot_reload_test.py   # both servers, started from a temporary copy (macOS and Linux)
```

## Verify

```sh
python3 smoke_test.py   # checks against a live server on temporary projects
```
