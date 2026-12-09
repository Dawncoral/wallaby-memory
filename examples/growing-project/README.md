<!-- wallaby-agent-rules 1.5.0 -->
# Two agents, one project, and a part of it that grows into a domain

Lantern is a fictional notes app with a web client in `web/` and an API in `api/`. In a temporary copy, two agents share its memory for a month: Claude writes 24 log lines about the web client, and Codex writes 8 about the API and its docs. Each line names the files it changed. Then the demo shows the project splitting:

1. `split domain propose` nominates `web/`: 24 changes a month, all of them inside it. `api/` has 8, each also touching `docs/`.
2. `split domain plan` and `apply --confirm` promote `web/` to a domain. Nothing moves; `web/` gets a README and a row in `.memory/domains.json`.
3. Codex logs API work that leads to no domain. The CLI refuses the line and lists the domains, and Codex answers with `--domain none`.
4. Claude logs two lines about the web client. One names a file in `web/`, the other passes it with `--files`. The CLI tags both `· domain: web` by itself.
5. `domain recent web` lists what happened in the domain lately. The API line is not there.
6. The Memory MCP's `memory_read`, given a path in `web/`, returns the domain's doc and its recent lines, so the next agent to touch `web/` starts with them.
7. `doctor` passes, and the last line is `Demo: PASS`.

## Run it

From a full clone of `wallaby-agent-rules`:

```bash
python3 examples/growing-project/demo.py           # add --keep to keep the temporary project
```

It needs Python 3.9 or newer and nothing else: no model, API key, network or git. It does not change the repository.

## What is real and what is staged

The commands, the counts and the thresholds are the ones a real project gets. Staged: we made up the project and its history, and the demo writes the month of work in one go, so every line carries today's date. With git, `propose` reads the commits of the last 30 days instead of the log writes. The demo has no git, so it uses the writes that carried `--files`.

The 24 lines Claude wrote before the split are not in `domain recent web`. A line belongs to a domain by its tag or by the paths it names, and those lines had neither when Claude wrote them.
