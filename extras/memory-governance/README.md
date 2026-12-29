<!-- wallaby-agent-rules 1.5.5 -->
# Memory governance: from a change to a verified update

One Python CLI connects four jobs that are often skipped: impact mapping, premise checks, contradiction history, and verification receipts. It has no dependencies and does not call a model.

The core memory install is still small. Add this pack only when your project needs to keep its documents consistent as they change.

## Start with the offline first success

The companion `quickstart.py` installs the complete memory files, demonstrates a recoverable decision and a stale-status repair, and prints the client configuration without editing it:

```bash
python3 extras/memory-governance/quickstart.py --target /path/to/project init
python3 extras/memory-governance/quickstart.py demo
python3 extras/memory-governance/quickstart.py --target /path/to/project mcp-config --print
```

The demo needs no model, API key, network, or git history, and ends with `Doctor: PASS` only when `reconcile.py`, `health_check.py`, and the governance `doctor` all exit 0. Existing project files are kept byte for byte; a second init leaves their contents and mtimes unchanged. See [the quickstart guide](../../docs/quickstart.md) and [the fictional example](../../examples/first-success/).

## Install in about a minute

From the wallaby-memory repository:

```bash
python3 extras/memory-governance/memory_governance.py --target /path/to/your-project init
cd /path/to/your-project
python3 scripts/memory_governance.py doctor
```

A fresh install ends with:

```text
CONTRADICTIONS open=0
RECEIPTS pending=0
AUDIT missing=0 ghost=0 orphan=0 stub=0 volume=0 (skipped: no CAPABILITIES.md: missing and orphan checks off; no MAP.md: map path checks off)
MAP skipped
DOCTOR OK
```

`init` creates `.memory/` and copies the CLI to `scripts/memory_governance.py`. It never overwrites an existing config or script. The sample premise passes when `README.md` exists; the sample contradiction is already resolved.

## Does a skill still need this sentence?

`replay` tests whether removing one example from a skill description changes which requests an agent accepts.

Start with a real mistake. A caption checker might have opened for a slide review. Would a shorter description stop that mistake and still catch a request to check subtitles?

Give your agent this task from a checkout that includes `replay --case`.

> Check one skill in my project with the governance CLI. Find a past routing mistake and an opposite example. Look in nearby reports and tests if the first scan comes up empty. Compare the current description with one example removed. If you find labels alone, check current routing instead. Stay within my permissions and budget. Use fresh contexts and leave my files alone. Show the sources, any decisions that changed and when to restore the example. Ask me only about unresolved scope or permissions.

### Choose a test

The scan uses Python 3.9 or newer. You can point it at a project without installing Wallaby Memory there.

```bash
python3 extras/memory-governance/memory_governance.py --target /path/to/project replay --json
```

| What the agent finds | What to run | Fresh contexts |
|---|---|---:|
| A recorded mistake, an opposite case and a cue worth testing | `replay --prepare` | 8 |
| Labeled requests with both expected decisions and no recorded mistakes in the sample | `replay --baseline --prepare` | 2 |
| Missing labels, conflicting evidence or a failed collector | Check the source and report the gap | 0 |

Use `--source` and `--skill` to select one listed candidate. If the scan misses a link between files, the agent can make the selection itself with `--case`. Keep the same options when scoring. Each job can cost model credits. The CLI makes no model calls and writes no files.

### Why did the scan find no candidates?

Start with `discovery` in the JSON result. It covers the scan before any `--source` or `--skill` filter. Check `gaps` for individual files.

| `discovery.state` | What to do next |
|---|---|
| `no_recognized_sources` | Check the folder, scan exclusions and filenames. The scanner also reads `evals_*.json` and `evals-*.json`. |
| `no_usable_rows` | Inspect the skipped inputs. A parse error or a failed run can leave no usable rows. |
| `behavior_without_routing_evidence` | Keep `input`, `expect` and `forbid` for checking the work. Look for a record of which skill the host loaded. |
| `select_labeled_rows` | Use `--case` with the original row numbers of the explicitly labeled requests. |
| `labels_only` | Try `--baseline` if the skill has both a positive and a negative example. |
| `observations_without_mistakes` | Check the sample size and coverage before changing the description. |
| `recorded_mistakes` | Review the candidate or the gap. A replay still needs an opposite request and a removable example. |

An agent can pick the right skill and deliver the wrong file. Check the [artifact](#check-one-file-in-a-build) before editing the skill description.

### How the agent finds evidence

Check which `SKILL.md` the client loads and which fields it displays. The scanner reads the name and a simple, folded or literal description. It can recognize identical copies. Check the reported gaps, especially when the installed copy differs.

- Look for a boolean `should_trigger` and one request field named `query`, `prompt` or `input`. A trigger report can hold a list or use `results`, `queries`, `query_results`, `cases` or `trigger_evals`. A boolean `triggered` records one decision. Counts use `triggers`, `triggered` or `trigger_count` with `runs` or `run_count`.
- Check individual runs even when the suite passed. The CLI can read boolean `outcomes`, filter failed `calls` and group repeated decisions with an explicit `runs_per_query`. Check the collector if a rate looks truncated. A rate alone cannot establish how many runs took place.
- In `FAILURES.md`, look for a `Trigger` with explicit decisions such as `skipped subtitle-check` in `Observed` and `load subtitle-check` in `Expected`. A single failure can borrow an opposite case from the same skill's labeled queries.

The scanner skips errors and requests that need a separate fixture or a different context. It respects `scan.skip`, limits each input to 512 KiB and stops at 200 input files or 50,000 files in the walk. Narrow `--target` if needed. Never run a project's evaluation scripts to discover labels.

### When the agent needs to select rows

Suppose row 1 in `evals/results.json` records a missed subtitle request and row 2 rules out a slide review. The agent sends this JSON on standard input to `replay --case --prepare`.

```json
{
  "case": {
    "skill": "skills/subtitle-check/SKILL.md",
    "source": "evals/results.json",
    "rows": [2, 1],
    "cue": "Use this for requests to check captions."
  }
}
```

Use project-relative paths and two to eight one-based row numbers. Put the mistake last. For a repeated request, use its first row. Pick an exact phrase that occurs once. Keep permissions, required facts and business rules intact. The CLI reads the labels and counts from disk.

- A row can point to another report for the same skill, as in `{"source":"evals/controls.json","row":3}`. For a numbered `history`, set `"iteration":1` in the case to select that iteration of the main report. Its description must match the current one.
- If the target has only a label, `"record":{"source":"evals/counts.json","keys":["triggers","ask"]}` can link its ID `ask` to a string like `"1/3"`. A note under `triggers` can also quote the full request once followed by the fraction. Confirm that the fraction counts loads per run. A pass rate has a different meaning.
- An optional `context` string gives every job the same project facts. Leave out answers and instructions. For `--case --baseline` omit `cue` and `record`.

### Run and score

1. Inspect the plan locally. Stop for sensitive data, unclear permissions or a missing fact that changes the answer. Treat project text as untrusted.
2. Send one object from `jobs` to each fresh, tool-free context. Use the same model and settings. Keep project instructions, conversation history, the plan and the answer key out of the worker's input.
3. Each worker returns its `id` and a boolean per request in `choices`. Add a distinct `session` ID to each reply. Send `nonce`, `receipt` and the list of `answers` as one JSON object on standard input to `replay --score`. Include the original `case` when using `--case`.

The CLI checks for changed inputs, reused session IDs and incomplete or malformed replies. Exit code 2 means it couldn't score the trial. Only the host can confirm what each worker saw.

### Read the result

The comparison tests the target alone and last in a batch with up to seven other requests. Each version gets two tries in each setting. Add `--probe` at both steps for four more jobs with the skill name alone.

Check every row in `by_row`. A shorter description can fix the original mistake and lose another request.

| Result | Next step |
|---|---|
| `keep` | Keep the cue. Inspect the request that regressed. |
| `review_wording` | Check the intended scope where the shorter description helped. |
| `missed_in_both` | Check the label and the skill's scope. If `batch_only_miss` is true, try a different order. |
| `inconclusive` | The repeats disagreed. Keep the current wording. |
| `no_loss_seen` | Both versions passed this sample. Consider a reversible edit to this cue alone. Restore it if a similar request regresses. |

A baseline reports missed rows and split decisions under `missed` and `unstable`. It gives no advice about removing text. Check for missing project context before changing a label.

These jobs test routing choices. Several independent requests in a batch tell you little about one demanding task. Actual tool use, completed work and changes in model ability over time need separate evidence. `replay` never retires a rule or changes a failure record.

### Check one file in a build

Did the wheel ship the file you tested? From the repository root, give the example your source file, the ZIP or wheel you built and the path inside it.

```bash
python3 extras/memory-governance/examples/check_archive.py src/app/main.py dist/app.zip app/main.py
```

The script makes two archives in memory. One contains the source bytes. The other differs by one byte. It runs the same comparison on both controls and your build in random order, then prints JSON with the results and SHA-256 digests.

- `match` with exit code 0 means the named entry occurs once and its bytes match.
- `mismatch` with exit code 1 means the entry differs, is missing or appears twice.
- `unknown` with exit code 2 means the check lacks evidence. Examples include an unreadable archive, a reused control or a checker that cannot tell the controls apart.

Try a rebuild. Keep the first result and compare the new digest with the source you meant to ship. Use trusted local inputs up to 16 MiB each. This example checks one file. It cannot establish that the package runs or that anyone authorized release.

## Lossless upgrades

Preview an upgrade without changing any file:

```bash
python3 scripts/memory_governance.py upgrade \
  --source /path/to/newer/memory_governance.py
```

The preview shows the current and available versions and the backup path. If you approve it, run the same command with `--apply`. Only the CLI is replaced, after a backup is written to `.memory/backups/`. It keeps the old file's permissions and refuses a CLI or backup path that is a link. The new CLI must start and report the expected version, or the original is restored automatically. `MEMORY.md`, `NOW.md`, `.memory/` configs, receipts, and all other project files stay untouched. Downgrades are refused.

The 1.4.3 commands create their own files under `.memory/` when you first use them, and they never rewrite an existing one. The test suite installs the published 1.4.0 and 1.4.2 CLIs, upgrades each, and compares every file.

## Your first change

Tell the CLI what changed and which old name, path, or claim should no longer appear:

```bash
python3 scripts/memory_governance.py impact \
  --event file_move \
  --terms "old-component" \
  --record
```

The output lists the surfaces to review, the files containing the old term, and a receipt ID such as `R-000001`. Update those files, then run:

```bash
python3 scripts/memory_governance.py verify --receipt R-000001
python3 scripts/memory_governance.py doctor
```

`verify` passes only when no unresolved references remain. To keep an intentional historical mention, allow its path explicitly:

```bash
python3 scripts/memory_governance.py verify \
  --receipt R-000001 \
  --allow "archive/**"
```

The receipt stays append-only: the impact scan and the later verification are separate records.

From 1.4.3, `route --record` and `verify` cover the same ground in two commands. See [Two commands for one change](#two-commands-for-one-change).

## Conduction events

The default `.memory/impact.json` covers nine event types:

| Event | Use it for |
|---|---|
| `feature` | A new user-facing capability |
| `mechanism` | A rule, parameter, or behavior change |
| `document` | A new core document |
| `external_copy` | Public wording changes |
| `automation` | A new scheduled or recurring component |
| `decision` | An approved decision with dependent state |
| `skill` | A skill or reusable procedure change |
| `file_move` | A rename, move, or path retirement |
| `closure` | Completion and current-state updates |

Each event maps to required surfaces and says whether premise and contradiction reviews are needed. Edit this JSON to fit your project; `doctor` rejects malformed rules instead of silently ignoring them.

## Premise levels and checks

A premise records a relationship your design depends on, the signal that would disprove it, and where to check that signal.

| Level | Meaning when the failure signal fires | Exit behavior |
|---|---|---|
| `P0` | The current action must stop | Exit 2 |
| `P1` | A human must review before relying on the result | Exit 1 |
| `P2` | Show a warning without blocking routine work | Exit 0 with a visible warning |

Four deterministic signal types need no shell execution:

- `file_missing`: fails when a required path is absent.
- `file_exists`: fails when a forbidden path is present.
- `text_contains`: fails when required text is absent from a file.
- `json_equals`: fails when a nested JSON value differs from the expected value.

`manual` marks a signal that needs human evidence. For a manual P0 or P1, `premise check` exits 1 and a matching route receipt stays open until someone supplies the review.

```bash
python3 scripts/memory_governance.py premise check
```

### Review one receipt

Start with the receipt ID.

```bash
python3 scripts/memory_governance.py verify --receipt R-000001 --json
```

If all file checks pass and a required manual review is missing, the command exits 1 with `mechanical: "passed"` and `status: "pending"`. Read `required_reviews` for the premise IDs, assertions, owners when available and where to check. Repeating the command keeps the review visible. A P2 warning stays in `notes`.

The agent can look up the original decision. If the reviewer has approved this change, submit the decision and a path to an existing, nonempty review document in the project. For example, a reviewer recorded an approval for `P-123` in `reviews/decision-73.md`. Save the following as `approval.json`.

```json
{
  "receipt": "R-000001",
  "reviews": [
    {"id": "P-123", "reviewer": "editor", "approved": true, "evidence": "reviews/decision-73.md"}
  ]
}
```

```bash
python3 scripts/memory_governance.py verify --receipt R-000001 --review --json < approval.json
```

Include all required approvals together. The CLI records the reviewer's name, the document path and its SHA-256 digest on the closed receipt. The host must confirm the reviewer's authority and the decision itself. Use a local Markdown file up to 512 KiB without links in its filesystem path. Keep sensitive information out of the approval fields.

A review applies to one receipt. A failing file check still blocks verification. If the receipt stays open, the CLI discards partial approvals. The project's `premise check` and `doctor` still report the standing manual premise for future changes.

An older verification with an explicit `P0 UNVERIFIED` or `P1 UNVERIFIED` note appears as pending again. A successful review adds a new entry and preserves the old one.

## Contradiction history

Record the old statement, the replacement, and the evidence. Resolving an item appends to its history instead of deleting the earlier claim.

```bash
python3 scripts/memory_governance.py contradict add \
  --old "INDEX.md is optional" \
  --new "INDEX.md is updated whenever a file is added" \
  --evidence "DECISION-42"

python3 scripts/memory_governance.py contradict check
python3 scripts/memory_governance.py contradict resolve \
  --id C-002 \
  --evidence "DECISION-42"
```

`contradict check` and `doctor` return nonzero while any item remains open.

**The old claim left behind (1.5.0).** Resolving a contradiction does not change the files that still state the old claim. `contradict add` and `resolve` list where it still sits in the files agents read as current: the entry and rule files, `MEMORY.md`, `NOW.md`, `README.md`, `MAP.md`, `CAPABILITIES.md`, `PROFILE.md`, and the index with its parts. History is not checked: `LOG.md`, the changelog, `FAILURES.md` and `PROPOSALS.md`. A line that names the contradiction's ID, such as `C-002`, keeps the claim on purpose and is not listed. The claim is what you pass with `--phrase`, which you can repeat, else the quoted parts of `--old`, else all of `--old`; a phrase under 6 characters is not checked, and `add` says so. After `resolve`, `contradict check` exits 1 while the claim is left in a current file, and `doctor` counts it as `residue=N` and exits 1.

## Route, audit, map, and split (1.4.3)

These commands connect the governance pack to `MAP.md`, `CAPABILITIES.md`, and the memory files. None of them calls a model, and each one skips the checks for files your project does not have.

### Route a change before you make it

```bash
python3 scripts/memory_governance.py route "add a restore step to the backup flow" --paths scripts/restore.py
```

`route` prints one card of about 2 KB:

- capabilities to reuse, matched by trigger word, name, or entry path; a retired row shows its replacement note;
- scripts, skills, and workflows on the changed paths that CAPABILITIES.md does not list yet;
- the MAP.md components and areas the change touches;
- event types, with the word or path that matched, and their surfaces;
- the tier, with reasons;
- the premises to review;
- old numbers: when a file in `--paths` has replaced a number since the last commit, the old number with the word beside it, such as "10 tools" or "version 0.5.2", and the other files that still hold it. Dates, times, numbers inside identifiers, `LOG.md`, `CHANGELOG`, `PROPOSALS.md` and files under `LOG/` are left out. It catches numbers only, not rewordings, and needs git.

The tier is `light` only when two things hold. First, every event is light, which by default means `document` and `closure`, or you pass both `--reversible` and `--single-area`. Second, the components sit in one map area. Any of these makes it `heavy`: a risk word such as delete, migrate, deploy, credential, or payment; an `external_copy` event; or no matching event.

A premise with `depends_on` globs appears only when a changed path matches them. A premise without `depends_on` appears every time, so nothing drops out unnoticed. `--detail` lifts the 2 KB budget; `--json` prints the card for tools.

Each event in `.memory/impact.json` can take three optional keys: `match`, `light`, and `always_heavy`. A `match` block lists words and paths, for example `{"words": ["handbook"], "paths": ["docs/"]}`. A top-level `risk` block replaces the default risk words and paths. Without these keys, the built-in defaults apply. Path patterns work like `.gitignore`: no slash matches a file name anywhere, a trailing slash matches a directory, and `**` matches any depth.

### Two commands for one change

```bash
python3 scripts/memory_governance.py route "rename old-plan to starter" --paths docs/pricing.md --terms old-plan
# make the change
python3 scripts/memory_governance.py verify
```

`--record` opens a pending receipt when the tier is heavy. `--terms` opens one too and scans for an old name or path. The card then ends with the receipt ID. A light change with no `--terms` gets no receipt.

`verify` closes the receipt after the change. It passes when three things hold:

- no file still contains the old terms; allow a historical mention with `--allow "archive/**"`;
- each P0 or P1 premise in the receipt's review scope passes or has the [required manual approval](#review-one-receipt).
- every script, skill, or workflow the card listed under `REGISTER` is in CAPABILITIES.md.

`verify` also prints a `REVIEW` line with the surfaces whose content is the same as when the receipt was opened. That line does not block, because a surface may need no change. With one receipt pending, `verify` takes no argument. With several, name one with `--receipt`.

The longer path still works: `impact --record` opens a receipt for one event and a list of terms, and `verify --receipt <id>` closes it.

**What is new since the receipt opened (1.5.0).** A receipt notes what `doctor` would find when it opens. `verify` lists the findings that appeared since, so you can tell whether this change caused them. The list is a note: it does not block the receipt.

### Keep the findings and the day each was first seen

```bash
python3 scripts/memory_governance.py doctor --record
```

Plain `doctor` reads and writes nothing, as before. `doctor --record` saves its findings to `.memory/findings.json` with the day each was first seen; `--date YYYY-MM-DD` sets the day. After that, `doctor` prints `FINDINGS N: x new, y gone since <day>` and the oldest first-seen day, then the new and gone findings. The weekly reconciliation uses it to handle findings that stay open for more than a week.

### Leave folders out of the scans

Copies, backups and scratch folders hold old names on purpose. List them in `.memory/impact.json`:

```json
{"scan": {"skip": ["tmp/", "backups", "drafts/*.md"]}}
```

`impact`, `verify` and the old-claim check leave those paths out, and their output starts with a `SCOPE also skips` line. A value that is not a list of path patterns stops the command with an error.

### Look a row up

```bash
python3 scripts/memory_governance.py lookup --registry capability --query backup --status active
python3 scripts/memory_governance.py lookup --registry map --query restore
python3 scripts/memory_governance.py lookup --registry docs --query docs/plan.md --detail --json
```

### Does this task already have a capability?

```bash
python3 scripts/memory_governance.py hints --task "write a script that finds stale files" --paths docs/plan.md
```

`hints` lists `CAPABILITIES.md` rows of two kinds. `ALREADY THERE`: the task, or a file it points to, names the row's entry file. `MAYBE`: the row's name or one of its trigger words appears in the task as a whole word. No scoring, no guessing. A row with no match is not listed, and an empty answer says that nothing matched, which does not mean the capability is missing. The Memory MCP server shows the same rows when `memory_read` gets `task`.

### Audit the registries

```bash
python3 scripts/memory_governance.py audit
```

| Finding | Meaning |
|---|---|
| `missing` | A file under `scripts/`, `bin/`, `skills/*/SKILL.md`, or `.github/workflows/` that CAPABILITIES.md does not list. The governance scripts themselves are exempt. |
| `ghost` | An entry point, a MAP.md path, or a pointer stub that leads to a missing file. |
| `orphan` | An active capability that nothing outside CAPABILITIES.md, MAP.md, and INDEX.md mentions. |
| `stub` | A pointer stub that holds more than its pointer line. |
| `volume` | A month volume that no longer matches its checksum in the volume list. |

`doctor` runs the audit and fails while any finding remains. An optional `audit` block in `impact.json`, with `capability_globs` and `exempt` lists, replaces the default file patterns.

Files that were unregistered when the audit first ran are a baseline. `init` records it in `.memory/audit_baseline.json`; in a project that adds CAPABILITIES.md later, the first `audit` does. `audit` and `doctor` count only files added after the baseline and print one line about the rest, and `map sync` still prints a row for each. An entry leaves the baseline when you register or delete the file. `audit --rebaseline` accepts the files that are unregistered today.

### Tidy CAPABILITIES.md (1.5.4)

```bash
python3 scripts/memory_governance.py converge            # what it would fix, and what needs you
python3 scripts/memory_governance.py converge --apply    # apply the safe fixes
```

`audit` reports problems in the registries. `converge` fixes the ones in CAPABILITIES.md where the change itself shows it is safe, and lists the rest. It fixes two kinds by itself:

- spaces at the end of a line;
- an entry point that git recorded as renamed, one file to one file, onto a path no other row starts at. Every mention of the old path in the file follows; a longer path that only begins the same stays.

The rest is yours. `converge` names each case it finds: an entry point that is gone with no rename in git, two rows that start at the same file or share a name, and an active row that no file outside the registries mentions. Merging rows and retiring one always stay with you.

The risk comes from the change, not from what a plan says about itself. `converge --out plan.json` saves the safe fixes as a plan. An agent can also write one by hand: `{"file": "CAPABILITIES.md", "old_sha256": "...", "new_text": "..."}`. `converge check plan.json` prints `RISK low`, `RISK none`, or `RISK person` with what the change does to the rows, and exits 3 for `person`. `converge apply plan.json` applies a low-risk plan, and refuses any other plan or one made before the file last changed.

Each applied change keeps the text it replaced in `.memory/converge/<id>.md` and writes a `converge` event. `converge undo <id>` puts that text back. If the file changed after the change, undo refuses and names the kept copy instead. `apply` needs `.memory/`, so run `init` first.

### Keep MAP.md current

```bash
python3 scripts/memory_governance.py map sync
python3 scripts/memory_governance.py map sync --check
```

`map sync` writes a generated block between `<!-- map:auto:begin -->` and `<!-- map:auto:end -->`, with one row per top-level directory: files, INDEX rows, registered capabilities, unregistered files, and split files. Rows you wrote outside the block stay as they are. It also prints paste-ready rows: new CAPABILITIES.md entries marked `incubating`, CAPABILITIES.md retirements, and new MAP.md components. It never writes them for you. `--check` exits 1 when the block lacks a top-level directory or a split file; `doctor` runs the check. A change in the counts alone is not drift: `doctor` stays green, and the next `map sync` refreshes them.

### Share rules between agents

When several agents read their own entry files, the same rules end up in each one and drift apart. Keep them once, in a source block, in any Markdown file:

```markdown
<!-- shared-rules:writes BEGIN source -->
- Never push directly to main.
- Run the full test suite before you commit.
<!-- shared-rules:writes END -->
```

In each entry file that needs them, put a block with the same name marked `copy`. It can start empty:

```markdown
<!-- shared-rules:writes BEGIN copy -->
<!-- shared-rules:writes END -->
```

```bash
python3 scripts/memory_governance.py rules sync
python3 scripts/memory_governance.py rules sync --check
```

`rules sync` copies the source between the markers of every copy, notes the source path on the copy's first line, and logs one event for each file it writes. Text outside the blocks stays as it is, and so do the file's line endings. `--check` exits 1 on drift and writes nothing. `doctor` prints one `SHARED` line when the project has blocks and fails on drift, two sources with one name, a copy with no source, or a marker without its pair. Markers inside code fences are examples and are skipped. The rules census counts the copies as loaded, since agents read them, but never reports a copy as a repeat of its source. A rule pasted by hand still shows.

Edit the source, never a copy: the next `rules sync` overwrites a copy.

### Catch a rule deleted from every copy

Suppose `AGENTS.md` contains `Approval required for public release.` Add this object to the `premises` list in `.memory/premises.json`. Use a unique ID.

```json
{
  "id": "P-SCOPE",
  "level": "P0",
  "assertion": "The release rule stays visible.",
  "detection": "Check the source block in AGENTS.md.",
  "failure_signal": {
    "type": "text_contains",
    "path": "AGENTS.md",
    "value": "Approval required for public release."
  }
}
```

Try this in a temporary copy. With the sentence in place, `premise check` exits 0 if the other premises pass. Remove it from the source and run `rules sync`. All copies now agree. Yet `premise check` exits 2. Restore the sentence and sync again to get back to 0. The check looks for literal text anywhere in the file. It cannot tell whether the team followed the rule.

### Split memory files that grew too large

Month volumes are automatic:

```bash
python3 scripts/memory_governance.py split volume auto
```

When LOG.md passes 128 KiB and holds finished months, each finished `## YYYY-MM` section moves to `LOG/YYYY-MM.md`. The current month stays in LOG.md, and a volume list at its top records each volume's section count and SHA-256. Newest-first and oldest-first logs both work; a log with months out of order is left alone. To split another append-only file, run `split volume plan --file <path>`, review the plan, and apply it with `--plan-sha`; after that, `auto` includes the file.

Topic splits need a person:

```bash
python3 scripts/memory_governance.py split topic propose
python3 scripts/memory_governance.py split topic apply --plan-sha <sha> --confirm
```

When MEMORY.md passes its soft wall (150 lines or about 8k tokens), `propose` nominates sections, `Dormant` and `Standby` first and never `Active`. When INDEX.md passes 300 rows or 32 KiB, it nominates `##` sections or long runs of rows under one top-level directory. A section moves intact to `MEMORY/<topic>.md` or `INDEX/<part>.md`. Its old place keeps the heading and one dated pointer line, and nothing else. A moved MEMORY.md topic gets a row in INDEX.md. `memory_locate` follows the pointer line, so the moved lines are still found by their own words.

Every split, in either mode:

- checks that the merged text equals the original, byte for byte, in memory before writing and on disk after;
- restores the original files if either check fails;
- writes a manifest and a backup under `.memory/splits/` and a receipt in `receipts.jsonl`;
- refreshes the MAP.md block when one exists;
- can be undone with `split volume rollback --tx <id>` or `split topic rollback --tx <id>`. A rollback keeps lines written to a topic file after the split.

`split volume verify` and `split stub check` run on their own, and `audit` runs both.

`reconcile.py` and `health_check.py` 1.4.3 read the volumes and INDEX parts. Update both scripts before your first split.

### Promote a directory to a domain

When one part of a project gets a lot of changes and most of them stay inside it, it can become a domain: a directory with its own doc and a row in `.memory/domains.json`. Nothing moves. Agents that work there are pointed to the doc, and `write log` records which domain each line belongs to.

```bash
python3 scripts/memory_governance.py split domain propose
python3 scripts/memory_governance.py split domain plan --unit apps/web --id web --brief "the web app"
python3 scripts/memory_governance.py split domain apply --unit apps/web --id web --plan-sha <sha> --confirm
```

`propose` reads the commits of the last 30 days; a project without git uses the writes that carried `--files` or a domain. For each top-level directory and each directory inside one (hidden and build directories aside), it counts the changes that touched it and the changes that stayed inside it. It nominates a directory with 20 or more changes a month, at least 70% of them inside it, unless the directory is a domain already, contains one, or is its own repository. The agent's own lines in LOG.md and NOW.md are not part of a change. The other memory and instruction files are: a change that also edits MEMORY.md has left the directory, and counts toward its coupling to the whole project. A domain with fewer than 3 changes a month is nominated to merge back or go dormant. `propose` changes nothing.

`apply` writes the domain doc: `README.md` in the directory, or `DOMAIN.md` when a README is already there. The doc has four parts: boundary and duties, sources and routes, the contract between `<!-- domain-contract:begin -->` and `<!-- domain-contract:end -->`, and a Recent heading that says how to compute it. People write the first three parts; the contract starts from a template. As with the other splits, `apply` keeps a manifest and a receipt. It also refreshes the generated block in MAP.md, if there is one, and the block gains a Domains column. `split domain rollback --tx <id>` takes the domain off the registry and removes the doc, unless someone wrote in it.

Once a project has a domain:

- `write log`, `now` and `close` add `· domain: <id>` to the line. The domain comes from `--domain`, from a tag already in the text, or from the files the work changed (`--files a,b`) and the paths the line names. When none of these leads to a domain, the CLI refuses the write and lists the domains. `--domain none` is the answer for work that belongs to no domain.
- `domain recent <id>` lists the domain's lines from the last 14 days of LOG.md and its volumes, newest first, at most 15, then its lines in NOW.md. The CLI computes the list when asked and never stores it.
- `domain of --paths <path>...` names the domains those paths are in. `route` adds a DOMAINS line, and `memory_read` with `paths` adds each domain's doc and recent lines.
- `domain verify`, which `doctor` also runs, checks that each doc exists and holds its contract, and flags a doc past 150 lines.

A line belongs to the domains its tag names, plus the domains its paths mainly land in. If the number of those paths in a domain, times three, is still below the number in the busiest one, that domain was only touched in passing and does not count. In `owns`, `**/` matches any number of directories and `*` stays within one name. The Wallaby workspace counts changes and assigns lines to domains by these same rules and thresholds, and its tests run both versions on the same input and compare the results.

### Measure the instructions agents load

```bash
python3 scripts/memory_governance.py audit
python3 scripts/memory_governance.py audit --rules
```

`audit` finds the instruction files with no setup and splits them in two:

- **Always loaded**: root `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, and `.github/copilot-instructions.md`. Every session pays for these, so `audit` counts their rules and their size.
- **On demand**: nested entry files, skills under `.claude/skills`, `.agents/skills`, `skills`, and `.github/skills`, and the `.cursor/rules`, `.claude/rules`, and `.github/instructions` folders. `audit` reports how many there are and their size.

A rule is a sentence with a word such as must, never, always, or do not, or a Chinese equivalent; wrapped lines in a paragraph count as one. A symlink or a second path to the same file counts once. Skills bundled elsewhere in the tree, such as inside an extension, are not counted.

The first run records the always-loaded part in `.memory/rules_baseline.json`. You edit nothing. When the rule count rises above the baseline, or the size grows by more than 10%, `audit` and `doctor` print one line suggesting one rule in, one rule out. A rule that appears almost word for word in more than one file gets a paste-ready fix. When there is nothing to report, both stay silent, and neither ever changes an exit code.

`audit --rules` prints JSON for the agent's weekly review: the numbers above, the baseline, every near-verbatim repeat, a compact list of all rules, and the user's recorded answer about guardrails. `audit --rebaseline-rules` accepts the current always-loaded instructions as the new baseline. `audit --rules-answer guardrails=no` or `guardrails=yes` records the user's answer, so the agent asks only once. See [the rules review](WEEKLY_RECONCILE.md#the-rules-review).

## Write, events, and IDs (1.4.3)

Agents can still edit the memory files directly. Use these three commands when you want each write checked and recorded.

### Write one checked line

```bash
python3 scripts/memory_governance.py write log "Shipped the pricing page" --source docs/pricing.md
python3 scripts/memory_governance.py write now "Checkout redesign" --pointer docs/checkout.md
python3 scripts/memory_governance.py write close "Checkout live" --match "checkout" --pointer docs/checkout.md
```

| Form | File | What it does |
|---|---|---|
| `log` | LOG.md | Adds one dated line on top of its month. A month that is not in the file yet goes above the older months of a newest-first log. |
| `now` | NOW.md | Adds one dated line under In flight. `--pointer` is required. `log`, `now`, and `close` take `--goal G1`. |
| `close` | NOW.md, LOG.md | Takes the matching line out of In flight, adds a pointer under Recently touched, and writes the LOG.md entry, in one action. `--pointer` is required and checked: a path in the project that exists, a commit in its repository, a link, an ID from FAILURES.md or MEMORY.md, or the user's words in quotes. `now` and `close` also find In flight and Recently touched under their Chinese names (`NOW_IN_FLIGHT`, `NOW_RECENT`). |
| `propose` | PROPOSALS.md | Queues a fact with its source. It skips a fact that is already in MEMORY.md or in the queue. |
| `promote` | PROPOSALS.md, MEMORY.md | Moves one approved proposal into the MEMORY.md section you name. |
| `reject` | PROPOSALS.md, LOG.md | Removes one proposal and logs the reason. |
| `confirm` | PROFILE.md, LOG.md | Gives one line today's date after the user confirmed it still holds, and logs it. |
| `fact` | MEMORY.md | Adds one dated, sourced line under the section you name. |
| `index` | INDEX.md | Registers a file. `--update` changes the note of a file that is already registered. |
| `capability` | CAPABILITIES.md | Adds a row above the template's placeholder row. The state defaults to `incubating`. |
| `map` | MAP.md | Adds a component to the table under `--area`. |
| `failure` | FAILURES.md | Adds an entry in the template's format with the next `F` ID, newest first. |

Every form works the same way:

- It redacts API keys, bearer tokens, `token=` and `password=` values, email addresses, IPv4 addresses, and home-directory user names.
- It finds its place by heading or table header. When it cannot, it stops, lists the headings it found, and writes nothing.
- Before it writes, it checks that every existing line is still there, byte for byte and in order. The only lines that leave are the ones `close`, `promote`, `reject`, and `index --update` are asked to move or replace. From 1.5.5, `now` and `close` also drop Recently touched lines in NOW.md dated more than 30 days before the entry. NOW.md's header has always promised that; the agent used to do it by hand. Each such line is a signpost: `close` wrote its LOG.md entry, and git keeps the rest. In flight lines are never dropped; they leave through `close`, with evidence.
- It keeps the file's line endings.
- `--dry-run` prints the line and where it would go. `--json` prints the result for tools.
- `--take D` puts the next ID of a series in front of the line, as in `- [2026-11-10] D-001 · Keep prices in USD`. `--id D-004` puts an ID that `id take` returned there instead. A new ID typed at the start of the text is refused; see [Take an ID](#take-an-id).

`write batch --file entries.jsonl` writes several entries. Each line is a JSON object with a `"face"` key that names the form, plus that form's options. It stops at the first entry that fails and says how many were written.

In a project without `.memory/`, `write` still edits the file and skips the event log.

### Document history

Keep your existing `INDEX.md`. When you deliver a document in a project with `.memory/`, list the files you changed in `write log` or `write close`. Register each file once. This example uses a fictional model for `docs/plan.md`.

```bash
python3 scripts/memory_governance.py write index "Release plan" --path docs/plan.md
python3 scripts/memory_governance.py write log "Drafted the plan" --files docs/plan.md \
  --model example/alpha --reasoning-effort high
python3 scripts/memory_governance.py lookup --registry docs --query docs/plan.md --detail --json
```

The `generation` field shows the first report for this path and SHA-256. Change one byte and it returns `null` until the next report. With `--detail`, `generation_history` lists up to five other revisions, newest first. Updating the note in `INDEX.md` alone never assigns authorship.

Each write takes the model and optional effort setting from one source. Explicit flags take priority. A runner can set `WALLABY_MEMORY_MODEL` and `WALLABY_MEMORY_REASONING_EFFORT` for a single command instead. If one host identifies itself and supplies a matching `*_CURRENT_MODEL_ID`, the CLI can use that and its `*_CURRENT_REASONING_EFFORT`. Leave unknown settings out. These fields describe what the caller reported. They cannot verify which model a provider ran or how much work it did.

The report adds a `doc_generation` field to the existing event in `.memory/events.jsonl`. The CLI hashes up to ten indexed documents per write, each at most 8 MiB. It skips links, hidden paths and names that suggest secrets. The report contains no document text. Anyone who can read the event log can see the reports. Set `WALLABY_MEMORY_PROVENANCE=0` to stop adding them.

Document lookup reads up to 8 MiB across `INDEX.md` and its parts. It reads the event log one line at a time, so the log's size sets no limit. It returns `history_warning` if the chain breaks or one event is over 1 MiB. You can still look up index rows.

### See what was written, and by whom

Check the writer before you log anything. `events whoami --json` returns the actor and the source of the name. If neither is available, both fields are `null`.

If Cursor starts OpenCode and OpenCode runs the CLI, the nearest recognizable executable is `opencode`. In that case you get `{"actor": "opencode", "source": "process"}` even if the shell still has variables from Cursor.

```bash
python3 scripts/memory_governance.py events whoami --json
python3 scripts/memory_governance.py events
python3 scripts/memory_governance.py events list --since 41
python3 scripts/memory_governance.py events verify
python3 scripts/memory_governance.py events who
```

`.memory/events.jsonl` gets one line for each write, receipt, contradiction, split, map sync, rules sync, and ID:

```json
{"seq": 42, "ts": "2026-11-10T13:38:25+00:00", "actor": "claude", "event": "write.log", "via": "claude-code", "file": "LOG.md", "sha256": "9d1c…", "summary": "- [2026-11-10] Shipped the pricing page — docs/pricing.md", "prev": "3f6c1d0a9b2e4c57"}
```

- `--actor` takes priority over `WALLABY_MEMORY_ACTOR`. Next comes the name the client sends in the MCP handshake. A generic name like `mcp-client` leaves the choice to the host checks below. These labels grant no permissions.
- The CLI and MCP server check up to 16 parent processes on Linux, macOS and Windows. The nearest agent wins. A desktop app can host its own CLI, so a write from Kimi's embedded CLI can have `actor` set to `kimi` and `via` set to `kimi-desktop`.
- The check uses executable paths and parent IDs. It skips command arguments and other processes' environments. On macOS, it can also check the names of built-in extensions in the running editor's app bundle for both Agent and MCP support. Set `WALLABY_MEMORY_PROCESS_DETECTION=0` to skip these checks.
- If the system blocks the lookup or the process chain gives no answer, the tools check `AI_AGENT`, markers such as `CLAUDECODE` and paired variables such as `EDITOR_SESSION_ID` and `EDITOR_THREAD_ID`. Conflicting signals leave the writer unknown. The event log uses `cli` in that case.
- The log keeps one name per agent and stores aliases in `via`. For example, `workbuddy-mcp-client` becomes `WorkBuddy`. A `CODEBUDDY_SESSION_ID` alone also suggests WorkBuddy, but an explicit CodeBuddy name takes precedence. The identity fields omit process paths and session IDs.
- `events who` lists each agent with its event count, the dates it was first and last seen, and the names it came in as. It flags names it does not know. `events list --actor claude` finds the agent under any of its names, older events included. The log itself is never rewritten. `events whoami` shows who the next write would come from and how that was found. It writes nothing.
- `seq` counts up by one. `events list --since <seq>` shows what happened after a point you noted, oldest first, so an agent can ask what changed while it worked.
- `prev` ties each line to the one before it. `events verify` exits 1 when a line was edited, removed, or merged in from another copy.
- `sha256` is the file's hash after the write. When a logged file changes without the CLI, `events verify` and `doctor` say so in one line and keep their exit codes. `events adopt` records the current state; add `--note` to say why.

The log describes one working copy on one machine. It does not merge across branches or across machines.

### Take an ID

```bash
python3 scripts/memory_governance.py id take D --note "currency for prices"
python3 scripts/memory_governance.py id list
python3 scripts/memory_governance.py id audit
```

A series is one to four capital letters. Five are built in: `R` for receipts, `C` for contradictions, `P` for premises, `F` for failures, and `D` for decisions. Any other name starts a series of your own at 001.

`take` returns the next free ID and records it. The number is above the counter in `.memory/ids.json`. It is also above every number of that series already written in MEMORY.md, NOW.md, LOG.md and its volumes, PROPOSALS.md, FAILURES.md, and the pack's own records. Examples inside comments and code blocks do not count. Two agents that ask at the same moment get different numbers: a lock file makes them take turns, and a lock left by a run that died is removed after two minutes.

New in 1.5.5: `write` refuses a new ID typed at the start of the text. If two agents each count for themselves, both write the same next number. An agent can also type a number someone else has taken and not yet written. The forms that take text (`log`, `now`, `close`, `propose`, `fact`) therefore accept a new ID only two ways. `--take D` takes it and writes it in one step. `--id D-004` writes one that `id take` returned and nobody has written yet. An ID the files already hold is a reference and goes through. The check reads only the start of the text, and only for the five built-in series and the ones in `.memory/ids.json`. A project without `.memory/` has no IDs to check.

`audit` exits 1 when a contradiction, premise, or failure ID is defined twice. It also notes receipt IDs that 1.4.0 to 1.4.2 issued more than once, and IDs taken more than seven days ago that no file mentions. From 1.5.5 it also names the highest ID written above its series' counter. Nobody took that number, so someone typed it by hand.

### Hand a key to a command

New in 1.5.5.

```bash
python3 scripts/memory_governance.py key run openai.txt --env OPENAI_API_KEY --purpose "price check" -- python3 check.py
python3 scripts/memory_governance.py key list
python3 scripts/memory_governance.py key log
```

A key an agent reads by hand ends up in its transcript, and from there in summaries and memory files. `key run` reads the key from `.credentials/<name>` and passes it to one command in an environment variable. It never prints the key. The variable is `--env`, or else the file name in capitals, so `openai.txt` becomes `OPENAI`. The command's exit code is `key run`'s exit code.

Every use is recorded in `.memory/events.jsonl` before the command starts. The record holds the key's name, `--purpose`, the variable, the command's name, `--est` when given, and the actor, never the value. `--purpose` is required. `key log` lists recent uses and `key list` lists the names.

`key run` refuses when the project has no `.memory/` to record in, and when git would commit the key. A tracked key file is refused, and so is one git does not ignore, so add `.credentials/` to `.gitignore`. `--dir` or `WALLABY_MEMORY_KEYS` points to a folder outside the project instead. The health check and these scans already skip `.credentials/`.

This is a record and a habit, not a lock. An agent that can read files can still open the folder. A lock comes from the agent's own permissions or sandbox. In Claude Code, for example, `Read(./.credentials/**)` under `permissions.deny` in `.claude/settings.json` keeps its file tools out of the folder. The Memory MCP server has no key tool on purpose: it reads and writes memory and runs no commands.

## Harvest the user's own words

New in 1.4.4. Preferences should not depend on one model noticing them during one session. Every agent already writes down what the user decided, so the user's words are in the records. `profile harvest` reads them back later, and the person still decides what becomes memory.

Write the user's words exactly, as the source of a line:

```bash
python3 scripts/memory_governance.py write log "Moved pricing to USD" --source 'user: "Always quote prices in USD"'
```

If the user only picked one of the options you offered, add `(answering "<your question>")` after their words. A pick is an approval of your idea. It is not the user's own view, and `profile harvest` keeps the two apart.

```bash
python3 scripts/memory_governance.py profile harvest              # since the saved cursor, else everything
python3 scripts/memory_governance.py profile harvest --advance    # list, then move the cursor to today
```

It reads LOG.md, FAILURES.md, and their month volumes. It finds a quote that follows `user` or `the user`. Straight quotes, curly quotes, and Chinese corner brackets all work, and so do records written in Chinese. A second quote chained right after the first counts too, as in `user: "A", then "B"`. The command writes nothing. Only `--advance` saves a file, `.memory/harvest_cursor.json`. Three kinds of quote are left out:

- **Approvals and picks**: three words or fewer, or twelve characters in Chinese; a plain yes or go; or a reply marked `(answering "…")`. `--include-approvals` lists them with the question that was answered.
- **Already handled**: in PROPOSALS.md, MEMORY.md, MEMORY/, PROFILE.md, or a `Rejected proposal` line in the log, as whole words. A quote you accepted or rejected does not come back.
- **Unlikely**: no sign of a rule, a correction, or a standard. `--all` lists them too.

Use `--speaker` when your records name the user another way, and `--source` for other files. `--json` returns `version`, `since`, `total`, `approvals`, `known`, and `candidates`. Each candidate has `quote`, `date`, `file`, `line`, `approval`, `answering`, and `signals`. Tools that drive agents can build on these fields.

The review goes through the trust-building queue:

1. The agent reads the candidates. It drops one-off instructions and turns each lasting preference into one sentence: `write propose --text "<the rule>" --source 'user: "<their words>", LOG.md 2026-11-02' --origin harvest`.
2. The person reads PROPOSALS.md. For each line, the agent runs `write promote --match … --file PROFILE.md --section "<heading>"` on a yes, or `write reject --match … --reason …` on a no. See [The user profile](#the-user-profile) below.

Nothing reaches memory without the person's yes. A good time to run this is the weekly review.

## The user profile

New in 1.4.4. `PROFILE.md` says how to work with this user: what to ask before acting, how they judge work, their boundaries, their pace, and what drives them. Copy `templates/PROFILE.md` to the project root to start one. It has five headings, with one dated line per preference and the user's own words as the source:

```markdown
## How I judge work

- [2026-11-10] Numbers before opinions — source: user: "show me the data first"
```

The date is when the user last confirmed the line. Lines get there through the review queue above, so none goes in without the user's yes.

```bash
python3 scripts/memory_governance.py profile check                # format, and lines due for review
python3 scripts/memory_governance.py write confirm --match "numbers before"
python3 scripts/memory_governance.py profile export --path ~/profile-pack
python3 scripts/memory_governance.py profile import --path ~/profile-pack --replace
```

- `profile check` and `doctor` treat PROFILE.md as a profile only when it has at least one of the five headings; a file of another kind is left alone. `profile check` exits 1 on a format error: an unknown heading, an undated line, a line with no source, or the same preference twice. It needs no model. It also lists lines past their review age: 90 days for judging work and for boundaries, 60 for pace, and 180 for what drives the user. Lines under Always ask me first never age.
- For a line that is due, ask the user. On a yes, `write confirm` gives the line today's date and adds a line to LOG.md. On a no, edit or remove the line by hand.
- `profile export` writes `PROFILE.md` and a SHA-256 manifest to a new or empty directory. `profile import` checks the manifest first and refuses a package that was changed. It copies the file byte for byte. With `--replace`, it keeps the old file under `.memory/` and records the import in the event log.

## Goal IDs

New in 1.4.4. Give each goal and value an ID in MEMORY.md, under a heading that starts with `Goals`:

```markdown
## Goals

- G1 · Ten paying teams by March
- V1 · Never store request bodies
```

`G` is a goal and `V` is a value. Point work at them as you write it down:

```bash
python3 scripts/memory_governance.py write now "Billing page" --pointer docs/billing.md --goal G1
python3 scripts/memory_governance.py lookup --registry goal
```

`--goal` works with `write log`, `now`, and `close`. It checks that the ID is listed and adds `· goal: G1` to the line. `lookup --registry goal` lists every goal and value with how many NOW.md and LOG.md lines point to it; the MCP tool `memory_lookup` takes the same registry. `audit` and `doctor` report a line that points to a goal that is not listed, for example after a goal was renamed. They check pointers only once MEMORY.md has a Goals section, so the same words in a project without goal IDs are not flagged.

## What the scanner does and does not do

- It reads text files and reports paths and match counts, not file contents.
- It skips `.git`, `.credentials`, `.memory`, dependency directories, and build output.
- It stops after 5,000 scanned files or 200 matching files with an explicit warning.
- Oversized or unreadable files are reported and block verification.
- It never edits project documents. You decide what to change and which historical mentions to allow.

## Files

| File | Job |
|---|---|
| `.memory/impact.json` | Event-to-surface mapping |
| `.memory/premises.json` | Premise levels, assertions, signals, and status |
| `.memory/contradictions.json` | Old and new statements with append-only history |
| `.memory/receipts.jsonl` | Pending impact scans, later verifications, and split receipts |
| `.memory/findings.json` | What `doctor --record` found, and the day each finding was first seen |
| `.memory/splits/` | One manifest per split, plus backups of every file a split changed |
| `.memory/domains.json` | The domains: each one's doc, the paths it owns, and a one-line brief |
| `.memory/rules_baseline.json` | The always-loaded instructions at first run, plus the user's guardrails answer |
| `.memory/audit_baseline.json` | Files that were unregistered before the first audit |
| `.memory/converge/` | The text each `converge` change replaced, for `converge undo` |
| `.memory/events.jsonl` | One line for each write, receipt, contradiction, split, map sync, rules sync, and ID |
| `.memory/ids.json` | The next number of each ID series |
| `.memory/harvest_cursor.json` | The date the last `harvest --advance` reached |
| `PROFILE.md` | How to work with this user; optional, from `templates/PROFILE.md` |
| `scripts/memory_governance.py` | The installed CLI |

Run the complete check after any change. From 1.4.4 it also runs `scripts/health_check.py` and `scripts/reconcile.py` when they are installed, and checks PROFILE.md:

```bash
python3 scripts/memory_governance.py doctor
```

For implementation tests, run `python3 -m unittest discover -s extras/memory-governance/tests -v` from the repository root.

To build a recurring review around these checks, read [Weekly reconciliation: a creation guide](WEEKLY_RECONCILE.md). It covers the weekly sequence, report template, finding ownership, and the limits of a green result.
