# SOP interview: derive the requirements

Use the user's description to draft a standard operating procedure for the people who will carry it out.

- **Purpose and scope**: what does this SOP govern? What does it explicitly not cover?
- **Activation**: under what circumstances is it used?
- Who carries out each step? Who owns the procedure and how often do they review it?
- What steps must people follow? For each key step, identify an observable result, such as a file, a string in the output or a person's sign-off.
- **Exceptions and escalation**: what to do when something breaks, what counts as an escalation condition, and who to escalate to.
- Where has the procedure failed? Record only documented failures.

## Three-way answer classification

Every item lands in one of three buckets: **user-confirmed** / **safe derivation** (harmless if wrong, mark it) / **open and critical** (only this bucket earns a question — and ask everything at once).

Apply the high-stakes checklist in `10-forge-interview.md` to each action. A review alone is exempt. A review followed by a payment, deletion or release still needs confirmation. If the environment or authority is unclear, keep the safe steps in the draft and mark the action pending.

## Hand off

Once derivation and confirmation are done, assemble the answers object and move to `21-generate-sop.md`:

```json
{
  "skill_name": "sop-name-english-lowercase-hyphenated",
  "task": "what the SOP governs + its purpose",
  "triggers": "activation conditions, verbatim",
  "environment": "usage scene / roles / Owner",
  "redlines": ["operations or overreach that must never happen, one per entry"],
  "failures": ["real failure points; empty if none"],
  "acceptance": "how to judge this SOP is useful",
  "non_triggers": "situations it does not apply to",
  "form": "sop"
}
```
