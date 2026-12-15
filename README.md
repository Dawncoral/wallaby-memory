<!-- wallaby-agent-rules 1.5.3 -->
# wallaby-memory

**AI remembers, you find.** Long-term memory for your coding agent in plain Markdown files, and a map of the project for you.

[![CI](https://github.com/Dawncoral/wallaby-memory/actions/workflows/quickstart.yml/badge.svg)](https://github.com/Dawncoral/wallaby-memory/actions/workflows/quickstart.yml)
[![Version](https://img.shields.io/badge/version-1.5.3-blue.svg)](CHANGELOG.md)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/Dawncoral/wallaby-memory/badge)](https://scorecard.dev/viewer/?uri=github.com/Dawncoral/wallaby-memory)

<img src="docs/tell-it-once.gif" width="792" alt="An animation. From Monday to Thursday you tell your coding agent the same thing, more sharply each day: use CSV for exports, not XLSX. On Friday, with wallaby-memory, the agent answers: Using CSV, as decided on Jan 5, and cites MEMORY.md.">

```bash
uvx wallaby-memory init      # with uv
npx wallaby-memory init      # with Node.js; also needs Python 3.9 or newer
```

<img src="docs/demo.svg" width="792" alt="A run of uvx wallaby-memory init in a project that uses Claude Code and Cursor. It creates the memory files, adds the wallaby-memory server to .mcp.json and .cursor/mcp.json, and ends with Doctor: PASS.">

- **Memory the agent reads every session**: `MEMORY.md` for facts, decisions and rules, `NOW.md` for work in flight, `INDEX.md` as the map of the project, one dated line per fact.
- **One server in every client the project uses**: Claude Code, Cursor, VS Code, Codex, Gemini CLI and eight more, each through its project-level config.
- **Checks that need no model**: `doctor`, the health check and the weekly reconcile run offline, with no API key.

Chinese edition: [README.zh-CN.md](README.zh-CN.md) / [PROMPT.zh-CN.md](PROMPT.zh-CN.md). Called wallaby-agent-rules before 1.5.0; the old GitHub address sends you here.

## What `init` does

Run it at your project root. It creates the memory files and the governance CLI, copies the Memory MCP server into `scripts/`, and adds a `wallaby-memory` entry to the project-level config of each client the project uses: Claude Code, Cursor, VS Code, Codex, Gemini CLI, Pi, Kimi Code, OpenCode, Kilo Code, Kiro, Factory Droid, Devin or Amp. Antigravity gets one when you ask with `--hosts antigravity`. It ends with `Doctor: PASS`. It never writes a user-wide config and never overwrites an existing file or entry. Most clients then ask you to approve the project's server once; the tool names that step for each client. Details: [extras/memory-cli/](extras/memory-cli/).

**In a repository you did not write**, treat `scripts/` and the client configs as code: an MCP entry tells your client to run a program. `init`, `connect` and `doctor` run or wire the four scripts in `scripts/` only when each is a copy that a wallaby-memory release shipped. Otherwise they list the files and stop until you have read them and run again with `--trust-scripts`, which covers that run only. The Memory MCP server runs a project's scripts only when it is that project's own copy in `scripts/`, or when `WALLABY_MEMORY_TRUST_SCRIPTS=1` is set. The CLI and the server never read or write through a link that leads out of the project.

The packages on PyPI and npm are built and published by [`release.yml`](.github/workflows/release.yml) from a release tag, and each file carries a provenance attestation that names that workflow. To report a security problem, see [SECURITY.md](SECURITY.md).

## Start with a passing demo

```bash
git clone https://github.com/Dawncoral/wallaby-memory.git
cd wallaby-memory

# 1. Run the fictional example without touching a project
python3 extras/memory-governance/quickstart.py demo

# 2. Initialize your project; existing files stay unchanged
python3 extras/memory-governance/quickstart.py --target /path/to/your-project init

# 3. Check the installation
cd /path/to/your-project
python3 scripts/memory_governance.py --target . doctor
```

On Windows, use `python` or `py` in place of `python3` if `python3` is not on PATH. To check the repository itself, `python3 run_tests.py` runs every test suite and demo that CI runs, with no model, key or network.

The demo ends with **`Doctor: PASS`** after it recovers a decision, locates its source, and catches a stale status. It needs no model, API key, network, or git history.

## Make your first real lookup

Ask the agent in your project to record one real decision and its source. If your setup proposes new memories for approval, approve that entry. Then start a fresh session and ask:

```text
What did we decide about <topic>? Show the source entry.
```

Check that the answer names the memory entry or linked source document. An absent decision must return an honest miss, not a widened search. For an optional Memory MCP connection, run:

```bash
python3 extras/memory-governance/quickstart.py --target /path/to/your-project mcp-config --print
```

See [the quickstart](docs/quickstart.md), [client setup](docs/clients.md), and [troubleshooting](docs/troubleshooting.md).

## What the benchmark measures

LongMemEval-S asks 500 questions, each about a long history of chats with one user. Our kit writes each history into one Markdown file, one dated entry per chat, and lets the reader model search it with the Memory MCP's two read tools: `memory_locate`, then `memory_section`. So the benchmark measures the read side, finding a fact in a long file by its words. It does not measure the write side, which most of this repository is about: what goes into `MEMORY.md`, the closeout, the weekly checks.

- **Rerun it yourself, raw files included:** on 2026-12-10, with Claude Opus 5.5 as the reader and Kimi K3.1 Pro as the judge with the official judge prompts, the run scored **482/500 (96.4%) on the first pass**. After the reader answered its 18 misses once more, 494/500; in two of those 12 passes the judge changed its mind, not the reader. Widening was on; see [Limits](#limits). One run, about $44 at list prices. Kit, answers and judge records: [`extras/benchmarks/longmemeval/`](extras/benchmarks/longmemeval/).
- **Published earlier:** 96.0% with Kimi K3.1 Pro as the reader and GPT-4o as the judge, after two rounds of retries on missed questions, with an earlier version of the read tools. Its raw files are not in this repository. In the same work, a 162-question control put each question's whole history in the prompt instead; reading through the tools cost 84% less at Moonshot list rates. [Method and limits](https://wallabytoken.com/blog/p/longmemeval-s-kimi-k31-pro).

The two runs differ in reader and judge, so they are not a like-for-like pair. The offline demo above is a smoke test, not the benchmark.

## Limits

- **Lookups match words, not meaning.** `memory_locate` returns lines that hold every word of the query, ignoring case. There are no embeddings and no ranking model, so a synonym or a paraphrase misses. Chinese and Japanese text is not split into words: a query word must appear as written. A query that matches nothing says so. With `WALLABY_MEMORY_RELAX=1` it answers for fewer words and names the words it dropped. The benchmark runs had this on; the default has it off.
- **The rules are instructions; the checks come after.** The entry file tells the agent when to read and write memory, and nothing forces it to. `doctor`, the health check and the weekly reconcile are deterministic and catch the drift afterwards.
- **One project on one machine.** Several agents can share a project. IDs and the event log do not coordinate across machines.
- **The optional layers are big.** The core is an entry file and a few Markdown files. The governance CLI is one file of about 5,800 lines and the MCP server one of about 2,000, both standard library only, and both can be skipped.
- **Made by an inference provider.** Wallaby sells LLM inference. The memory tools need no Wallaby account and make no network calls; they work with any model. Only the benchmark kit calls a model, the one you point it at.

## The 30-second version

We use this system on our own projects. As of October 2026 it has caught 45 logged memory failures — each dated, sourced, and turned into a rule or a scan you can see in this repo ([the failure taxonomy, with receipts](https://wallabytoken.com/blog/p/ai-memory-benchmarks-wrong-thing.html)).

| Before | After |
|---|---|
| Fifty messages in, the AI's memory starts to rot — settled decisions get relitigated, file names get invented, and you stop trusting it. | `MEMORY.md`: one dated, sourced line per fact. On any conflict the file wins — flagged to you, never silently resolved. |
| "Where was that file?" — two weeks later, nobody knows. | `INDEX.md`: one line per file, always current. A lookup, not a search. |
| The project root slowly fills with scratch and build leftovers. | `python3 scripts/health_check.py` flags the clutter in seconds, weekly. |
| "Which version is live right now?" — the answer lives in someone's head. | `## Code & releases` section: the current version is a dated memory fact; releases and rollbacks get logged with commit references. |

## Get started — pick a path

Both paths are one prompt you paste to the AI working in your project. Full text lives in [PROMPT.md](PROMPT.md).

**🚀 One-click, ~30 seconds** — all defaults (solo developer, code project, trust-building mode on), zero questions:

```
Fetch https://raw.githubusercontent.com/Dawncoral/wallaby-memory/main/PROMPT.md
and follow its "L0 — One-click install" section in this project.
```

**🎯 Custom, ~2 minutes** — the AI asks you 9 short questions (tool, code or not, project size, solo/team, chat volume, record style, tidy-up on/off, your ritual words, trust-building on/off), then builds the same system tuned to your answers:

```
Fetch https://raw.githubusercontent.com/Dawncoral/wallaby-memory/main/PROMPT.md
and follow its "L1 — 9-question interview" section in this project.
```

**🧩 Hermes Agent, one command** — the whole system as an installable skill:

```
hermes skills install Dawncoral/wallaby-memory/skills/agent-memory-rules
```

**🛠 Governance pack, ~1 minute** — optional conduction, premise checks, contradiction history, and verification receipts:

```
python3 extras/memory-governance/memory_governance.py --target /path/to/your-project init
cd /path/to/your-project
python3 scripts/memory_governance.py doctor
```

Can't fetch URLs? Open [PROMPT.md](PROMPT.md) and paste the section directly — it's plain text.

## What you get

| File | Job |
|---|---|
| `AGENTS.md` (or `CLAUDE.md` / `.cursorrules`, per your tool) | Entry point — tells the AI to read its memory every session |
| `MEMORY.md` | Long-term memory: permanent facts, decisions, iron rules |
| `NOW.md` | Current state: work in flight, recently touched |
| `INDEX.md` | The project map: one line per file — first version generated by scanning your project on the spot. Scope: documents and knowledge files; code is tracked by git and your changelog, not duplicated here |
| `scripts/health_check.py` | Zero-dependency weekly check, ten scans: stray root files, build artifacts, index drift both ways, stale entries, entry-file size walls (bytes/lines/tokens, CJK-aware), undated facts, MEMORY.md budget with demote candidates, secrets hygiene, commit silence |
| `scripts/reconcile.py` | Zero-dependency weekly audit, two scans: log entries that claim "done" while NOW.md still lists the work in flight, and "done" claims with nothing to verify against |
| Trust-building mode (default on) | For the first two weeks, new long-term memories are *proposed* for your approval before they become permanent — you watch what the AI chooses to remember before letting it write freely |
| Code & releases (code projects) | The current released version is a dated memory fact, updated the moment it changes; every release, migration, or rollback gets logged with its commit reference |

The moment installation finishes, you watch the AI scan your project and hand you the first `INDEX.md` — "you find" delivered on the spot.

**New in 1.4.6**: a targeted read-only fast path lets an agent answer one explicit fact, status, or numbered record by locating it and reading only its owning section, capped at two reads. Open-ended work keeps the stable MEMORY.md + NOW.md prefix. High-risk work adds the relevant permissions, red lines, SOP, evidence, and human approval; risk alone does not force a full memory read. Existing memory files need no migration. See the [changelog](CHANGELOG.md).

**New in 1.4.5**: an offline first-success package installs and checks a complete example without a model or API key. Rules that several agents share live in one source block, and `rules sync` copies them into each agent's entry file, so `AGENTS.md`, `CLAUDE.md` and the rest cannot drift apart. `doctor` reports any copy that has. `memory_read` ends with a short status block, so an agent starts work with one call. The Memory and Skill Forge MCP servers reload updated code on macOS and Linux; older processes need one reconnect before that feature is available.

**New in 1.4.4**: fewer entry points and the latest state in one lookup. `doctor` runs every check, including the weekly scripts. `memory_locate` returns a topic's newest lines from NOW.md, MEMORY.md, and LOG.md, so an agent checks before it calls anything done. An optional PROFILE.md keeps how to work with the user, filled only with the user's own words and their yes. Goals get IDs that work can point to. See the [changelog](CHANGELOG.md).

**New in 1.4.3**: the [governance pack](extras/memory-governance/) closes the loop. `route` prints a card of about 2 KB for a change: what to reuse, which map components it touches, which surfaces to update, the tier, and only the premises the changed paths depend on. `audit` finds unregistered capabilities and dead entries, `map sync` keeps a generated block in MAP.md current, and `split` moves finished LOG.md months into volumes. MEMORY.md and INDEX.md splits wait for your confirmation, and every split can be rolled back. `audit` also measures the instructions your agents load against a baseline it records on the first run, and points out rules repeated across files; it only reports. An optional [memory MCP server](extras/memory-mcp/) opens the same files to agents that never load the entry file, with nine tools and 38 smoke checks. A change now takes two commands: `route --record` before it and `verify` after it. `write` adds one checked line to a memory file and leaves every existing line as it is. `events` logs each write with the agent that made it, and `id` gives each decision, failure, and receipt a number that no other agent on the machine can take. The upgrade from 1.4.0, 1.4.1, or 1.4.2 replaces the CLI and leaves every other file as it was.

**New in 1.4.2**: lossless governance CLI upgrades. `upgrade` defaults to a dry run, refuses downgrades, and `--apply` replaces only the CLI after a backup. The new CLI must start and report the expected version, or the original is restored. Memory files, configs, receipts, and all other project files stay untouched.

**New in 1.4.1**: [Weekly reconciliation: a creation guide](extras/memory-governance/WEEKLY_RECONCILE.md) turns the checks into a repeatable review: scope, mechanical scans, a small semantic sample, premise and contradiction review, finding owners, and a one-page report template.

**New in 1.4.0**: [Memory governance](extras/memory-governance/) turns change propagation into an executable check. Nine event types map changes to required surfaces, premise failures return nonzero exit codes, contradiction history stays append-only, and impact receipts cannot verify while old references or unread files remain. The three optional templates [MAP.md](templates/MAP.md), [CAPABILITIES.md](templates/CAPABILITIES.md), and [FAILURES.md](templates/FAILURES.md), plus [ten sanitized failure examples](examples/FAILURES.example.md), make the system easier to hand over. The closeout procedure now writes LOG.md and NOW.md in the same action. Existing installs stay valid; adopt each addition separately. See the [1.3-to-1.4 upgrade card](upgrade/1.3-to-1.4.md).

**New in 1.3.0**: Skill Forge — the same governance idea, one layer up. The memory system governs what your AI *remembers*; [Skill Forge](extras/skill-forge/) governs what it *does*: a skill gets derived from requirements with a high-stakes checklist, generated to a measured spec, and kept honest by a failure ledger the skill itself writes to. Three forms, one protocol — MCP server, paste-ready prompt pack, installable skill. Nothing changes inside your project; it is a standalone toolkit under `extras/`.

**New in 1.1.0**: three hygiene additions, each answering a failure mode we logged using this system on our own projects: MEMORY.md aging (past the soft wall of ~150 dated lines or ~8k est. tokens, CJK-weighted, so a Chinese MEMORY.md hits the same wall — facts idle 30+ days move to LOG.md at closeout; silent below the wall), a secrets-hygiene scan that catches tracked credential files and common key patterns while ignoring placeholders (a reminder, not a safety net — the real defense is the habit of keeping keys out of git), and commit-silence detection (a git commit with no matching record in NOW.md/LOG.md gets flagged). Plus: INDEX.md's scope is now explicit (documents and knowledge files; code is git's job), and `extras/pre-commit.sample` ships as an optional hook for those who want enforcement anyway. It stays a sample on purpose: detection plus the closeout rhythm is the system; a blocking hook gets bypassed (`--no-verify`) the first time it annoys.

**New in 1.0.0**: the code-version memory module (mounted conditionally — the interview asks whether your project involves code and only adds it if yes), a full Chinese edition ([README.zh-CN.md](README.zh-CN.md) / [PROMPT.zh-CN.md](PROMPT.zh-CN.md)), and a renumbering to semantic versioning (earlier v1–v4.1 iterations are folded into 1.0.0).

**New in v4**: trust-building mode (approval-gated memory writes for the first two weeks — default on, one question in the interview, expires on its own), a tool-integration matrix with per-tool cards ([templates/integrations/](templates/integrations/)), and versioned GitHub Releases from now on.

New in v3.1: the **reconcile audit**. `python3 scripts/reconcile.py` diffs the dated log against current state — when the log says "shipped" but NOW.md still shows the work in flight, or a "done" points at no evidence, it says so. Write discipline always loosens; the audit is what catches it.

New in v3: the **closeout ritual**. Say "wrap up" and the AI triages everything the session produced — into long-term memory, the dated log, current state, or the bin — then checks what drifted from the plan. Memory stays true because someone closes. See the **L3** prompt in [PROMPT.md](PROMPT.md).

## Works in your tool

The entry file is the integration: each tool reads its own, so the memory files work with no plugin and no server, and the setup interview picks the right file for you. The [Memory MCP server](extras/memory-mcp/) that `uvx wallaby-memory init` wires in is optional. It serves the same files to agents that never load an entry file and adds the lookup tools; `quickstart.py init` sets up the files without it.

| Tool | Entry file | Notes |
|---|---|---|
| Claude Code | `CLAUDE.md` | Read at every session start; `/memory` opens it for quick edits |
| Codex | `AGENTS.md` | Native convention |
| Cursor | `AGENTS.md` | Native support; keep memory here rather than splitting into `.cursor/rules` |
| GitHub Copilot | `AGENTS.md` | Native support; `.github/copilot-instructions.md` also honored if present |
| Hermes | `AGENTS.md` | Native; chained from git root to working directory; also installable as a hub skill |
| OpenHands | `AGENTS.md` | Native — its system prompt tells the agent to maintain this file |
| Gemini CLI | `GEMINI.md` | Primary file; a one-line pointer to `AGENTS.md` also works |
| Anything else | `AGENTS.md` | The cross-tool convention; check your tool's docs |

Per-tool gotchas and a 30-second self-check for each: [templates/integrations/](templates/integrations/).

## How it works (four sentences)

1. The entry file makes the AI read `MEMORY.md` + `NOW.md` for open-ended work. One explicit read-only fact or record can instead be located and read in its owning section — at most two reads. Missing evidence, conflict, a broader question, or action work exits this fast path; high-risk work adds the relevant permissions and red lines, not an automatic full read.
2. `INDEX.md` turns "find me X" from a search into a lookup, and every new file is registered the moment it's created.
3. A weekly health check catches drift — stray files, artifacts, unregistered docs — before the mess compounds.
4. A weekly reconcile audit catches the other kind of drift: the gap between what the log claims and what the state file shows.

Everything is plain Markdown you can read, `git diff`, and edit. No vector store, no service, no lock-in.

## What this costs to run

For open-ended work, `MEMORY.md` and `NOW.md` form a stable prefix that benefits from prompt caching. The single-record fast path avoids loading that prefix when only one explicit fact is needed; it does not change the worked example below.

The worked example, on Kimi K3 at Moonshot's list prices of 2026-11-05. A healthy `MEMORY.md` sits under the ~8k-est-token soft wall the health check enforces, so call the whole prefix 10k tokens. 100 calls a day puts 30M prefix tokens through the meter each month: $90.00 at $3.00 per million input tokens without a cache, $9.00 at $0.30 per million when the cache hits. An unchanged prefix re-reads cheap; an actual memory edit bills at full input, once.

## Updating

Already using this? Paste the **L2 — Upgrade check** prompt from [PROMPT.md](PROMPT.md) to your AI. It detects your version (via the first-line marker comment or file fingerprints), then proposes an incremental upgrade list — you approve item by item. **Your content is never overwritten.** Every version ships as a GitHub Release with migration notes — watch the repo to get notified. Version history and migration steps: [CHANGELOG.md](CHANGELOG.md); the one-page card for moving from pre-1.0 versions: [upgrade/pre-1.0.md](upgrade/pre-1.0.md).

## Roadmap

Shipped so far: the closeout ritual, the deeper health check (ten scans: drift, budgets, aging, secrets hygiene, commit silence), the reconcile audit, trust-building mode, tool integrations, the code-version module, the Chinese edition, file-based memory governance, and a checked write path with an event log and ID counters. The open drop covers one project on one machine: a write through the CLI names the agent that made it, and IDs do not collide. Memory discipline for teams and for agents on several machines belongs to the commercial layer, along with architecture review and managed oversight; see [COMMERCIAL.md](COMMERCIAL.md). Numbering is semantic from 1.0.0 on; earlier iterations (v1–v4.1) are folded into it. See [CHANGELOG.md](CHANGELOG.md).

## Also in this repo

- [`templates/`](templates/) — NOW / INDEX / LOG templates, optional MAP / CAPABILITIES / FAILURES / PROFILE templates, and the health check and reconcile scripts, ready to copy.
- [`templates/integrations/`](templates/integrations/) — per-tool cards: entry file, gotchas, 30-second self-check.
- [`extras/memory-governance/`](extras/memory-governance/) — conduction, premise checks, contradiction history, verification receipts, change routing, registry audits, map sync, memory and domain splits, checked writes, an event log, and ID counters through one zero-dependency CLI.
- [`extras/memory-cli/`](extras/memory-cli/) — the one-command setup behind `uvx wallaby-memory` and `npx wallaby-memory`: memory files, the governance CLI, the Memory MCP server and project-level client configs in one step, with a handshake check and `restore`.
- [`extras/memory-mcp/`](extras/memory-mcp/) — the same memory files as an MCP server: read, look up, propose, log, search capabilities, and route a change, with writes redacted and proposals kept out of MEMORY.md.
- [`examples/growing-project/`](examples/growing-project/) — two agents share one project's memory for a month. The CLI nominates the directory one of them kept changing on its own, and `apply --confirm` promotes it to a domain. From then on, `memory_read` hands the domain's doc and recent lines to the next agent that touches it. Offline, one command.
- [`extras/benchmarks/longmemeval/`](extras/benchmarks/longmemeval/) — rerun LongMemEval-S with the Memory MCP's two read tools: prepare the questions, answer with your own API key, judge with the official prompts, and report the first-pass and retry scores.
- [`skills/agent-memory-rules/`](skills/agent-memory-rules/) — the whole system packaged as an installable agent skill (SKILL.md + both check scripts), for Hermes and any SKILL.md-compatible tool.
- [`extras/skill-forge/`](extras/skill-forge/) — Skill Forge: lifecycle governance for the skills themselves. Requirement derivation, generation to a measured spec, a failure ledger, an optimize loop — as an MCP server, a prompt pack, or a SKILL.md-compatible skill.
- [`upgrade/`](upgrade/) — one-page upgrade cards between versions.
- [`COMMERCIAL.md`](COMMERCIAL.md) — commercial licensing: what's free, what needs a license, how to reach us.
- [`README.zh-CN.md`](README.zh-CN.md) / [`PROMPT.zh-CN.md`](PROMPT.zh-CN.md) — the Chinese edition.
- [`templates/v1/`](templates/v1/) — the v1 starter templates: an `AGENTS.md` with a token budget and a three-tier `MEMORY.md`. They still work; `init` sets up the current layout instead.
- [`examples/`](examples/) — filled-in MEMORY / NOW / INDEX examples, plus ten sanitized composite failure entries.

## Who built this

Wallaby Token (WALLABY DATA PTY LTD, ABN 90 701 729 964) provides inference-as-a-service for curated large language models. This memory system runs our own project daily — not advice we sell, but infrastructure we depend on. Nothing here needs a Wallaby account. More about us: [wallabytoken.com](https://www.wallabytoken.com).

## License

[Apache License 2.0](LICENSE). You may use, change and ship it, in commercial products too; keep the [NOTICE](NOTICE) file with the copies you pass on. The license does not cover the Wallaby name or logo. For support, and for the parts that are not in this repository, see [COMMERCIAL.md](COMMERCIAL.md).

Releases up to 1.5.2 keep the license they shipped with: MIT with the Commons Clause from v4.0.1, plain MIT before that.
