<!-- wallaby-agent-rules 1.5.5 -->
# Changelog

All notable changes to wallaby-memory, called wallaby-agent-rules before 1.5.0. This project versions by marker comment: every user-facing file carries a first-line `<!-- wallaby-agent-rules vX -->`, and the marker keeps the old name.

## 1.5.5 — 2026-12-17

**The Memory MCP server now says when a new release is out, and the memory tools work in Chinese.** Tracked work closes with checked evidence, NOW.md lets old lines go, new IDs come only from the tool, a key reaches a command without being printed, `memory_read` brings PROFILE.md, the event log names the agent that wrote, and a document's versions keep the model the agent reported. A running server reloads only code the installer approved, and every writer takes one lock that the operating system holds, splits included. The Memory MCP server is now 0.5.8. Most of these changes come from an outside test in Chinese, outside code reviews, and from comparing this repository with the memory system we use ourselves. The memory files that `init` writes are the same as in 1.5.4. The one exception is a sentence in the entry file's Closeout section.

- **Release notices, on by default.** Before, an installed copy heard of a new version only if someone watched the repository. Now the server asks GitHub for the latest stable release in the background, when it starts and again while it runs, at most once every six hours for each OS user. When a newer one is out, `memory_read` starts with one `[update]` line for the agent to pass on, once per version. A read never waits for GitHub. The request carries no memory, project path or user ID; GitHub sees your IP address. The server keeps its setting, the versions and the times in `~/.wallaby-memory/updates.json`, and it never installs anything. `wallaby-memory updates status` shows the setting, and `updates off` and `updates on` switch it. `updates check` asks GitHub now and compares the project's scripts with the CLI. `WALLABY_MEMORY_NO_NETWORK=1` on the CLI and the server blocks both kinds of check. The [CLI guide](extras/memory-cli/README.md#release-checks) says what the check sends and stores.
- **Redaction reads Chinese.** The write tools in the Memory MCP server and the governance CLI now blank a password written after the Chinese words for password with a colon or with the word for "is", or after a full-width colon. The value stops at Chinese punctuation, so the rest of the sentence stays. Keys and IP addresses written up against Chinese text are caught too. Python's `\b` treats a Chinese character as part of a word, so the boundaries now count only ASCII letters, digits and `_`. Phone, ID card and bank card numbers are still not redacted, and the README says so. Skill Forge's ledger redaction has the same fix, as Skill Forge 1.1.1.
- **`memory_close`, with evidence that is checked.** The new tool takes the matching line out of NOW.md's In flight section and adds a pointer under Recently touched. It writes the LOG.md entry in the same action. The governance CLI's `write close` already did this. Both now require evidence and check it when they write. It can be a path that exists in the project, a commit in its repository, a link, an ID from FAILURES.md or MEMORY.md, or the user's words in quotes. "Looks done" is refused. We close work this way in our own memory system. The open version had no such check on the write side.
- **New IDs come from the tool.** A write whose text starts with a new ID, such as `D-007 · Use Postgres`, is now refused. That number may be another agent's next one. Add `--take D`, and the tool takes the next free ID under its lock and puts it in front. An ID that `id take` returned goes in with `--id D-007`. An ID the files already hold is a reference and goes through. So is an ID later in the text, and a prefix that is not one of your series. `memory_note` and `memory_propose` accept `take`, and `write propose` accepts `--take` and `--id`. `id audit` also names the highest ID written above a series' counter, since nobody took it. Our own memory system has checked new numbers when it writes since November. The open version noticed a repeated ID only afterwards, in `id audit`, and only for failures, contradictions and premises.
- **NOW.md lets old lines go.** Its header has always said that anything idle for 30 days leaves at the next update, but an agent had to remember to do it. Now `write now` and `write close` drop Recently touched lines dated more than 30 days before the entry, in the same write. Each such line is a signpost: `close` wrote its LOG.md entry, and git keeps the rest. In flight lines are never dropped, because open work should leave only through `close`, with evidence. `memory_read` leaves dated NOW.md lines older than 30 days out of what it shows. It counts them and names the first three In flight ones. `memory_locate` still finds them. Our own memory system has let old state go since November. Its open items became status events, and what a session reads at start is computed from them. Its current-state file went from over 30 KB, past its limit, to under 16 KB and has stayed there.
- **`key run` hands a key to one command.** A key an agent reads by hand lands in its transcript and can travel from there into summaries and memory files. `key run openai.txt --purpose "price check" -- python3 check.py` reads `.credentials/openai.txt` and passes it in an environment variable. It never prints the key. Each use is recorded in `.memory/events.jsonl` first, with the name, the purpose and the actor, never the value. It refuses a key file that git tracks or does not ignore. This is a record and a habit, not a lock; the README says how to add a lock in the agent's permissions. We have taken keys through one recorded command since October. The open version adds the environment variable, so the key is never printed.
- **The event log knows which agent wrote, with nothing to set up.** A command an agent starts is logged under that agent. The CLI reads `AI_AGENT`, the variable [vercel/detect-agent](https://github.com/vercel/detect-agent) reads first, then a variable of the agent's own, such as `CLAUDECODE` or `CODEX_THREAD_ID`. `--actor` and `WALLABY_MEMORY_ACTOR` still win. A host that sets neither is found by its session variables, such as `TRAE_AI_SHELL_ID`, when they point to one host, and the session IDs are never recorded. When variables of two agents are set, the write stays under `cli`. `events whoami` and `memory_status` say who the next write would come from and how that was found. Before, these writes said `cli` unless you set `WALLABY_MEMORY_ACTOR`.
- **One agent, one name.** An agent's MCP client sends one name and its shell another. The log keeps one name per agent, such as `claude` for both `claude-code` and `claude-code_2-1-347_agent`, and records the name it came in as under `via`. An unknown name is kept as it came, and a missing one is a one-line pull request to `KNOWN_AGENT_NAMES` or `AGENT_ENV_MARKERS`. The name only says who wrote; it grants nothing.
- **`events who`** lists each agent with its event count, the dates it was first and last seen, and the names it came in as. It flags names it does not know. `events list --actor` finds an agent under any of its names, older events included. The log is never rewritten.
- **A document's versions keep the model that wrote them.** `write log`, `write close`, `memory_note` and `memory_close` take the files a delivery changed and the model that changed them, with an optional reasoning effort. For each file that INDEX.md lists, the event records its SHA-256, the model, the effort and where the report came from: the call's MCP `_meta`, its arguments, `WALLABY_MEMORY_MODEL`, or a model variable of the host. `lookup --registry docs`, or `memory_lookup` with `registry: docs`, shows the report for the file as it is now. With `detail` it adds up to five earlier versions. Delivering the same bytes again keeps the first report. This is what the agent reported, not proof of what ran. The documents and INDEX.md are never changed, and `WALLABY_MEMORY_PROVENANCE=0` turns the reports off. See [document history](extras/memory-governance/README.md#document-history).
- **`memory_read` brings PROFILE.md.** The server never read it before. A profile kept current with `harvest` and `confirm` reached an agent only when something told the agent to open the file. A full read now adds the profile's dated lines after NOW.md. The lines under "Always ask me first" come first, up to 1,200 bytes, followed by a count of the rest.
- **NOW.md headings in Chinese.** `write now`, `write close`, `memory_now`, `memory_close` and `reconcile.py` find In flight under its Chinese names, listed as `NOW_IN_FLIGHT` in the governance CLI. The two write commands find Recently touched the same way, under `NOW_RECENT`.
- **`reconcile.py` reads Chinese.** An entry with no Latin topic word now matches an open NOW.md line by the longest run of Chinese characters the two share. The run needs four characters or more, and two must be left once generic words such as the Chinese for performance and optimization are taken out. That list is `CJK_GENERIC` at the top of the script. More Chinese words for finished now count as done. A path is now one topic, so `docs/guide.md` no longer matches an open line about `docs/other.md`. Two Chinese words joined by a slash are not a path. The report counts log lines whose date is not written `[YYYY-MM-DD]`, since it cannot audit them. It also says when NOW.md has no In flight section.
- **`health_check.py` finds more.** It checks a bare path in the first cell of an INDEX.md table, not only paths in backticks. It finds a password written out after `password=` or its Chinese equivalent, and a key written up against Chinese text. It also lists MEMORY.md lines that read like current state, such as "this week" or "for now", in English or Chinese. That list is a note and does not count as a finding.
- **`memory_locate` folds full-width text.** Full-width letters and digits match their ASCII forms. With `WALLABY_MEMORY_RELAX=1`, a query that matches nothing anywhere is answered for fewer words across NOW.md and MEMORY.md too. A project with no entry files gets the same help. A single Chinese character is not kept as a word on its own. On the benchmark's layout the answers are the same as in 1.5.4. The tool's query description now asks for one to five short words, not a whole question.
- **`profile harvest` handles Chinese quotes again.** 1.5.4 counted a quote as handled only when it appeared as whole words. That boundary treated Chinese characters as word characters, so a Chinese quote already in PROFILE.md came back at every review. The boundary now applies only where a quote starts or ends with a Latin letter or a digit. The patterns for goals, domains and rule words had the same boundary and the same fix.
- **`converge --out` names the path to use.** A relative path is read from the folder you run in. When it points outside the project, the error now gives the path that works.
- **More rule lines.** `memory_read` lists rule lines from the sections it does not show. The list now includes rules that say what must happen, such as must or always, in English or Chinese, not only rules that forbid. The governance CLI's rule audit already counted both.
- **The entry protocol asks for evidence.** It changed in PROMPT.md, in the skill and in the entry file that `init` writes. Tracked work closes with evidence, through `write close` or `memory_close` where they are installed. Lookups use one to three short words, and other words after a miss. PROMPT.md asks for INDEX.md rows with the path in backticks.
- **Reloads run only approved code.** On macOS and Linux, the Memory MCP server and Skill Forge reload themselves when their file on disk changes. Before, any change was enough. Now the Memory MCP server reloads only bytes the installer approved. It tries those exact bytes in a child process first, then switches to them, so a file changed in between is never run. `wallaby-memory upgrade` shows what would change, and `upgrade --apply` replaces the project's Memory MCP server with the installer's copy and records its SHA-256 in `~/.wallaby-memory/reload/`, outside the project. It refuses to overwrite a server you edited. Any other change, from a pull or from an agent, gets a note to reconnect. Skill Forge has no installer step, so it always asks for a reconnect. To reload code you are editing, start the server with `WALLABY_MEMORY_MCP_HOT_RELOAD_DEV=1`, or `SKILL_FORGE_MCP_HOT_RELOAD_DEV=1` for Skill Forge. Your client still runs the file on disk when it starts, so review changes to `scripts/` before you reconnect.
- **One lock for every writer.** The governance CLI and the Memory MCP server take the same lock before they write, and the operating system holds it: `flock`, or `msvcrt.locking` on Windows. Before, a lock was a file that a writer deleted when it looked stale, so two writers could both decide it was stale and write at once. Now a writer that dies frees the lock at once, and lock files stay in place. A project with `.memory/` uses `.memory/write.lock`; any other project gets a lock in a private folder under your home directory, not in the shared temp folder. The empty lock files in `.memory/` stay, so a project that commits `.memory/` should ignore `.memory/*.lock`.
- **A split no longer loses a line written during it.** Cutting LOG.md into month volumes, moving a section to a topic file and splitting off a domain took only `split.lock`, while writes took `write.lock`. A write that landed between the split's read and its replace reported success and was then gone, while `events verify` and `doctor` still passed. An outside review reproduced it. Splits and their rollbacks now take `write.lock` first. So do `rules` and `map` when they write, and `profile import`.
- **Events follow the write they record.** The governance CLI recorded a write's events after it released the lock. Another writer's events could come first, and a process stopped in between left a write with no event. It now records them before it lets go.
- **An interrupted promote is undone.** `write promote` changes MEMORY.md and then PROPOSALS.md. Stopped between the two, it left the fact in MEMORY.md and the proposal still waiting, and a retry added the fact twice. An interrupt now puts both files back. After a killed process, a retry finds the fact already in place and only clears the proposal.
- **A read's fingerprint matches what it showed.** `memory_read` and `memory_section` took a file's fingerprint by reading it again. A write in between gave old text with the new fingerprint, and `memory_changes` then saw no change. The fingerprint now comes from the bytes the read used. When a file changes between two reads in one call, its fingerprint matches nothing, so `memory_changes` reports it.
- **`[says done]` respects rejections and negations.** `memory_locate` marked "Rejected proposal: … completed" and "not done yet" as done, and warned that NOW.md disagreed. A rejected proposal, a line that says not done or not yet, and any PROPOSALS.md line no longer count. When NOW.md and LOG.md disagree, the warning and one line from each now come first, so the 1,536-byte limit cannot drop them.
- **A write without its event says so.** In a project with `.memory/`, the MCP write tools reported plain success when the event was not recorded. That happened when the server found no governance CLI it would run, or when the last line of `.memory/events.jsonl` was broken. The reply now ends with a line that says the event is missing and why.
- **`init` fills empty memory files.** A project with empty MEMORY.md and NOW.md kept them, `doctor` passed, and the first `memory_read` failed. `init` now fills a file with zero bytes as if it were missing; a file with any content is kept as before. `memory_read` now says the files are empty, not missing.
- **`upgrade` keeps the CLI runnable.** The governance CLI's `upgrade --apply` left the new copy readable by you only and without its executable bit. It now keeps the old file's mode and refuses a target or a backup that is a symbolic link.
- **Skill Forge reads only skills.** `skill_optimize` opened any path that existed. It now reads `SKILL.md` only under its default skill folders and `SKILL_FORGE_DIRS`, and refuses links. A skill folder linked in from elsewhere needs its real folder in `SKILL_FORGE_DIRS`. Pasted `content` works as before. A write to the failure ledger takes a lock first, so agents writing at the same time no longer mix their lines.
- **One list of key patterns.** `health_check.py` knew five kinds of key; the write tools knew many more. Both now use the same list, which adds `github_pat_`, `gho_`, Google `AIza` keys, AWS `ASIA` keys and Stripe keys. The scan reads code as well as notes, so a password or token written out counts only when its value looks like a literal secret, with a letter and a digit: `token = m.group(0)` is left alone. It also flags tracked files named `.npmrc`, `.pypirc`, `.netrc` or `id_rsa`, and it reads file names that contain Chinese.
- **Full SHA-256 fingerprints.** The installer and the Memory MCP server compared the first 16 hex digits of a script's SHA-256 with the releases they know. They now compare all 64. Every earlier release is still recognized.
- **Shared code lives in one place.** Code that the governance CLI, the MCP servers, the installer and `health_check.py` share now lives in `extras/shared/`. `python3 extras/embed.py sync` copies it into each script, and `run_tests.py` and CI fail when a copy drifts from its source. Each script is still a single file that needs only the standard library.
- **Packaging works on more machines.** `pack.py` builds offline as before. When uv's cache lacks the pinned build backend, it fetches the backend once. When it cannot, it exits 3, and the pack test skips instead of failing. The npm package has a title and a description in English and Chinese for DeepSeek Harness's plugin list, in `locale/`.
- **Tool descriptions grew.** They take 4,566 bytes, up from 4,272, mostly for `memory_close`, for `take` on two tools, and for `files` and the model on `memory_note` and `memory_close`. A host that reaches memory only through MCP, such as DeepSeek Harness, has no other way to close work. Most of the other descriptions got shorter.


### Migrating from 1.5.4

Nothing in your memory files changes, and 1.5.5 recognizes the scripts of every earlier release. An older server shows no release notices and cannot look up document history until you update it once by hand. From 1.5.5 on, `uvx wallaby-memory upgrade` or `npx wallaby-memory upgrade` in the project shows whether the Memory MCP server in `scripts/` can be replaced, and `upgrade --apply` replaces it, as long as you have not edited it. On macOS and Linux the running server then loads it on the next request. Events already in `.memory/events.jsonl` stay as they are; new ones can carry `doc_generation`. If your client runs `wallaby-memory serve`, upgrade the package and restart the server. If it runs the copy in `scripts/`, run `uvx wallaby-memory updates check` or `npx wallaby-memory updates check` in the project to list the scripts that differ from 1.5.5. `doctor` lists them too, and still passes. Back up the project, move `wallaby_memory_mcp.py`, `memory_governance.py`, `health_check.py` and `reconcile.py` out of `scripts/`, and run `uvx wallaby-memory init` or `npx wallaby-memory init` again, since `init` keeps any script that is already there. Merge edits of your own by hand. Reconnect and run `doctor` again; the server should report 0.5.8. If anything looks wrong, put the saved scripts back and reconnect.

One change needs care. `write close` now requires `--pointer` with evidence it can check, so a script that calls it without one stops with a message that lists what counts. The weekly health check may also report items that 1.5.4 missed. One is an INDEX.md path without backticks whose file is gone. Another is a password written out in a tracked file. A script that types a new ID into its text, such as `write log "D-007 · …"`, now stops too. Use `--take D`, or `--id` with an ID from `id take`. The first `write now` or `write close` after the upgrade drops Recently touched lines older than 30 days; git keeps them. A 1.5.5 server no longer reloads a new copy that arrives by `git pull` or that an agent writes; it asks you to reconnect. `skill_optimize` refuses a path outside Skill Forge's skill folders; add the folder to `SKILL_FORGE_DIRS`. If you commit `.memory/`, add `.memory/*.lock` to `.gitignore`.

One more change affects scripts that read `.memory/events.jsonl`. Events that 1.5.4 logged as `claude-code` now say `claude`, and likewise for the other known names. A write an agent starts from a shell says the agent's name where it said `cli`. A script that filters `events.jsonl` by the old name should read `via`, or use `events list --actor`.

If you use only the Markdown files, subscribe to [GitHub Releases](https://github.com/Dawncoral/wallaby-memory/releases) and run the L2 upgrade check in [PROMPT.md](PROMPT.md).

## 1.5.4 — 2026-12-15

**The npm package is a DeepSeek Harness plugin bundle, `converge` tidies CAPABILITIES.md, and `memory_locate` names the files it skipped for size.** The Memory MCP server is now 0.5.7, and the memory files that `init` writes are the same as in 1.5.3. Nothing needs migrating.

- **`profile harvest` no longer lists a quote you already accepted into PROFILE.md.** It looked for handled quotes in PROPOSALS.md, MEMORY.md and the rejected lines, but the review steps send a yes to PROFILE.md, so the same words came back at the next review. Now it reads PROFILE.md too. A quote also counts as handled only when it appears as whole words. Before, a reply such as "ok" matched inside "Look" and was counted as handled, not as a pick. Two tests cover the two cases.
- **`converge` tidies CAPABILITIES.md**, in the governance CLI. It applies a change by itself only when the change shows it is safe. That means spaces at line ends, or an entry point that git recorded as renamed, one file to one file, onto a path no other row uses. The rest goes to a person, and `converge` names each case: an entry point gone with no rename, rows that share an entry point or a name, active rows nothing mentions. `converge check` reads the risk of any plan from its diff, a plan an agent wrote included. `apply` keeps the replaced text; `undo` puts it back. 20 tests cover it.
- **`memory_locate` names the files it passed over for size.** Files over 8 MB go unread. The answer now ends with `[not searched] <file> (<size> MB)` for each such file among the ones it searches: the entry files, the memory files with their topic files, and the LOG volumes. Before, a miss in such a file looked the same as a word that is nowhere. From an outside review of 1.5.3.
- **The npm package is also a DeepSeek Harness plugin bundle.** `dsh plugin --profile web add wallaby-memory` adds a row that starts the Memory MCP server for the folder dsh runs in. A test covers it. It installs the tarball the way `dsh plugin add` does, evaluates the row and checks that the server it starts answers an MCP handshake.
- **The test workflows run on pushes to `main` and on pull requests**, not on pushes to other branches, so one pull request no longer queues every job twice.
- **CodeQL** reads the Python, the JavaScript and the workflows on each pull request, each push to `main` and once a week.
- **`main` takes changes only through pull requests whose checks pass.**
- **The release workflow installs nothing to publish to npm.** Node 24 ships npm 11.21.3, newer than the 11.5.1 that trusted publishing needs, and the step stops with a message if an older npm turns up.
- **GitHub Releases carry the packages.** From 1.5.3 on, each Release has the wheel, the sdist and the npm tarball as published, their signed attestations from PyPI and npm, and a `SHA256SUMS` file.
- **The README quotes one benchmark run, the one whose raw files are in this repository**, with Claude Opus 5.5 as the reader. It also starts the paths with `init` and leaves the notes for each release to this changelog.
- **macOS CI runs Python 3.9 only**, the version its Command Line Tools ship. Linux and Windows still run 3.9 and 3.12. With two macOS jobs per workflow, one sometimes waited for a runner until GitHub cancelled it, and the required check failed.

### Migrating from 1.5.3

Nothing in your memory files changes, and 1.5.4 recognizes the scripts of every earlier release. To take the new server and governance CLI, move `wallaby_memory_mcp.py` and `memory_governance.py` out of `scripts/`, then run `uvx wallaby-memory init` or `npx wallaby-memory init` again. `health_check.py` and `reconcile.py` did not change.

## 1.5.3 — 2026-12-15

**Apache-2.0, a listing in the MCP Registry, and fixes from a third outside review.** The Memory MCP server is now 0.5.6.

- **The license is now Apache-2.0.** It was MIT with the Commons Clause, which is not an open-source license. You may use, change and ship wallaby-memory in commercial products too; keep `LICENSE` and `NOTICE` with the copies you pass on. Releases up to 1.5.2 keep the license they shipped with. Both packages declare the license, and every script a project gets in `scripts/` has an SPDX license line at the top.
- **`wallaby-memory serve` runs the Memory MCP server from the package**, over stdio, for clients that install servers from the MCP Registry. The release workflow now publishes `server.json` there as `io.github.Dawncoral/wallaby-memory`. `serve` reads the project given by `--root`, by `WALLABY_MEMORY_ROOT`, or the folder the client starts it in. It writes nothing and never runs the project's `scripts/`.
- **Codex configs on Python 3.9 and 3.10.** These versions have no `tomllib`. A valid entry written over several lines, or as an inline table under `[mcp_servers]`, failed `doctor` as different from the project. A small reader now reads those forms the way `tomllib` does. If it still cannot follow a file, `connect` leaves the file alone and `doctor` says the entry was not checked.
- **The Memory MCP server reads no file over 8 MB.** `memory_locate` already skipped such files. Now `memory_read`, `memory_section` and every other read refuse them too and give the size, so a huge file in the project cannot fill the server's memory.
- **`memory_read` in a folder with no memory files** names the command to run there: `uvx wallaby-memory init` or `npx wallaby-memory init`.
- **The repository**: `SECURITY.md` says how to report a problem privately. `CONTRIBUTING.md`, a code of conduct, issue forms and a pull request template are new. OpenSSF Scorecard checks the repository every week. Every action in the workflows is pinned to a commit, and Dependabot proposes updates once a month.
- **Docs.** A file named `accessToken.md` is refused on purpose, like `access_token.md`; the Memory MCP README now says so. The README says how the packages are built, and that each file carries a provenance attestation.

### Migrating from 1.5.2

Nothing in your memory files changes, and 1.5.3 recognizes the scripts of every earlier release. To take the new server, move `wallaby_memory_mcp.py` out of `scripts/`, then run `uvx wallaby-memory init` or `npx wallaby-memory init` again. The other three changed only in their header lines and version number, so you can leave them.

## 1.5.2 — 2026-12-15

**Fixes from a second outside review, and a front page that says what was measured.** The Memory MCP server is now 0.5.5.

- **The README says what the benchmark measures.** It measures the read side: finding a fact in a long chat history with `memory_locate` and `memory_section`. It does not measure what goes into `MEMORY.md`. The rerunnable run of 2026-12-10, whose raw files are in this repository, now comes first, with its reader, judge and settings. The published 96.0% follows. The README names its judge, GPT-4o, and its two retry rounds, and says its raw files are not here. A new Limits section names what the tools do not do: lookups match words, not meaning, and do not split Chinese or Japanese into words; the rules are instructions and the checks come after; one project on one machine; the license is not OSI open source. The README no longer compares our prices with the official list or asks you to change your `base_url`. The cost example uses the official price only.
- **`doctor` accepts an entry written under another Python.** After `init` under one Python and `doctor` under another, `doctor` reported every client entry as different, and running `init` again could not fix it. An entry that starts the same server for the same project now passes, as long as its Python can still start the server; `doctor` starts it to check. `init` and `connect` count such an entry as already there.
- **A Codex config that writes `mcp_servers` inline is left alone.** `connect` appended a `[mcp_servers.wallaby-memory]` table after `mcp_servers = { ... }`, and the file stopped parsing. It now prints the entry in inline form for you to add. On Python 3.11 and later it also checks that the file still parses before it writes, and `doctor` fails a Codex config that does not parse.
- **`restore` cannot be steered by a backup or a manifest that came with a repository.** It puts a backup back only while the config is still that backup plus the `wallaby-memory` entry, and removes a file it created only while the file holds nothing else. Either way it can only take our entry out. A config you changed after `connect` is now left alone, with a note; before, `restore` put the old copy back and your change was lost.
- **Backups keep the config's permissions**, and a config keeps its own when `connect` writes it. Before, a `.mcp.json` readable only by you got a backup that anyone on the machine could read.
- **The Memory MCP server runs only release copies of the scripts beside it.** A repository could ship the real server in `scripts/` with its own `memory_governance.py` next to it, and approving the server in a client then ran that file. The server now runs a sibling script only when it is a copy some release shipped, or when `WALLABY_MEMORY_TRUST_SCRIPTS=1` is set. `memory_check` says which script it skipped and why. A copy of the server in a project no longer looks for a bundled governance CLI inside that project either.
- **More file names count as secrets.** `memory_section` and `memory_locate` refuse `.env` and `.env.*`, names with API key or access key, `.netrc`, `.npmrc`, `.pypirc`, `.pgpass`, SSH key names such as `id_rsa`, key files such as `.pem`, `.key` and `.p12`, and names such as `github_token`. A plain `tokens.md` is still read. Reads are not redacted, so keep keys out of memory files.
- **Control characters never reach a memory file.** NUL, escape sequences and the other control characters become spaces in every line the MCP server or the governance CLI writes.
- **`profile import` writes through a fresh temporary file**, as every other write does. It used the fixed name `PROFILE.md.tmp`, and a link planted under that name was written through.
- **LongMemEval kit: a verdict counts only for its prompt and settings.** `judge.py` stores a hash of the judge prompt, and the temperature, max_tokens and effort, with each verdict, and judges again when they change. Records from earlier runs carry neither and still count. The kit README gives the Claude Opus 5.5 list prices behind its estimate.
- **`run_tests.py` runs every suite and demo that CI runs**, in one command, with no model, key or network. The home-folder test no longer fails on macOS's own Python, which writes bytecode under `$HOME/Library/Caches`.
- **The v1 starter templates moved** from the repository root to `templates/v1/`, so the root no longer holds a three-tier `MEMORY.md` that reads like the current layout.
- **A hot-reload carry that is not base64 no longer stops the server.** Only the server itself sets that variable, so this is a guard, not a security fix.
- **Release workflow.** `release.yml` now publishes `./dist-npm/…` to npm. Without the `./`, npm read the path as a GitHub repository and refused it, so the 1.5.1 run stopped after PyPI. A rerun now skips a registry that already has the version, and the workflow can be run by hand from a tag.

### Migrating from 1.5.1

Nothing in your memory files changes, and 1.5.2 recognizes the 1.5.1 scripts. To take the new server and governance CLI, move `wallaby_memory_mcp.py` and `memory_governance.py` out of `scripts/`, then run `uvx wallaby-memory init` or `npx wallaby-memory init` again. `health_check.py` and `reconcile.py` did not change. If you edited a script in `scripts/` yourself, the 1.5.2 server skips it and says so in `memory_check`; to keep running it, set `WALLABY_MEMORY_TRUST_SCRIPTS=1` in the server's entry.

## 1.5.1 — 2026-12-15

**A safety release.** A repository you clone can no longer make `wallaby-memory init` or `doctor` run its own scripts. Paths stay inside the project, and redaction catches more keys. The Memory MCP server is now 0.5.4.

- **Windows: a writer waits while another deletes the lock.** When one writer deleted its lock file just as another tried to create it, Windows answered "Permission denied" instead of "file exists", and the second writer stopped with an error instead of waiting. It now waits and tries again, as it does for a lock that is held. On other systems a permission error is still reported at once. Every command that writes under a `.memory` lock, such as `id take`, gets the fix. CI showed it as an occasional Windows failure of `test_parallel_takes_never_collide`. The writer that stopped had written nothing, so no number was given twice.
- **README demo.** The terminal demo in the README now opens on the finished run, so a visitor sees the whole output before the replay. It colors CREATE, KEEP, the client tags, DOCTOR OK and PASS. It also folds two groups of hint lines that the steps inside `init` print, and a dim row marks each fold with the number of lines it holds. Every other line is as recorded.
- **README opens with Tell it once.** Under the badges, a ten-second animation, `docs/tell-it-once.gif`, shows what the memory is for. From Monday to Thursday you repeat one instruction to your coding agent, more sharply each day, and on Friday it answers from `MEMORY.md` with the date of the decision. It plays in a loop. Its last frame is the new social preview, `assets/social-preview.png`, with the new name and the install command.
- **Scripts in a project are code, and run only when they are ours.** After an outside review, we found that a repository could ship its own `scripts/wallaby_memory_mcp.py`, and `init` would wire it into the client configs while `doctor` ran it. Now `init`, `connect` and `doctor` first compare the four scripts in `scripts/` with every copy a wallaby-memory release shipped. A script that matches none of them may be your own edit, or code that came with the repository. In that case nothing is run or wired: the tool lists the files and stops. Read them, then run again with `--trust-scripts`, which approves that run only. The approval is not stored in the project, where a repository could ship a forged one. The Memory MCP server runs a project's `scripts/` (the governance CLI, `health_check.py`, `reconcile.py`) only when it is that project's own copy in `scripts/`, or when `WALLABY_MEMORY_TRUST_SCRIPTS=1` is set. Otherwise it uses the governance CLI it ships with, and `memory_check` names each script it did not run. Values that start with `-` reach the governance CLI as values, never as options.
- **Paths stay inside the project.** The tools check every path after following links. The Memory MCP server no longer reads a core file that is a link out of the project, an `INDEX/` part named with `..`, or a LOG volume outside the root. `memory_section` refuses `.memory/` and `.git/` in any letter case, and `memory_locate` follows no topic-file pointer into them. The governance CLI refuses a write, an edit or a `split` of a file outside the project, and a `.memory` or `scripts` folder that is a link out of it; it says what it refused and writes nothing. `restore` follows its manifest only for the files this tool writes, and only to backups that sit beside them, so a doctored manifest cannot make it delete or overwrite anything else. `connect` saves the manifest after each change, so a run that stops halfway can still be restored.
- **Redaction catches more keys and fewer words.** The rules now cover private keys and the common key formats (`sk-`, Stripe, GitHub, AWS, Google, Slack, Brevo, Telegram bots), IPv6 addresses and Windows home folders. A key shape needs a boundary before it, so `risk-assessment-for-q4` and `task-scheduler-daemon` stay as they are; before, they became `ri[REDACTED_KEY]` and `ta[REDACTED_KEY]`. `token=` and `api_key=` values need 8 characters, so "price per token: $0.30" stays readable. The governance CLI uses the same rules for event summaries and failure kinds, and `index add` refuses a path that holds a key, an email or an IP address.
- **Writes without `.memory/` are atomic and locked.** `memory_propose`, `memory_note` and `memory_now` in a project without `.memory/` take a lock first and replace the file in one step, so two servers writing at once do not lose a line, and a crash leaves the old file whole. The server reads a memory file that is not valid UTF-8 with replacement characters instead of stopping. The file version comes from the marker on a file's first line only, not from a marker quoted further down.
- **Malformed requests get an error, not a crash.** When a request is not an object, its method is not a string, or its params or arguments are not objects, the Memory MCP server answers with JSON-RPC error -32600 or -32602. It echoes a client's protocol version only when it has the shape of a date.
- **`doctor` says what the weekly checks found.** `Doctor: PASS` means the setup works. When `health_check.py` or `reconcile.py` found something to tidy, `wallaby-memory doctor` lists those lines and says so on the PASS line, and the governance CLI's `doctor` names them on its OK line. `memory_governance.py doctor --skip-scripts` leaves the two scripts out and says so.
- **The health check knows `PROPOSALS.md` and `PROFILE.md`.** It no longer reports them as stray root files or as missing from the index. When it looks for unregistered Markdown it skips hidden folders, and it ignores an `INDEX.md` line that uses `..` to point outside the project. Both copies of the script stay identical.
- **Codex entries written another way are left alone.** `connect` now recognizes a `wallaby-memory` entry in `.codex/config.toml` written as a dotted key or an inline table, and leaves the file as it is, as it does for any entry already there.
- **LongMemEval kit: the answers are out of the reader's reach.** `prepare.py` puts each question's answer and evidence labels in `ws/_answer_keys/`, outside every project the reader can open, and `memory_section` reads only `history.md`. `run.py` refuses a workspace that an earlier `prepare.py` made, and asks you to prepare it again. In the 37 answer logs we keep, with 91,510 tool calls, no call opened `question.json`, and all 1,568 `memory_section` calls of the 2026-12-10 run read `history.md`. The logs of the run behind the published 96.0% are not among the 37. `judge.py` now counts a verdict only for the judge model that gave it, so a new judge judges every answer again. It keeps an empty reply as an error and sends it again next time, and a refused key or billing stops the run. `report.py --judge <model>` counts one judge, and the report says when more than one is on file. The raw files of the 2026-12-10 run are in `extras/benchmarks/longmemeval/results/opus-5.5-kit-2026-12-10/`. The cost table in the kit's README mixed two runs; it now gives the 2026-12-10 run: $36.90 for 500 answers and $6.61 for the retry of 18.
- **Docs.** The scripts say Python 3.9+, the oldest version CI runs. The Memory MCP README no longer gives a fixed count of smoke checks and no longer calls `memory_check` read-only. Both READMEs say how to treat `scripts/` and client configs in a repository you did not write.

### Migrating from 1.5.0

Nothing in your memory files changes.

A project set up with 1.5.0 keeps working: 1.5.1 recognizes the 1.5.0 scripts, so `init` and `doctor` run as before. `init` does not replace a script that is already there, so the project keeps the 1.5.0 copies until you swap them. To swap them, move `wallaby_memory_mcp.py`, `memory_governance.py`, `health_check.py` and `reconcile.py` out of `scripts/`, then run `uvx wallaby-memory init` (or `npx wallaby-memory init`) again. It puts the 1.5.1 copies in their place, leaves the client configs and `.memory/` as they are, and ends with `Doctor: PASS`. If you changed one of those scripts yourself, `init` and `doctor` now stop and list it. Add `--trust-scripts` to go ahead; that approval covers one run.

## 1.5.0 — 2026-12-11

**One command.** `uvx wallaby-memory init` or `npx wallaby-memory init` sets up a project in one step: the memory files, the governance CLI, the Memory MCP server, and the project-level config of each client the project uses.

- **New name: wallaby-memory.** The repository now has the name of the command. GitHub sends the old address to the new one, so existing clones and links keep working. Memory files keep their `<!-- wallaby-agent-rules X -->` marker, and the upgrade check and the Memory MCP still recognize installs by it. `LICENSE` now names the software wallaby-memory.
- **`extras/memory-cli/wallaby_memory.py`**, standard library only, with `init`, `connect`, `doctor` and `restore`. `init` runs the quickstart init, copies the Memory MCP server to `scripts/`, writes a `wallaby-memory` entry for each client it finds, and ends with `Doctor: PASS`. Clients: Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`), VS Code (`.vscode/mcp.json`, in its own `servers` shape), Codex (`.codex/config.toml`) and Gemini CLI (`.gemini/settings.json`, for a project with `.gemini/` or `GEMINI.md`). It writes the Antigravity config (`.agents/mcp_config.json`) only when asked, since a `.agents/` folder alone does not mean the project uses Antigravity. That entry is named for the project, since the Antigravity desktop app runs one server per name for all open projects, and a rule file, `.agents/rules/wallaby-memory.md`, tells its agents to call the tools through `call_mcp_tool`. In the desktop app 2.39.0 and IDE 2.10.0, each project's calls reached its own server, and with the rule the first new chat in a project called `memory_read`. Without it, only the second did. `agy mcp list` in Antigravity CLI 1.5.25 did not list the config.
- **More clients**: Pi, Kimi Code, OpenCode, Kilo Code, Kiro, Factory Droid, Amp, Devin Desktop and Devin CLI, each found by its own folder or config file. Devin Desktop is the editor formerly called Windsurf. `extras/memory-cli/README.md` lists the file each client gets and the step it still asks for. Pi 1.6.0 and OpenCode 1.19.6 showed the server connected, and Pi ignores its file until you trust the project. Kimi Code 2.7.3's loader reads its file, but we did not run a session. We wrote the other five from their docs and have not run them.
- **What it leaves alone**: it writes only inside the project. If a different `wallaby-memory` entry is already there, or it cannot parse a config, it leaves the file alone and prints the entry instead. `doctor` reports such a file, for example a settings file with comments, as not checked instead of failing. Before the first change to an existing config it keeps one `*.wallaby-backup`; `restore` puts the backups back and removes what it created. A second run changes nothing.
- **`wallaby-memory doctor` talks to the server**: it starts the server the way a client would and lists its tools, so `Doctor: PASS` means the server answers.
- **The step each client still asks for**: after a successful run the tool names it — approve the server in Claude Code or Amp, trust the project in Codex, Pi or Kimi Code, switch the server on in Cursor, trust the folder in VS Code or Gemini CLI.
- **A config that survives cache cleanup**: the entry starts the server with a Python that stays installed, not the temporary environment `uvx` runs in.
- **Does this task already have a capability?** `memory_governance.py hints --task "<the user's words>" [--paths ...]` lists `CAPABILITIES.md` rows: `ALREADY THERE` when the task or a file it points to names a row's entry file, `MAYBE` when a row's name or trigger word appears as a whole word. No scoring, no guessing. `memory_read` takes `task` and `paths` and adds the same rows as a block. The governance CLI is now 1.5.0.
- **Old numbers in `route`**: with `--paths`, the card compares each changed file with its last commit. Where one number replaced another, it takes the old number with the word beside it and lists the other files that still hold it. A file committed with Windows line ends (CRLF) is compared the same way, so its old numbers are found too. Dates, times, numbers inside identifiers and history files such as `LOG.md`, `CHANGELOG` and `PROPOSALS.md` are left out; rewordings are not caught.
- **Memory MCP without an MCP client**: `wallaby_memory_mcp.py --call <tool> --args '<JSON>'` runs one tool and prints its text. Exit code 1 means the tool reported an error, 2 a bad call. `--describe` lists the tools and their arguments.
- **Entries in `memory_locate`**: in a project with entry files, the answer starts with the entries that hold every word of the query, even when the words sit on different lines of one entry. An entry is a block under `### <ID> · <date> · <title>`, the `FAILURES.md` format. `FAILURES.md` counts when it is there, and `.memory/entry_files.json` lists other files. Up to three entries are listed with `file:line` and their length, then the lines outside them that hold every word, about 3 KB in all. A query that names an ID looks that entry up. A project without entry files gets the answer it got before, plus the undated lines described below.
- **`memory_section`**, a new tool: it reads the section under a heading, or up to 400 lines from a given line, at most 24 KB a call, with the file's fingerprint. A client with no file access of its own can now read what `memory_locate` found. It is left out of `--tools all`, so the tool descriptions still fit their 4,274-byte budget, now at 4,259 bytes; `--tools all,memory_section` adds it.
- **Widening, only when asked**: with `WALLABY_MEMORY_RELAX=1`, a query that matches nothing in the entry files is answered for the largest group of its words that meet on one line or in one entry, if exactly one such group exists. The answer starts with `[fewer words]` and names what it dropped; tied groups are listed, not picked. Without the variable, a miss stays a miss, as 1.4.5 promised.
- **Reading in tiers**: `memory_read` takes `brief` and `full`. With `brief: true` it skips MEMORY.md and NOW.md and returns the capability hints, the domains and the status block, for a one-fact read or a small local change. If the hints name something the task may already have, the answer says this is not a one-fact read and asks for the full read. Once MEMORY.md passes 6 KB, `memory_read` gives its core sections whole: those whose heading names Active, Rules, Goals, Facts or Red lines, or the sections listed in `.memory/read.json`. Every other section is listed by heading, line number and size, so one `memory_section` call reads it, and the lines in those sections that say "never" or "do not" come along. A section is never cut; a file with no core section, or with nothing else, comes whole. `full: true`, or `WALLABY_MEMORY_CORE_SPLIT=0` for the server, gives the whole file. In a zero-model check of two test layouts, the session-start read went from 10.9 KB to 1.8 KB and from 9.4 KB to 4.6 KB, and every fact stayed either in the read or in a listed section. We then ran Pi 1.6.0 with `deepseek-flash` and `deepseek-v4-pro` on a 7.7 KB MEMORY.md, 22 questions asked three times. With the core read, both models answered 66 of 66, as they did with the whole file, and reached the answer in all 42 runs where it sat in a listed section. The cost went the other way. In these one-question sessions the core read cost more, by the cost Pi reports: 44% more on `deepseek-flash` and 16% more on `deepseek-v4-pro`, because the models went on to read the listed sections or the whole file. For `deepseek-v4-pro` the 95% interval runs from 5% less to 39% more. With `memory_section` exposed, the cost was 20% more on `deepseek-flash` and 12% less on `deepseek-v4-pro`.
- **Entries say what happened later**: an entry looked up by ID, or one of three or fewer matches, now gets a `later:` line. It is the newest line in LOG.md or its month volumes that names the ID after the entry's date, marked `[takes it back]` when it reverts, rolls back, withdraws or reopens the entry. Before, a query with more words than the ID, such as `D-012 rollout`, showed only the status the entry was registered with. A line from the entry's own date counts only if it takes the entry back or the ID appears twice that day.
- **IDs match whole**: in `memory_locate`, a word shaped like an ID matches that ID only, so `D-12` no longer finds lines about `D-123`. When the same file of 25 KB or less comes first in two answers in a row, the answer says reading it whole costs less than more lookups. We replayed all 3,084 tool calls of the 2026-12-10 LongMemEval run below against the read gate before and after these changes: every answer was the same.
- **Undated lines in `memory_locate`**: after the latest state, the answer lists the lines of NOW.md and MEMORY.md that hold every word of the query but carry no date, such as a glossary entry, a goal or a table row, up to five per file in file order. Before, only dated lines showed up. In an earlier run of the Pi test, on the code before this change, `slot hold` found the dated line about the Redis cache but not the glossary line that sets the hold at 7 minutes. The model then said the length was not recorded in 2 of the 4 runs with `memory_section` exposed. In the test above, run with the change, the model got it right in all 24 runs of that question. In the grown quickstart layout and the Pi test file, every undated line can now be found by a query of its own words, no line found before is lost, and an answer that grows gets 116 to 150 bytes longer at the median.
- **Topic files in `memory_locate`**: `split topic apply` moves a section of MEMORY.md to a topic file, such as `MEMORY/glossary.md`, and leaves a pointer line behind. `memory_locate` now follows these lines from NOW.md, MEMORY.md and PROPOSALS.md, and from topic files in turn. Dated lines in a topic file join the latest state. Undated lines from topic files follow those of NOW.md or MEMORY.md, whichever points to them. Each line carries the topic file's name and line number. The header above the split marker is skipped. A pointer to a file outside the project, under `.memory/` or named like a secret is not followed. Before, a fact that had moved out of MEMORY.md could be found only by its section's name. We split the six other sections out of the Pi test file and queried each of its 81 lines by its own words: 28 showed up before, all 81 now. None was lost. A project with no pointer line gets the same answer as before. `memory_read` lists a moved section with its topic file, such as `- Team (line 83, 1 line; moved to MEMORY/team.md)`, and leaves its pointer line out of the rule lines.
- **The old claim left behind**: resolving a contradiction does not change the files that still state the old claim. `contradict add` and `resolve` now list where it still sits in files agents read as current: entry and rule files, MEMORY.md, NOW.md, README.md, MAP.md, CAPABILITIES.md, PROFILE.md and the index. LOG.md, the changelog, FAILURES.md and PROPOSALS.md are history and are not checked, and a line that names the contradiction's ID keeps the claim on purpose. The claim is what `--phrase` gives, else the quoted parts of `--old`, else all of it; a phrase under 6 characters is not checked. After `resolve`, `contradict check` exits 1 while the claim is left, and `doctor` counts it as `residue` and exits 1.
- **What doctor found, and since when**: `doctor --record` keeps each finding in `.memory/findings.json` with the day it was first seen; plain `doctor` still writes nothing. After a record, `doctor` says how many findings are new and how many are gone since that day, and when the oldest was first seen. A receipt from `route --record` or `impact --record` notes the findings when it opens, and `verify` lists the ones that are new since, as a note that does not block.
- **Leaving folders out of the scans**: `"scan": {"skip": ["tmp/", "backups"]}` in `.memory/impact.json` keeps copies and scratch folders out of `impact`, `verify` and the old-claim check, and their output says what was skipped. `WEEKLY_RECONCILE.md` now runs `doctor --record` and takes every finding first seen more than seven days ago to one of three outcomes: fixed, recorded as a contradiction or decision, or allowed with a reason.
- **`reconcile.py` names the same topic every run**: a closure finding names the word it matched in NOW.md, and that word came from a Python set, whose order changes with each run's hash seed. In the first-success example, 8 of 12 seeds gave "field" and 4 gave "runbook". The words now keep the order they are read in: backticked words, then quoted CJK names, then plain words in text order. All 12 seeds give "field". Both copies of the script carry the 1.5.0 marker, and the upgrade check in PROMPT.md offers the new one.
- **A capability table and a map from day one**: in a new project, `init` also creates CAPABILITIES.md and MAP.md from the templates, so `hints`, `lookup`, `route` and `audit` have their files. A project that keeps its own INDEX.md does not get them, since quickstart never edits an existing file and the two would be missing from that index; the L2 upgrade check in PROMPT.md offers them.
- **Domains**: a part of a project that gets a lot of changes, most of them staying inside it, can become a domain. `split domain propose` nominates directories from the last 30 days of commits: 20 or more changes a month, at least 70% of them inside the directory. `split domain plan` and `apply --confirm` promote one in place, with a doc that holds its contract, a row in `.memory/domains.json`, a receipt and a rollback. After that, `write log`, `now` and `close` tag each line with its domain and refuse a line whose domain they cannot tell. `domain recent <id>` computes what a domain did lately from LOG.md. `route`, MAP.md and `memory_read` with `paths` show which domains the paths are in, and `doctor` checks each domain's doc. The Wallaby workspace counts changes and assigns lines to domains by the same rules, and its tests run both versions on the same input and compare the results.
- **LongMemEval kit**, new under `extras/benchmarks/longmemeval/`: `prepare.py`, `run.py`, `judge.py` and `report.py` rerun LongMemEval-S with `memory_locate` and `memory_section`, the official judge prompts, and presets for Claude Opus 5.5 and for Kimi K3.1 Pro through Wallaby. Keys come from environment variables only. `judge.py --temperature` serves a judge that accepts only one temperature, such as Kimi K3.1 Pro; the default stays 0, as in the official script. Before release we replayed all 7,208 tool calls of two of our runs against our internal tools and these: same entries, lines and text on every call, the labels aside. Then we ran the kit itself on 2026-12-10, Claude Opus 5.5 reading and Kimi K3.1 Pro judging: 482/500 on the first pass and 494/500 with one retry, against 481/500 on the first pass for our internal run with the same reader and judge.
- **Example: two agents and a growing project**, new under `examples/growing-project/`: in a temporary copy of a made-up app, two agents log a month of work. `propose` nominates the directory one of them kept changing on its own, and `apply` promotes it. Then the CLI tags new lines with the domain, `domain recent` lists them, and `memory_read` returns them with the domain's doc. Offline; CI runs it on every push and pull request.
- **Docs**: `docs/quickstart.md`, `docs/clients.md` and `docs/troubleshooting.md` now start from the one-command setup and list each client's project-level file. `COMMERCIAL.md` now says what the open drop covers: several agents on one project on one machine. Teams and agents on several machines stay in the commercial layer. `PROMPT.md` and `PROMPT.zh-CN.md` recognize 1.5.0 in the upgrade check and compare against its layout. `README.md` gets two wording fixes: the company line now says curated large language models, and two lines now say we use the system on our own projects. Both READMEs now open with the install commands and `docs/demo.svg`, a recording of a real `init` run.
- **Memory MCP 0.5.3**: `RULES_VERSION` now says 1.5.0. Under 1.4.6 the server still said 1.4.5, so memory files marked 1.4.6 got a status line asking for a server update. `test_release_metadata.py` now reads the release from this file and checks the MCP, the CLI, the npm package and the README badges against it.
- **Packaging**: `extras/memory-cli/pack.py` builds the wheel, the sdist and the npm tarball offline from a checkout. Both packages carry the same files at the same paths, and the npm package is no longer marked private, so `npm publish` accepts it.
- **Tests and CI**: governance 218 with 14 new for hints and old numbers, 21 for domains, one of which runs the example, 16 for the old claim, the findings record, the scan skips and the new files, one for the topic word in `reconcile.py`, and one for the new name in links and markers, Memory MCP smoke 130 with 78 new, 10 offline tests for the LongMemEval kit, and 34 for the setup, including both packages installed with `uvx` and `npx` into a fresh project, and `.github/workflows/memory-cli.yml` on Ubuntu, macOS and Windows with Python 3.9 and 3.12.

### Migrating from 1.4.6

A clone of the repository can point at the new name with `git remote set-url origin https://github.com/Dawncoral/wallaby-memory.git`. The old URL keeps working.

Nothing to migrate. Projects set up with `quickstart.py` keep working, and running `wallaby-memory init` in one adds only what is missing. A MEMORY.md over 6 KB now comes to `memory_read` as its core sections and a list of the rest; list the sections you want whole in `.memory/read.json`, or set `WALLABY_MEMORY_CORE_SPLIT=0` to keep the old read. A resolved contradiction whose old claim is still in a current file now makes `doctor` exit 1: change those lines, or name the contradiction's ID on a line that keeps the claim on purpose. `quickstart.py mcp-config --print` is unchanged.

## 1.4.6 — 2026-11-21

- **A targeted read-only fast path**: one explicit fact, status, or numbered record can be located and read in its owning section instead of loading the full session-start context. The path is capped at two reads and adds no model-based routing, summary, write, or scheduled work. Missing evidence, conflict, a broader question, or action work exits it.
- **Risk is independent of read breadth**: open-ended or cross-domain work still gets the context it needs; high-risk work adds only the relevant permissions, red lines, SOP, evidence, and human approval. Risk alone does not require a full memory read.
- The default session-start read remains in place for open-ended work. Existing memory files need no migration.
- The entry template, bilingual install prompts and README, and the installable skill are synchronized. The CLI, MCP tools, and memory-file formats are unchanged.

### Migrating from 1.4.5

No memory-file migration is required. To adopt the new read path, add the single-record exception and its exit conditions to your entry file, or use the L2 upgrade prompt to review that change. The governance CLI and MCP server stay as they are.

## 1.4.5 — 2026-11-20

**Reliable upgrades and a three-step offline first success.** Shared rules, a compact status block, hot-reloadable MCP servers, and a complete offline quickstart, with no model, API key, network, or git history required.

### First success

- **`extras/memory-governance/quickstart.py`**, a standard-library single file with three commands. `--target PATH init` creates the entry file, a minimal `README.md` when none exists, `MEMORY.md`, `NOW.md`, `INDEX.md`, `LOG.md`, `scripts/health_check.py`, and `scripts/reconcile.py`, then calls the existing governance CLI's `init` for `.memory/` and `scripts/memory_governance.py`. Existing files are always `KEEP`: a second run changes no bytes and no mtime, and `LOG.md` gets no second initialization line. A kept agent entry points to `PROMPT.md` L2 for a separate, approval-gated content upgrade. The entry file is selected from an existing `AGENTS.md`/`CLAUDE.md`/`GEMINI.md`/`.cursorrules`, a lone `.claude/` or `.gemini/` directory, or `AGENTS.md`. `INDEX.md` is generated from relative names and allowed suffixes only; it reads no project content and skips `.git/`, `.credentials/`, and `.env*`. New files are exclusive, stay inside the target, and do not follow symlinks. A missing source or a permission failure reports the stage, file, and next command and exits 2.
- **`demo`** copies the fictional `examples/first-success/` tree to the system temporary directory, runs the full init there, finds the export-format decision through the real Memory MCP `memory_locate`, shows a `LOG.md`-done/`NOW.md`-in-flight contradiction with `reconcile.py` exit 1, removes only the temporary `NOW.md` line, requires `reconcile.py`, `health_check.py`, and the governance `doctor` to exit 0, and ends with `Doctor: PASS`. The two example dates map to yesterday and today in the copy, so the example does not age; the repository copy is hashed before and after.
- **`mcp-config --print`** writes only one JSON object to stdout: `mcpServers["wallaby-memory"]` with the absolute current Python, the absolute Memory MCP server path, `--root`, and the absolute target. It scans and writes no client configuration and has no `--write` mode.
- **`examples/first-success/`** is a small, entirely fictional project with a README, entry file, memory files, two documents, and `expected/demo.txt`.
- **Docs**: `docs/quickstart.md`, `docs/clients.md`, and `docs/troubleshooting.md` cover the three commands, a real decision recorded and found in a fresh session, the merge-only MCP entry, and the stage-by-stage failures. The README distinguishes the offline smoke test from the LongMemEval result and marks the reader costs as Moonshot-list-rate estimates.
- **Tests**: `extras/memory-governance/tests/test_quickstart.py` covers first init, a generated README with no missing-README premise, second-init byte and mtime idempotency, L2 guidance and sentinel preservation, `.credentials` exclusion, no-git init and demo, the demo source hash and exact last line, mcp-config JSON with an untouched HOME, spaces, non-ASCII, Gemini/Claude entry selection, Windows-style paths, and an actionable missing-source failure. Subprocesses have timeouts.
- **CI**: `.github/workflows/quickstart.yml` is the Ubuntu 24.04/macOS/Windows, Python 3.9/3.12 matrix for the quickstart tests, demo, a clean-directory init and doctor, the two MCP smoke tests, and the hot-reload test. Checkout fetches full history for the published-upgrade tests and keeps LF fixtures on every OS. Hot reload runs on POSIX and prints an explicit skip on Windows. No paid call is involved.

### Shared rules, status, and upgrade compatibility

**One source for rules that several agents share, a status block at the end of the session-start read, and an upgrade fix.** `rules` is a new command, which the release checklist counts as a minor version; this one keeps a patch number by maintainer decision.

- **Shared rules**: put a rule set once between `<!-- shared-rules:NAME BEGIN source -->` and `<!-- shared-rules:NAME END -->`, and an empty block with the same name marked `BEGIN copy` in each agent's entry file (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, and so on). `rules sync` copies the source into every copy and logs each write; `rules sync --check` reports drift and writes nothing. `doctor` shows one `SHARED` line when the project has such blocks and fails on drift, two sources for one name, or a marker without its pair; a project without blocks sees no change. The rules census no longer reports a copy as a repeat of its source, and still reports a rule pasted by hand. Markers inside code fences are examples, not blocks. See [Share rules between agents](extras/memory-governance/README.md#share-rules-between-agents).
- **Status at the end of `memory_read`**: the read now ends with a block of at most 600 bytes: tracked work in flight and the oldest item's age, proposals waiting, the MEMORY.md budget, whether an upgrade is due, and the fingerprints for `memory_changes`. The agent needs no `memory_status` call at the start. A part that cannot be read says so and names `memory_status`, and the read still succeeds. The changing part comes last, so the files above it read the same from one session to the next. The proposal count and fingerprints moved from the top into this block.
- **Deterministic locate**: a whole query that finds nothing returns an explicit miss instead of dropping words or widening the search. INDEX.md rows still need every word.
- **Hot reload**: on macOS and Linux, both MCP servers replace changed code on the next request, keeping the process ID and pipes. Broken new code stays untouched while the previous version keeps serving and reports the error. Windows and explicit opt-out keep the reconnect-only behavior. Existing processes need one reconnect before this feature is available.
- The MCP server is 0.5.2.

### An upgrade fix

After 1.4.4, `doctor` could turn red without any change to the project's data, in two cases:

- **A PROFILE.md of another kind**: 1.4.4 checked any PROFILE.md as a user profile. Now `doctor` and `profile check` treat it as one only when it has at least one of the five profile headings. Otherwise they leave it alone and say so.
- **The words "goal: G2" in a log**: 1.4.4 read any such text as a pointer to a goal. Now pointers are checked only once MEMORY.md has a Goals section.
- **Idempotent governance init**: a second init leaves `.memory/receipts.jsonl` and every other existing file's bytes and mtime unchanged.
- **Gemini entries**: `GEMINI.md` is now included in both health-check copies' root whitelist and entry-file list. The L2 prompt offers the current health check to projects whose installed copy predates 1.4.5, and the migration guide names the same replacement.
- **Worktrees**: both health-check copies recognize a `.git` file as well as a `.git` directory, so linked worktrees and submodules use tracked-file secret scanning and commit-silence detection instead of falling back to a whole-tree scan.
- **Credential prevention**: `.gitignore` excludes `.credentials/`, `.env`, and `.env.*`, while allowing `.env.example`. Test keys use explicit `example` placeholders.
- **Compatibility docs**: COLD_START points to the current 9-question interview and L3 closeout. The quickstart notes the Windows Python command aliases, client docs say when absolute MCP paths need regeneration, and the social preview matches the offline demo.

Upgrade tests now start from every published CLI, 1.4.0 through 1.4.4, and check that `doctor` gives the same result before and after on a project with files like these. Separate regressions cover a second init's byte and mtime preservation, a real linked worktree, the L2 health-check threshold, and credential ignore rules.

### Migrating from 1.4.4

1. Run `python3 extras/memory-governance/memory_governance.py --target . upgrade`, read the dry run, then add `--apply`. If you took 1.4.5 from main before the shared rules were added, run it again: `upgrade` compares the files byte for byte, not only the version.
2. Replace `scripts/health_check.py` with the current template to recognize `GEMINI.md` and worktrees whose `.git` is a file. `scripts/reconcile.py` is unchanged.
3. Replace `wallaby_memory_mcp.py` with the new copy. Tool names did not change, so agent configs stay as they are.
4. Optional: when two entry files repeat the same rules, keep them once in a source block and put copy blocks in the others, then run `rules sync`.

Your memory files need no migration.

## 1.4.4 — 2026-11-12

**Fewer entry points, the latest state in one lookup, and a profile of how to work with the user.** The release checklist counts new commands as a minor version; this one keeps a patch number by maintainer decision.

- **One check**: `doctor` also runs `scripts/health_check.py` and `scripts/reconcile.py` when they are installed, and checks PROFILE.md. Each script shows as one line and keeps its own exit code. The MCP tool `memory_check` runs `doctor` when the project has `.memory/`.
- **The latest state in `memory_locate`**: besides the INDEX.md rows, it returns the newest lines about the topic from NOW.md, MEMORY.md, LOG.md with its volumes, and PROPOSALS.md. That is at most five lines per file and about 1.5 KB in all. It marks lines that say the work is done, and it warns when NOW.md still lists as in flight what LOG.md calls done. The entry file template gets one line under `## Verify`: look it up before you call anything done.
- **User profile**: `templates/PROFILE.md` keeps how to work with this user under five headings, one dated and sourced line per preference. `profile check` validates the format and lists lines past their review age, with no model. `profile harvest` lists the user's own words from LOG.md and FAILURES.md as candidates and leaves out short approvals and replies marked `(answering "…")`, since those are picks of the agent's own suggestions. Candidates reach the profile only through `write propose` and the user's yes. `write confirm` refreshes a line the user confirmed. `profile export` and `profile import` move the file with a SHA-256 manifest, byte for byte. See [The user profile](extras/memory-governance/README.md#the-user-profile).
- **Goal IDs**: goals such as `G1` and values such as `V1` under a `Goals` heading in MEMORY.md. `write log`, `now`, and `close` take `--goal G1`, check the ID, and add it to the line. `lookup --registry goal` lists them with the lines that point to each, through `memory_lookup` too. `audit` and `doctor` report a line that points to a goal that is not listed. See [Goal IDs](extras/memory-governance/README.md#goal-ids).
- **`memory_changes`**: `memory_read` now returns each file's fingerprint. Before it delivers, an agent hands back the files it read and learns which changed since. Paths outside the project are refused. The server has ten tools.
- **Help an agent can act on**: `--help` groups the commands by how often you need them, and every command and write form ends with an example you can copy. A test parses every example, so none goes stale.
- **Size**: the ten tool descriptions take 3,942 bytes, and a smoke test fails if they pass 4,274. The entry file template is 5,554 bytes, 5 fewer than in 1.4.3.
- **Fixes**: the old-term scan skips the installed CLI, whose help examples are not project content. A test keeps the two copies of the weekly scripts identical.

### Migrating from 1.4.3

1. Run `python3 extras/memory-governance/memory_governance.py --target . upgrade`, read the dry run, then add `--apply`. Only `scripts/memory_governance.py` changes, and the old copy is kept under `.memory/backups/`.
2. Replace `wallaby_memory_mcp.py` with the new copy. Tool names did not change, so agent configs stay as they are.
3. Optional: add the `## Verify` line to your entry file, copy `templates/PROFILE.md`, and add a Goals section to MEMORY.md. The upgrade prompt in PROMPT.md proposes all three.

Your memory files need no migration.

## 1.4.3 — 2026-11-10

**The registries, the change check, and the memory files now work as one loop.** The release checklist counts new commands as a minor version; this one keeps a patch number by maintainer decision.

- **Governance CLI 1.4.3** in `extras/memory-governance/` adds eight commands. None needs a dependency or a model, and each skips the checks for files your project does not have. The first five work on the registries and the memory files; `write`, `events`, and `id` follow below.
  - `route "<change>" --paths …` prints one card of about 2 KB: capabilities to reuse, files to register first, the MAP.md components and areas the change touches, event types and surfaces, a light or heavy tier with reasons, and the premises to review. A premise with `depends_on` appears only when a changed path matches it; a premise without one appears every time.
  - `lookup` returns rows of CAPABILITIES.md or MAP.md.
  - `audit` reports unregistered scripts, skills, and workflows; entries and map paths that lead to missing files; active capabilities that nothing mentions; pointer stubs that hold extra text; and edited month volumes. `doctor` runs it.
  - `map sync` keeps a generated block in MAP.md, one row per top-level directory, and prints paste-ready rows to add or retire. Rows you wrote stay as they are. `--check` exits 1 on drift, and `doctor` runs the check.
  - `split volume` moves finished months of LOG.md into `LOG/YYYY-MM.md` automatically. `split topic` nominates MEMORY.md sections or INDEX.md parts once a file passes its budget and applies a nomination only with `--confirm`. Every split checks that the merged text matches the original byte for byte. It keeps a manifest, a backup, and a receipt, and it can be rolled back.
- `impact` also lists the MAP.md components and capabilities the scan touched and records both in the receipt.
- Receipt IDs now increase: `R-000001`, then `R-000002`, and so on. Versions 1.4.0 to 1.4.2 gave every receipt `R-000001`. The upgrade leaves existing receipts as they are, and `id audit` lists them.
- **A change takes two commands.** `route "<change>" --paths … --record` opens a receipt before the change; after a rename, add `--terms "<old name>"`. `verify` closes it afterwards. It rescans the old terms, checks the premises that depend on the changed paths, confirms that each new script, skill, or workflow is in CAPABILITIES.md, and lists the surfaces whose content has not changed since the receipt was opened. With one receipt pending, `verify` needs no argument. A light change still needs no receipt, and `impact --record` works as before.
- **`write` adds one checked line to a memory file.** It has eleven forms: `log`, `now`, `close`, `propose`, `promote`, `reject`, `fact`, `index`, `capability`, `map`, and `failure`. Each form finds the right place and redacts keys, tokens, email addresses, IP addresses, and home-directory user names. Before it writes, it checks that every existing line is still there, byte for byte. `close` takes an item out of In flight in NOW.md and writes the LOG.md entry in the same action. `promote` and `reject` take a proposal out of PROPOSALS.md, so the queue empties as you decide. A new month goes above the older months of a newest-first log. `--dry-run` shows the line and its place, and `write batch` reads a JSON Lines file.
- **`events` records what the CLI wrote.** `.memory/events.jsonl` gets one line for each write, receipt, contradiction, split, and ID: a sequence number, the time, the agent, the file, and the file's SHA-256 after the write. The agent's name comes from `--actor` or `WALLABY_MEMORY_ACTOR`. `events list --since <seq>` shows what changed after a point you noted. `events verify` reports an event line that was edited or removed. It also lists logged files that changed outside the CLI, and `events adopt` records those. Editing a memory file by hand stays normal: `doctor` mentions it and keeps its exit code.
- **`id` keeps one counter for each series.** `id take D` returns the next decision number, such as `D-001`. A counter starts above every number already written in the memory files and in `.memory/`, so a number you assigned by hand is never issued again. Receipts (`R`), contradictions (`C`), and failures (`F`) use the same counters, and you can add a series of your own. `write log --take D` takes the ID and writes the line in one step.
- **A quieter `doctor`.** Files that were unregistered before the first audit become a baseline. `audit` and `doctor` report only files added after it, `map sync` still lists all of them, and `audit --rebaseline` accepts the current state. The generated block in MAP.md now counts as drifted only when a top-level directory or a split file changes. New files alone no longer turn `doctor` red; the next `map sync` refreshes the counts.
- A lock file left by a run that died is removed after two minutes.
- **`audit` measures the instructions your agents load.** It finds them with no setup. The always-loaded ones are root `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, and `.github/copilot-instructions.md`; it reports their rule count and size. The on-demand ones are nested entry files, skills under `.claude/skills`, `.agents/skills`, `skills`, and `.github/skills`, and the `.cursor/rules`, `.claude/rules`, and `.github/instructions` folders; it reports how many there are and their size. A symlink or a second path to the same file counts once. The first run records the always-loaded part as a baseline, with nothing to edit. Above the baseline, `audit` and `doctor` suggest one rule in, one rule out. A rule that appears almost word for word in more than one file gets a paste-ready fix: keep it in one place and point to it from the others. All of this is report only and silent when there is nothing to report; `init` adds one line to its report. `audit --rules` gives the agent JSON for the weekly review. The agent judges which rules mean the same thing and which a tool could enforce, and asks once before installing a guardrail; `--rules-answer` records that answer. The closeout in PROMPT.md, PROMPT.zh-CN.md, AGENTS.md, and the skill adds the one-in, one-out step; the weekly guide adds the review and a table of common guardrails.
- **Memory MCP server 0.4.0**, new in this release under `extras/memory-mcp/`: one zero-dependency stdio server that opens the memory files to agents that do not load the entry file. Nine tools cover the session-start read, INDEX lookup, proposals, log notes, in-flight updates, the weekly checks, version status, capability lookup, and change routing. The last two, `memory_lookup` and `memory_route`, are read-only and call the governance CLI. `memory_locate` also reads the INDEX parts that INDEX.md points to. `memory_propose` queues facts in `PROPOSALS.md` and never writes `MEMORY.md`. Every write is redacted first. In a project with a `.memory/` directory, the three write tools go through `write`, so each call is checked and logged under the MCP client's name; without `.memory/` they write the files themselves and create nothing else. `--tools` limits what a client sees, and `--origin` tags each proposal with the task that made it.
- **health_check.py and reconcile.py 1.4.3**: health_check.py counts month volumes as registered through their volume list and reads INDEX parts as part of INDEX.md. reconcile.py reads the volumes. Both skip `.memory/`.
- **Entry-file rules**: two optional lines — search CAPABILITIES.md before you build, and run `route` or `impact` after you change a component listed in MAP.md. Added to PROMPT.md L0 and L1, PROMPT.zh-CN.md, AGENTS.md, and the installable skill, now skill version 1.2.0. The L2 upgrade check recognizes 1.4.3.
- MEMORY.md, NOW.md, INDEX.md, and LOG.md keep their 1.0.1 format.

### Migrating from 1.4.2

Nothing is required. To use the new commands:

1. Preview the CLI upgrade with `python3 scripts/memory_governance.py upgrade --source /path/to/wallaby-agent-rules/extras/memory-governance/memory_governance.py`, then add `--apply`. The upgrade replaces the CLI, keeps a backup of the old one, and changes no other file.
2. Replace `scripts/health_check.py` and `scripts/reconcile.py` with the 1.4.3 templates before your first split, so the weekly checks read volumes and INDEX parts.
3. Run `python3 scripts/memory_governance.py doctor`. If MAP.md or CAPABILITIES.md exists, the new audit may report ghost or orphan entries that already existed; files that were never registered go into the audit baseline instead, and `map sync` prints rows to paste. The first `audit` or `doctor` also records the instruction baseline, silently.
4. New files appear under `.memory/` when you first use what needs them: `rules_baseline.json` and `audit_baseline.json` with the first `doctor`, `events.jsonl` and `ids.json` with the first write, receipt, or `id take`. Your receipts, contradictions, and premises are only added to.

To try the MCP server, add it to your MCP client as shown in `extras/memory-mcp/README.md`, then run `python3 extras/memory-mcp/smoke_test.py` (38 checks on a temporary project). The governance tests run with `python3 -m unittest discover -s extras/memory-governance/tests` (109 tests); two of them install the published 1.4.0 and 1.4.2 CLIs, upgrade, and compare every file.

## 1.4.2 — 2026-10-30

**Lossless governance CLI upgrades.** New `upgrade` command: a default dry run shows current and available versions, refuses downgrades, and changes nothing. With `--apply`, it replaces only the CLI after making a backup, verifies that the new CLI starts, and restores the original if validation fails. Memory files, `.memory/` configs, receipts, and all other project files stay untouched.

### Migrating from 1.4.1

Run `python3 scripts/memory_governance.py upgrade --source /path/to/newer/memory_governance.py` to preview. Add `--apply` only after reviewing the preview. No data migration is needed.

## 1.4.1 — 2026-10-30

**Documentation: weekly reconciliation, from principles to a working routine.** New `extras/memory-governance/WEEKLY_RECONCILE.md` covers scope selection, deterministic checks, a small semantic sample, premise and contradiction review, finding ownership, a report template, and a worked rename example. No installed files change, and there is no separate Release or announcement for this patch.

### Migrating from 1.4.0

Nothing is required. Read the guide when you want to introduce a weekly review or evaluate the health of an existing memory process.

## 1.4.0 — 2026-10-30

**Memory governance becomes executable.** A new optional pack connects change conduction, premise checks, contradiction history, and verification receipts; the existing install remains valid.

- **New: `extras/memory-governance/`** — one zero-dependency CLI with nine conduction event types, three premise levels, append-only contradiction history, and impact receipts that cannot verify while old references or unread files remain. `init` never overwrites user files; `doctor` runs the complete check.
- **New: `templates/MAP.md`** — map system components, change keywords, and authoritative detail files.
- **New: `templates/CAPABILITIES.md`** — register reusable scripts, skills, templates, and jobs before building another implementation.
- **New: `templates/FAILURES.md` and `examples/FAILURES.example.md`** — a failure-to-regression format plus ten sanitized composite examples. No private project or customer incidents are included.
- **Closeout update**: when tracked work closes, LOG.md and NOW.md must be written in the same action. Pending entries use an anchor and current status, not a deferral placeholder. Updated in AGENTS.md, PROMPT.md, PROMPT.zh-CN.md, and the installable skill (now skill version 1.1.0).
- **New: `upgrade/1.3-to-1.4.md`** — the optional additions, governance installation, and closeout wording on one page. The L2 upgrade check recognizes 1.4.0.

### Migrating from 1.3.0

Nothing is required. The core file layout is unchanged. Adopt the templates or governance pack independently, then add the closeout wording if you want it. Health check 1.4.0 only adds the three new filenames to its root whitelist; reconcile.py is unchanged. See `upgrade/1.3-to-1.4.md`.

## 1.3.0 — 2026-10-14

**Skill lifecycle governance joins the repo.** One new standalone toolkit under `extras/`; nothing changes inside your project.

- **New: `extras/skill-forge/`** — Skill Forge runs the part of a skill's life that starts after creation: requirement derivation with a high-stakes checklist, generation to a measured spec, a failure ledger the skill itself writes to, and an optimize loop driven by that evidence. Three forms, one protocol: an MCP server (`mcp/`, zero dependencies, stdio, 78-assertion smoke suite), a paste-ready prompt pack (`prompt-pack/`), and a SKILL.md-compatible skill (`skill-form/`) generated from the same source. Versions independently, starting at 1.0.0. Every behavioral claim was measured on real models; the write-ups are linked from its README.
- README (EN + zh-CN): a Skill Forge note in the "New in" line and a row in "Also in this repo".
- PROMPT (EN + zh-CN): the L2 upgrade check now recognizes 1.3.0; installed files are unchanged from 1.1.0.

### Migrating from 1.2.0

Nothing to migrate. 1.3.0 adds a standalone toolkit; the files installed in your project are identical to 1.1.0, and an install that fingerprints as 1.1.0 is current.

## 1.2.0 — 2026-10-06

**The memory system, now as an installable skill.** One new distribution surface and one new tool card; nothing changes inside your project.

- **New: `skills/agent-memory-rules/`** — the whole system packaged as a SKILL.md: what gets built (entry file, MEMORY.md, NOW.md, INDEX.md, LOG.md), the standing rules, the closeout ritual, and both check scripts bundled under `scripts/`. Install into Hermes Agent with `hermes skills install Dawncoral/wallaby-agent-rules/skills/agent-memory-rules`; the same directory works with any tool that reads the SKILL.md convention. The skill versions independently, starting at 1.0.0. Passes the Hermes community security scan at the cleanest verdict (safe — no findings beyond informational notes).
- **New: `templates/integrations/hermes.md`** — entry file, three gotchas verified on Hermes v0.21.5 (only the entry file is auto-injected — MEMORY.md is pulled in by the protocol rule; context files pass a prompt-injection scan; oversized files truncate head/tail against a cap that scales with the model's context window, 20K chars floor), and the 30-second self-check.
- README (EN + zh-CN): Hermes row in the tool table, a third get-started path, and the `skills/` listing.

### Migrating from 1.1.0

Nothing to migrate. 1.2.0 adds distribution surfaces; the files installed in your project are identical to 1.1.0, and an install that fingerprints as 1.1.0 is current.

## 1.1.0 — 2026-10-06

**Hygiene layer, hardened by our own failure log.** Three additions to `health_check.py` (now ten scans), one protocol rule change, and one design boundary made explicit. Every addition maps to a failure mode we logged running this system on our own business — 45 dated cases as of today.

**Added**

- **MEMORY.md aging** (protocol + scan 8): a threshold-triggered rule replaces "nothing ages out". Past the soft wall (~150 dated lines or ~8k estimated tokens, CJK-weighted), facts idle 30+ days move to `LOG.md` at the next closeout; below the wall, nothing happens and nothing nags. The health check lists the demote candidates. Calibrated to the ranges we run internally.
- **Secrets hygiene** (scan 9): credential files (`.env`, `.credentials/`) tracked by git, and common key patterns (`sk-…`, `AKIA…`, private-key blocks, `ghp_…`, `xox…-…`) in text files, are flagged. Placeholders and examples are whitelisted; `.credentials/` may exist, it just may not be committed. It is a reminder, not a safety net — the real defense is the habit.
- **Commit-silence detection** (scan 10): when the last git commit is newer than the newest dated entry in `NOW.md`/`LOG.md`, work happened with no record — flagged. Skipped without `.git` (fail-open).
- **`extras/pre-commit.sample`**: an optional 23-line hook for those who want enforcement. It stays a sample on purpose: detection plus the closeout rhythm is the system; a blocking hook gets bypassed (`--no-verify`) the first time it annoys.

**Changed**

- `MEMORY.md` pointer discipline: one dated line per fact *with a pointer to where the detail lives* — the detail itself never gets inlined.
- `INDEX.md` scope made explicit (EN + zh-CN): it maps documents and knowledge files; code is tracked by git and the changelog, not duplicated in the index.
- The receipts line now links the 45-case failure taxonomy write-up.
- Version markers move to `<!-- wallaby-agent-rules 1.1.0 -->` on changed files.

**Migrating from 1.0.x**: nothing breaks. Paste the L2 prompt — it will offer the new `health_check.py` (scaffolding swap), the aging clause, and the pointer-discipline wording as approve-item-by-item diffs.

## 1.0.1 — 2026-10-06

**Ordering semantics fix (EN + zh-CN).** `NOW.md` updates were scheduled "at the end of every task" while `INDEX.md` registration was already "the moment it is created" — one protocol, two cadences, which quietly teaches "state can be backfilled". Both files now say: update `NOW.md` the moment tracked work moves; register new files the moment they are created. No action needed for existing users; adopting the wording is a one-line edit. (Patch — no Release, per RELEASE_CHECKLIST.)

## 1.0.0 — 2026-10-04

**Renumbered to semantic versioning.** All earlier public iterations (v1 → v4.1, September–October 2026) are folded into this 1.0.0; their details are preserved under "Pre-1.0 history" below. From here on: **patch** (1.0.1) = fixes and small adjustments, **minor** (1.1.0) = feature-level additions, **major** (1.4.0) = theme-level or breaking change. Cadence rules live in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

Everything in the repo today — the closeout ritual, the reconcile audit, trust-building mode, the tool integrations, the code-version module, the Chinese edition, MIT + Commons Clause licensing — is 1.0.0.

**Migrating from a pre-1.0 version**: your files carry `vX` markers; treat them as the same system. Paste the L2 prompt or read [upgrade/pre-1.0.md](upgrade/pre-1.0.md) — nothing breaks, nothing is required.

## Pre-1.0 history

## v4.1 — 2026-10-04

Theme: **Memory covers versions too — and it speaks Chinese.** Two additions, one structural, one linguistic.

**Added**

- **Code & releases memory module** (conditional): a `## Code & releases` section in the entry file for projects that involve code — the current released/deployed version becomes a dated memory fact updated the moment it changes; every release, migration, or rollback gets a dated log line with the commit or tag; deploys require a committed tree (local repo = source of truth). The L1 interview mounts it via a new question 2 ("Does this project involve writing or maintaining code?") and skips it entirely for non-code projects; L0 assumes code. L3's closeout triage gains a version-state question.
- **Chinese edition**: `README.zh-CN.md` + `PROMPT.zh-CN.md` — the full system in Chinese, same prompts, same logic.

**Changed**

- L1 is now a 9-question interview (the code-or-not gate joins).
- Version markers move to `<!-- wallaby-agent-rules v4.1 -->` on changed files.

## Migrating from v4 / v4.0.1

Nothing breaks. Code projects: paste L2 and it will offer the `## Code & releases` section as an optional addition. Non-code projects: nothing to do.

## v4.0.1 — 2026-10-04

**Licensing**: MIT + [Commons Clause](LICENSE) — free for personal projects, research, and use inside your own organization; selling it (bundled, hosted, or as paid services built on it) requires a commercial license — see [COMMERCIAL.md](COMMERCIAL.md). Commits prior to this release remain under plain MIT.

## v4 — 2026-10-04

Theme: **Trust is earned before it is assumed.** v3 taught the system to close; v4 makes new memory earn its way in — and makes the system easier to land in your tool.

**Added**

- **Trust-building mode** (default ON for new installs): for the first two weeks, new `MEMORY.md` entries are proposed at session end (⏳ pending, dated, sourced) and become permanent only after your yes. It expires two weeks after install, or the moment you say "trust mode off". L0 enables it by default; L1 gains an 8th question; L3 proposes instead of writing while it is active.
- **Tool integration matrix** in README + per-tool cards in `templates/integrations/`: Claude Code, Codex, Cursor, GitHub Copilot, OpenHands, Gemini CLI — entry file, gotchas, and a 30-second self-check for each.
- `upgrade/v3-to-v4.md` — the one-page upgrade card.
- **GitHub Releases from v4 onward**: every version ships as a Release with migration notes, so watchers get notified. (This is the first one.)

**Changed**

- Version markers move to `<!-- wallaby-agent-rules v4 -->` on the files that changed (README, PROMPT, this changelog, and the new files).

**Unchanged**

- The upgrade rules: add, never overwrite; your content is sacred; nothing changes without your confirmation. `health_check.py` / `reconcile.py` are unchanged since v3.1 and remain the only outright-replaceable files.

## Migrating from v3.1

Nothing breaks and nothing is required. Two options:

1. Paste the **L2 — Upgrade check** prompt; it will offer the optional trust-building section, a pointer to your tool's integration card, and the v4 marker — item by item, your call.
2. Or read the one-page card: `upgrade/v3-to-v4.md`.

## v3.1 — 2026-10-01

Theme: **Memory is not written, it is audited.** v3 kept the system alive day to day; v3.1 catches the days you skipped.

**Added**

- `templates/reconcile.py` — zero-dependency weekly audit, two scans: closure contradictions (LOG.md claims something is done while NOW.md still lists it in flight) and evidence-free closures (a "done" with no path, ticket, or link to verify against). Same zero dependencies, same exit-code contract as `health_check.py`.
- The L0/L1 installs now build `scripts/reconcile.py` alongside the health check; the L2 upgrade check detects v3.1 by its presence.

**Changed**

- Version markers move to `<!-- wallaby-agent-rules v3.1 -->` on the files that changed (README, PROMPT, this changelog).

**Unchanged**

- The upgrade rules: add, never overwrite. Like `health_check.py`, `reconcile.py` is scaffolding — the upgrade may offer to replace it outright.

## Migrating from v3

1. Copy `templates/reconcile.py` into your project as `scripts/reconcile.py`.
2. Run it next to the health check, weekly: `python3 scripts/reconcile.py`.
3. Optionally paste the **L2 — Upgrade check** prompt to refresh the version marker in your entry file.

## v3 — 2026-09-29

Theme: **It remembers because you close.** v2 installed the system; v3 keeps it alive day to day.

**Added**

- `PROMPT.md` — a fourth paste-in prompt: **L3 — Closeout ritual** (four-question triage, drift check, report). The interview becomes the **7-question** interview: the new question installs your own ritual words.
- `## Ritual words` section in the entry-file spec (L0/L1): say "wrap up" and the AI runs the closeout; "note this" logs a conclusion; "that's wrong" records a failure. Defaults included — the point is to use *your* words.
- `templates/health_check.py` — four new scans: NOW.md entries idle past 30 days; INDEX.md registrations pointing at missing files; entry files past the size wall — bytes, lines, or estimated tokens, whichever bursts first (CJK text fills byte budgets ~3x faster, so the script counts all three); MEMORY.md bullets with no date. Same zero dependencies, same exit codes.
- `examples/NOW.example.md`, `examples/INDEX.example.md` — what "good" looks like two weeks in, not just on day one.

**Changed**

- Version markers move to `<!-- wallaby-agent-rules v3 -->`.
- README roadmap updated: the closeout ritual and the deeper health check shipped here; deeper governance (architecture review, managed oversight) is planned as a hosted offering rather than an open drop.

**Unchanged**

- The upgrade rules: add, never overwrite; your content is sacred; you approve item by item.

## Migrating from v2

The v1→v2 rules still apply — add, never overwrite; your content is sacred; you confirm before anything moves — with one explicit exception: **`health_check.py` is scaffolding.** It contains none of your content, so the upgrade offers to replace it outright.

1. Paste the **L2 — Upgrade check** prompt from `PROMPT.md`; approve item by item.
2. Replace `scripts/health_check.py` with the v3 version (seven scans).
3. Add the `## Ritual words` section to your entry file — the defaults, or your own words.
4. Try the closeout once via **L3**; then hang it on your word.

## v2 — 2026-09-21

Theme: **AI remembers, you find.** The repo grows from a template pack into a two-prompt onboarding system.

**Added**

- `PROMPT.md` — three paste-in prompts: L0 one-click install (all defaults), L1 6-question interview (tuned build), L2 upgrade check (incremental migration).
- `templates/NOW.md`, `templates/INDEX.md`, `templates/LOG.md` — plain-named templates for current state, the project map, and the dated log.
- `templates/health_check.py` — zero-dependency weekly check: stray root files, generated artifacts (.zip/.tmp/.pyc/.log) inside the project, .md files missing from INDEX.md. Exit 0 clean / 1 findings.
- `CHANGELOG.md` — this file.
- Version markers: every user-facing Markdown file now opens with `<!-- wallaby-agent-rules v2 -->`.

**Changed**

- `README.md` rewritten around the two-prompt onboarding flow: pain contrast, two paths, what you get, updating, roadmap.
- `COLD_START.md` superseded by `PROMPT.md`; kept as a short pointer so existing links do not break.

**Unchanged**

- `AGENTS.md` and `MEMORY.md` v1 starter templates (token-budget discipline, three-tier memory, stakeholder register) remain valid; `examples/` untouched.

## Migrating from v1

Three principles: **add, never overwrite** — new files are simply created, existing-file changes are only proposed as diffs. **Your content is sacred** — every line you wrote stays untouched. **You confirm before anything moves** — the AI produces a checklist, you approve item by item.

Three steps:

1. Copy the new pieces into your project — `templates/NOW.md`, `templates/INDEX.md`, `templates/LOG.md`, `templates/health_check.py` (as `scripts/health_check.py`). Zero changes to your existing files required.
2. For the new usage flow (one-click install, interview, upgrade check), read [README.md](README.md) and [PROMPT.md](PROMPT.md).
3. If you bootstrapped with `COLD_START.md`, switch to the L0 section of [PROMPT.md](PROMPT.md) for new projects — and run its **L2 — Upgrade check** prompt in your existing project to get a personalized migration checklist.

## v1 — 2026-09-17

Initial public release (7 commits):

- `AGENTS.md` token-budget starter template: positive rules plus a forbidden list (no tests for presentational UI, no browser-automation acceptance testing, no out-of-scope refactoring, no unrequested features, no prose in instruction files).
- `MEMORY.md` three-tier memory convention (Active / Standby / Dormant) with the 30-day downgrade rule and the example file `examples/MEMORY.example.md`.
- Delta-audit discipline: audit by baseline, close items on live evidence, not records.
- Stakeholder register: PMP-inspired perspective rules for people-facing output.
- `COLD_START.md`: paste-in bootstrap prompt — recon, build the governance files, adopt standing rules, pick a reconciliation mode (cron / weekly self-check / trigger words), report with a to-confirm list.
- MIT license.

## Unreleased

- The governance CLI and Memory MCP can now identify the agent that launched them when one agent runs inside another. Check the result with `events whoami --json` or `memory_status`. Set `WALLABY_MEMORY_PROCESS_DETECTION=0` to skip the process check.
- `wallaby-memory init` can now add WorkBuddy to a project. It writes the server entry under `mcpServers` in `.workbuddy/mcp.json`, the path in WorkBuddy's desktop guide. WorkBuddy Code uses the same `.mcp.json` file as Claude Code.
- The Command Code mod in `extras/command-code/` uses the existing project files for `/recall`, `/handoff` and `/memory-check`. The repository now declares its mod entry point in a private root manifest. The npm CLI still lives in `extras/memory-cli/npm/`.
- Command Code now shares release notices with Memory MCP. The default GitHub install checks for stable releases when an interactive session starts or resumes. Run `cmd mods update` to update all configured mods.
- The governance CLI now includes `replay`. Your agent can test a past routing mistake with and without one example from a skill description, then check which other requests changed. The CLI scores the replies without editing the project.
- `replay --case` lets the agent select rows from separate reports. If you have labeled requests but no recorded mistakes, `replay --baseline` checks how the current description handles them.
- `verify --json` separates file checks from pending human reviews. A scoped manual P0 or P1 keeps a route receipt open. Use `--review` with an existing approval to close that receipt.
- `replay` recognizes behavior suites and explains which routing evidence is missing. The governance examples include a local check for stale files in a ZIP or wheel.
- When a client reports `executor-mcp` or `mcp-test-client`, Memory MCP now checks which app started the server and falls back to environment variables. Unidentified writers stay under `cli`. Grok writes use `grok` across MCP servers.
- Skill Forge MCP 1.2.1 checks for actions that follow a review and points to the first line that may lack a safeguard. Its optimizer can compare results from two runs and report which cases regressed. See the [Skill Forge example](extras/skill-forge/mcp/README.md#compare-two-runs).
