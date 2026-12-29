# Skill Forge prompt pack

Paste these Markdown prompts into a conversation with your agent to create a skill or repair one that keeps failing. No server installation needed.

## The workflow

1. Paste `00-route.md` if you're unsure whether to write a skill or an SOP.
2. Use `10-forge-interview.md` for a skill or `11-sop-interview.md` for an SOP. Include the high-stakes checklist from the skill interview for both. Confirm any high-risk action that follows a review. The default skill form is `core`. A shorter `core-shell` keeps the same execution steps.
3. Fill in `20-generate-skill.md` or `21-generate-sop.md` with the answers. For a combo, generate both and link the `shell` skill to the SOP. Each skill includes an unnumbered feedback footer. Keep the trigger and execution tests separately.
4. Paste `30-optimize.md` with the skill and redacted failure records. Compare the original and revised skill on the same cases. Mark missing results as untested in the report and omit them from the replay data.

## What to check by hand

The MCP server in `../mcp/` automates these checks.

1. Check the task against the high-stakes list in `10-forge-interview.md`.
2. Redact sensitive details before logging a failure. See `../schema/ledger.md`.
3. Check for a 14-day gap in the ledger as described in `30-optimize.md`.
4. Measure the skill with `wc -c`. Crossing 6,144 bytes alone doesn't justify switching to `layered`.
5. Walk through the seven checks in `30-optimize.md` and list any waivers.
6. Compare each recorded outcome with the expected text. You supply the test runs in either version.

## Full-flow mode

Log failures as they happen and review them weekly. Check whether the agent still records failures if the ledger goes quiet. Rerun the same tests after a rewrite. Keep feedback in the footer unless your own ledger shows that a numbered step works better.
