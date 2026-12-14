---
name: thread-time-audit
description: Report Claude chat work times by day or project from the selected local Claude or Orca transcript's turn events.
---

# Thread time audit

Use the selected, verified transcript paths. For the current Claude chat use the session transcript path shown at startup. Use Orca session information and the requested scope to identify other transcripts. Count the directly operated chats the user requested and keep reviewers, workers and unrelated CLI helpers outside that selection.

Run `python3 -B <harness-root>/claude/thread_time_audit.py <transcript.jsonl> ... --format markdown` (or `--format html`). For a date or range pass `--date` or `--start` and `--end`, and use the requested timezone and workday boundary. The output uses the shared audit renderer. Use verified `--title` or `--project` labels when known.

Report the timestamp basis: the submitted Claude user event and its last assistant text with an end-of-turn marker. Keep turns without that marker as unconfirmed; an unconfirmed turn contributes no completed duration. Use the original time-audit rules for overlapping elapsed intervals and requested scope. Never use the session's creation or update time as a duration.
