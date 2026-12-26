<!-- wallaby-agent-rules 1.5.5 -->
# Wallaby Memory for Command Code

Use `/recall CSV` to find the decision behind an export format and the file where someone recorded it.

## Try it on a sample project

Use a checkout of this repository, Command Code and Python 3.9 or newer. Start in the repository root. The example has a decision about CSV and a field runbook. It contains no customer data.

```sh
cd examples/first-success
cmd --mod ../../extras/command-code/wallaby-memory.ts
```

Run these commands in the chat input.

```text
/recall CSV
/handoff CSV
/memory-check
```

Look for `MEMORY.md:9`. The CSV rule points to `docs/export-decision.md`, so the next person can check why the team rejected XLSX without reading your chat.

## Use it in your project

For one session, start Command Code with `cmd --mod /absolute/path/to/wallaby-memory/extras/command-code/wallaby-memory.ts`. Keep the whole checkout together so the reader can find the Python files.

For a Git project, run `cmd mods add /absolute/path/to/wallaby-memory` from that project. Point it at the root of your Wallaby Memory checkout. A plain folder can lack a project root. In that case, use the one-session option or add `-g` to install for all projects. Run `cmd mods list`, then start a new session or use `/mods reload`. To remove the installed mod, run `cmd mods remove wallaby-memory`.

Open the folder that holds your memory files. If you want to start a new project memory, run `uvx wallaby-memory init --hosts none` there first. This separate setup step writes files. The mod never runs it for you.

| Command | What you get |
| --- | --- |
| `/recall <words>` | The existing Memory MCP lookup, including file and line references for dated hits. Use one to five words. The display reserves space for evidence by showing at most six index rows. |
| `/handoff [topic]` | A note you can copy into another session. It shows up to four active items, two other recent items and three log entries, including monthly volumes. Add a topic to include matching decisions. It reads saved notes only. |
| `/memory-check` | Old entries in `NOW.md`, missing or skipped index targets, recorded open contradictions and pending verification receipts. Missing inputs show as skipped. This check does not infer contradictions from prose. |

## What runs

The three commands return a local message. They do not start a model turn, edit memory, copy text to the clipboard or run a background service. Review the note before sharing it. The host can retain displayed text in its session history.

Each command starts Python once, with a ten-second timeout. The mod looks for `python3` on PATH (`python.exe` on Windows) outside the project. It uses the Python files in this checkout, including the [Memory MCP reader](../memory-mcp/), [governance checks](../memory-governance/) and [health checks](../../templates/health_check.py). It never runs the project's copies of these scripts. The search text goes through standard input.

Use a trusted checkout. The reader filters common secret patterns and terminal controls, but it cannot identify every private detail. Keep secrets out of project notes. A linked primary file, an oversized file or malformed records can stop a check. Open the original file to inspect a shortened result.

## Test

With Node.js 22.13 or newer and Python on PATH, run from the repository root.

```sh
node --experimental-strip-types --test extras/command-code/mod.test.mjs
cmd mods inspect ./extras/command-code/wallaby-memory.ts
```

The tests use the bundled sample and temporary projects. One test initializes a project with the Wallaby CLI, records a decision and a task, then verifies that all three commands leave the files unchanged.
