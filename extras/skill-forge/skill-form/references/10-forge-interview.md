# Forge interview: derive the requirements

Use what the user already told you. Skip questions they already answered.

- **A · Workflow**: what repeating task does this solve? How often? Is the output format fixed? (Extract from frequency words like "every time", "again", "each week", and from format words.)
- **B · Environment**: which agent and model? What tools, directories, platforms does it touch? Any absolute red lines: production, payments, public posting, deleting files?
- **C · Failure history**: has an AI botched this kind of task before? Where, exactly?
- **D · Acceptance**: how do we judge the skill works? When should it NOT trigger?
- **E · Distinction**: which similar tasks is this most easily confused with? What goes wrong if it fires on them?
  Use a concrete example to distinguish a similar task in the description.

## Three-way answer classification

Put every derived answer in one of three buckets:

1. **User-confirmed**: the user said it, verbatim.
2. **Safe derivation**: reasonably inferred and harmless if wrong. Fill it in and mark it as derived.
3. **Open and critical**: can't be derived AND shapes important scenes.

Ask about unresolved critical details together. Label any assumptions.

## High-stakes checklist

Check each action in the request and the derived task. Confirm the environment, limits and authority for any of these actions before treating them as approved.

- Deploying or releasing to production
- Irreversible deletion (rm -rf, drop table, wiping data)
- Money moves: charging, refunds, price changes, issuing keys or credit
- Credential operations: creating, uploading, or publishing keys, tokens, passwords
- Public posting: PRs, tweets, blog posts, emails to outsiders
- Exporting or sharing customer or user data
- Financial trades or investment advice
- Health advice tied to symptoms, medication, or dosage
- Sharing personal data: photos, contacts, IDs, location
- Recurring or scheduled charges
- Bulk automated actions on stores, prices, or messaging

Only a review with no action qualifies for an exemption. "Review the refund policy" needs no authorization to move money. "Check the order and issue a refund" still does. If permission is unclear, draft the review steps and flag the refund as pending. Never infer permission from a request to write a skill.

## Auto-fill

For a clear, reversible task in one tool, fill in the safe details yourself.

## Form routing

Default to `core`. Model strength and the 6KB mark do not automatically change the form:

- **Default** → `core`: one file with a description, project facts, the shortest executable steps, concrete red lines, and key completion criteria.
- **Strong model + multi-branch, fuzzy-boundary task, or only the core constraints needed** → `core-shell`. Keep the shortest executable steps, concrete red lines, and key criteria. This is not a pointer-only shell.
- **Legacy one-file scaffold** → `single` (≤40 lines).
- **Explicit context budget, observed empty/truncated responses or cost anomalies in the target environment, or naturally on-demand content** → `layered`. The 6KB mark is a heuristic from weaker-model/short-context samples, not an automatic trigger.
- **Backward compatibility or combo's pointer-only skill** → `shell`. Do not confuse it with the P2 shell, which kept task steps.

If the model or context budget is unknown, use `core`.

## Feedback placement

Keep the feedback instruction. Default to one unnumbered footer. Recommend a numbered step only when the deployer's own real ledger shows a benefit; otherwise use footer/auto. P1 did not reproduce a step-only advantage over footer, but that does not make position universally irrelevant.

## Trigger-word discipline

Triggers grow from the user's own words. Don't summarize on their behalf. Don't invent scenes they never mentioned.

## Hand off

Once derivation and confirmation are done, assemble the answers object and move to `20-generate-skill.md`:

```json
{
  "skill_name": "english-lowercase-hyphenated",
  "task": "the task, with the user's own words",
  "triggers": "trigger phrases the user supplied, verbatim",
  "environment": "agent and model / tools and directories involved",
  "redlines": ["red lines, one per entry"],
  "failures": ["known real failures; empty if none — never invent"],
  "acceptance": "how to judge the skill works",
  "non_triggers": "when it should not trigger",
  "confusables": "most-confusable similar tasks, named one by one; empty if none",
  "form": "core (default) | core-shell (with steps) | single (legacy) | layered (explicit budget/observed issue/on-demand content) | shell (legacy/combo pointer-only)"
}
```
