# Security policy

## Supported versions

Fixes go into the newest release, so please check that the problem is still there in it before you report.

| Version | Supported |
|---|---|
| 1.5.x | Yes |
| Older | No |

## Report a problem

Please do not open a public issue for a security problem. Report it privately through [GitHub](https://github.com/Dawncoral/wallaby-memory/security/advisories/new), or write to support@wallabytoken.com with "security" in the subject.

Tell us the version, what you ran, and what happened. We confirm that we have your report within two business days. When the fix ships, the release notes and a GitHub security advisory describe the problem and name the version that fixes it, and credit you if you want that.

## What we want to hear about

These tools run on your machine. They read and write files in your project, and they run Python scripts. For example:

- a way for a repository you clone to make `init`, `connect`, `doctor` or the Memory MCP server run code you did not approve;
- a read or a write outside the project folder;
- a key that reaches a memory file despite redaction, or a secret file the server reads;
- a config change that `restore` cannot undo, or undoes wrongly.

What an agent does with the memory files it reads is up to the agent and its client, not these tools.
