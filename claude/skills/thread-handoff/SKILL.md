---
name: thread-handoff
description: Transfer an explicitly selected Codex or Claude conversation and its worktree context to a new Orca Claude chat.
---

# Thread handoff

Use only on a direct request to hand off a particular conversation. Use the shared `codex-thread-handoff/references/prepare-transfer.md` for original user requests, retained work, OpenSpec, checkout and the required-artifact manifest. Find the selected local session log from the source session ID or from the current Claude session's transcript reference. Verify the source and destination before creating a chat. Resolve only the requested session.

1. Write the concise continuation record in a private temporary file. It supplements the original conversation with pending items, evidence, authorized scope and worktree state.
2. Use `/usr/bin/python3 -I -B <harness-root>/claude/orca_handoff.py prepare --engine <codex-or-claude> --transcript <selected-jsonl> --continuation <record> --source-checkout <source-root> --target <existing-local-Orca-worktree>`. Repeat `--artifact` for required local files outside the verified commit. This checks their content at the destination and preserves the historical user and assistant text. Required attachments, uncommitted changes and ignored task artifacts need a verified shared path or prior authorized transfer. Resolve mismatches before launch.
3. Review the generated private packet against the original conversation and the shared data boundary. Remove secrets and unrelated private content before delivery. Keep the required user text and classify any unavailable material.
4. Use `/usr/bin/python3 -I -B <harness-root>/claude/orca_handoff.py launch --reviewed-packet <handoff.md>`. Inspect the returned Orca session and its read-only receipt from the destination. A verified destination waits for the user's direct request before taking action. Follow the shared single-destination and recovery rules if a launch reply is unclear.
