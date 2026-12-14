#!/usr/bin/env python3
"""Enforce the worktree and exact write scope of an Orca worker."""
import json
from pathlib import Path
import sys


READ_TOOLS = {'Read', 'Glob', 'Grep'}
WRITE_TOOLS = {'Edit', 'Write'}
PROTECTED = {'.git', '.claude', '.codex', '.agents', '.mcp.json', '.npmrc', '.netrc'}


def checked_path(root, value):
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        raise ValueError('A worktree path is required.')
    raw = root / value
    path = raw.resolve()
    for candidate in (raw, path):
        parts = candidate.relative_to(root).parts
        if any(part.lower() in PROTECTED or part.lower().startswith('.env') for part in parts):
            raise ValueError('That path is protected.')
    return path


def check(scope, payload):
    root = Path(scope['cwd'])
    if payload['hook_event_name'] != 'PreToolUse' or Path(payload['cwd']).resolve() != root:
        raise ValueError('The worker checkout changed.')
    tool = payload['tool_name']
    arguments = payload['tool_input']
    if tool in WRITE_TOOLS:
        path = checked_path(root, arguments['file_path'])
        if str(path) not in scope['write_paths']:
            raise ValueError('The file is outside the assigned write scope.')
        if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
            raise ValueError('The write target must be a regular, unshared file.')
    elif tool in READ_TOOLS:
        if tool == 'Read':
            checked_path(root, arguments['file_path'])
        else:
            checked_path(root, arguments.get('path') or str(root))
    else:
        raise ValueError('The worker only has worktree file tools.')


if __name__ == '__main__':
    try:
        check(json.loads(Path(sys.argv[1]).read_text()), json.load(sys.stdin))
    except Exception:
        print('Worker tool blocked. Check the assigned paths and allowed tools.', file=sys.stderr)
        sys.exit(2)
