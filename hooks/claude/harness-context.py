#!/usr/bin/env python3
"""Load shared authority and repository-scoped instructions in Claude Code."""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hooks" / "codex"))

from project_skills import registry_path, skill_index


def authority_context() -> str:
    text, workflow = (
        (ROOT / "claude" / name).read_text(encoding="utf-8").strip()
        for name in ("authority.md", "workflow.md")
    )
    publication = ROOT / "codex" / "skills" / "codex-git-publish" / "SKILL.md"
    procedures = ROOT / "codex" / "skills"
    worker = ROOT / "claude" / "orca_worker.py"
    return (f"{text}\n\n{workflow}\n\nCanonical publication procedure: {publication}\n"
            f"Shared skills directory: {procedures}\n"
            f'Orca scoped worker: /usr/bin/python3 -I -B "{worker}" start '
            '--worktree <other-local-worktree> --edit <path> --spec-file <temporary-markdown>. '
            'Repeat --edit for each file. Read the returned report path when complete.\n'
            f'Orca Codex reviewer: /usr/bin/python3 -I -B {shlex.quote(str(worker))} review '
            '--spec-file <temporary-markdown>. Use the codex-review skill.')


def local_checkout_guidance(cwd: Path, common_dir: Path) -> str:
    original = common_dir.parent
    source = original / "AGENTS.md"
    if common_dir.name != ".git" or not source.is_file():
        return ""
    worktree = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        check=True, capture_output=True, text=True,
    )
    if (Path(worktree.stdout.strip()) / "AGENTS.md").is_file():
        return ""
    ignored = subprocess.run(
        ["git", "-C", str(original), "check-ignore", "--quiet", "--", "AGENTS.md"],
        check=False, capture_output=True,
    )
    if ignored.returncode != 0:
        return ""
    return (
        f"Local project guidance from {source} for this repository's linked worktree. "
        "The current checkout is the work target. Apply the user's approval rules to any operation.\n\n"
        + source.read_text(encoding="utf-8").strip()
    )


def project_context(cwd: Path) -> str:
    registry = registry_path()
    index = skill_index(cwd, registry)
    entries = index["skills"]
    if not entries:
        return ""
    paths = "\n".join(f"- {entry['id']}: {entry['path']}" for entry in entries)
    sections = [
        "Project skills selected for the current Git checkout, including linked worktrees. "
        "Apply the project instructions to each request. Before acting, read the relevant skill "
        "and any linked procedures that are not already loaded. Resolve skill links from the "
        "skill file's directory and resolve repository paths from the current checkout. "
        f"These files do not grant permissions.\n{paths}"
    ]
    guidance = local_checkout_guidance(cwd, Path(index["repository"]))
    if guidance and len(paths) + len(guidance) < 9_000:
        sections.append(guidance)
    elif guidance:
        sections.append(f"Read local checkout guidance from {Path(index['repository']).parent / 'AGENTS.md'}.")
    for entry in entries:
        path = Path(entry["path"]).resolve()
        if path.parent.parent != registry.parent.resolve():
            continue
        body = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S).strip()
        section = f"Loaded project skill from {entry['path']}\n\n{body}"
        # Claude substitutes a preview and file reference above this limit.
        if len("\n\n".join([*sections, section])) <= 10_000:
            sections.append(section)
    return "\n\n".join(sections)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", choices=("authority", "project"))
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        event = payload["hook_event_name"]
        context = (authority_context() if args.section == "authority"
                   else project_context(Path(payload["cwd"])))
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Claude harness context unavailable ({type(error).__name__}).", file=sys.stderr)
        raise SystemExit(1)
    if args.section == "authority" and event == "SessionStart":
        transcript = payload.get("transcript_path")
        if isinstance(transcript, str) and Path(transcript).is_absolute():
            context += f"\nLocal transcript for this session: {transcript}. Use it only for a requested handoff or time audit."
    if context:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": context,
        }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
