---
name: codex-review
description: Run a real Codex reviewer from Orca when the user explicitly asks Codex to review a diff, PR, source file or decision.
---

# Codex review

Use this entry when the user names Codex as the reviewer. The parent gathers the actual, authorized review evidence and applies the shared code review contract.

1. Within the current Orca worktree, identify the requested file or base/head and inspect the actual diff. For a PR, use the existing GitHub readonly workflow. Retain the current request, relevant constraints, exact diff and source excerpts, and any known test results. Keep private material unrelated to the request, credentials, auth configs and raw environment data out of the packet.
2. Save a private temporary Markdown file containing that evidence with the Write tool. From the current worktree, run the literal `Orca Codex reviewer` command printed at session start as one Bash call, replacing only `<temporary-markdown>`. Keep the launcher prefix exactly as printed, including its quoting. Run preparation and directory changes separately. This scoped entry starts the local Orca worker and runs the Codex CLI with the shared review criteria. The Codex process receives only the packet and cannot edit the repository or run review tools.
3. Use the returned review text or read the returned result path when Orca completes the worker. Verify significant findings against the actual code and tell the user which findings came from Codex. If the reply is pending, keep the same dispatch and report path. Inspect an actual launch failure before any new request; do not repeat the same failed command or override the sandbox. An unavailable or failed worker does not establish that Codex reviewed the change.
