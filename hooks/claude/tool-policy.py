#!/usr/bin/env python3
"""Apply existing shell controls and keep publication in the parent session."""
import json
from pathlib import Path
import runpy
import subprocess
import sys


SHARED = Path(__file__).resolve().parents[1] / 'codex'
sys.path.insert(0, str(SHARED))

DIRECT_MUTATIONS = {'add', 'merge', 'rebase'}
ORCA_CHILD_COMMANDS = {('orchestration', 'worker-start'), ('orchestration', 'dispatch')}
CHILD_TOOLS = {'Read', 'Glob', 'Grep'}
DEVTOOLS_PREFIX = 'mcp__chrome-devtools__'
HANDOFF_HEADER = 'Orca harness handoff verification'


def reverse_lines(stream):
    position = stream.seek(0, 2)
    remainder = b''
    while position:
        size = min(position, 16384)
        position -= size
        stream.seek(position)
        remainder, *lines = (stream.read(size) + remainder).split(b'\n')
        yield from reversed(lines)
    if remainder:
        yield remainder


def latest_user_prompt(payload):
    source = payload.get('transcript_path')
    session = payload.get('session_id')
    if not isinstance(source, str) or not isinstance(session, str):
        return ''
    path = Path(source).resolve()
    project_logs = (Path.home() / '.claude/projects').resolve()
    if path.name != f'{session}.jsonl' or not path.is_relative_to(project_logs):
        return ''
    try:
        with path.open('rb') as stream:
            for line in reverse_lines(stream):
                if not line.strip():
                    continue
                entry = json.loads(line)
                if (entry.get('type') != 'user' or entry.get('isMeta')
                        or entry.get('isSidechain') or entry.get('isCompactSummary')):
                    continue
                message = entry.get('message', {})
                content = message.get('content', '')
                if message.get('role') != 'user':
                    continue
                if isinstance(content, str):
                    return content
                if isinstance(content, list) and not any(
                    block.get('type') == 'tool_result' for block in content
                ):
                    return '\n'.join(block.get('text', '') for block in content
                                     if block.get('type') == 'text')
    except (OSError, ValueError, UnicodeError):
        return ''
    return ''


def devtools_requested(payload):
    from_hook = runpy.run_path(str(SHARED / 'browser-policy.py'))['explicitly_requests_browser']
    return from_hook(latest_user_prompt(payload))


def deny(reason):
    print(reason, file=sys.stderr)
    raise SystemExit(2)


def main():
    from hook_utils import extract_command, normalize_command_tokens, split_segments

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get('hook_event_name', 'PreToolUse') != 'PreToolUse':
            raise ValueError
    except ValueError:
        deny('Claude harness could not interpret the tool request.')
    tool = payload.get('tool_name', '')
    child = bool(payload.get('agent_id'))
    if child and tool not in CHILD_TOOLS:
        deny('This harness delegates file reading to native children. Use the parent for other tools.')
    if tool not in CHILD_TOOLS:
        lines = latest_user_prompt(payload).splitlines()
        if lines and lines[0] == HANDOFF_HEADER:
            packet = lines[1].removeprefix('Packet: ') if len(lines) > 1 and lines[1].startswith('Packet: ') else ''
            helper = SHARED.parents[1] / 'claude/orca_handoff.py'
            expected = ['/usr/bin/python3', '-I', '-B', str(helper), 'verify', '--packet', packet]
            segments = split_segments(extract_command(payload)) if tool == 'Bash' else []
            if not packet or not segments or len(segments) != 1 or normalize_command_tokens(segments[0]) != expected:
                deny('The incoming Orca handoff may verify its packet only. Wait for a direct user request to continue.')
    if tool.startswith(DEVTOOLS_PREFIX) and not devtools_requested(payload):
        deny('Isolated Chrome DevTools needs an explicit request and browser-control: allow in the latest user message.')
    if tool != 'Bash':
        return
    shell = subprocess.run([sys.executable, '-B', str(SHARED / 'shell-policy.py')],
                           input=raw, text=True, capture_output=True)
    if shell.returncode:
        if shell.returncode == 2 and shell.stderr:
            deny(shell.stderr.strip())
        deny('The existing shell policy failed. Recheck the installed harness.')
    subcommand = runpy.run_path(str(SHARED / 'git-policy.py'))['git_subcommand']
    for segment in split_segments(extract_command(payload)) or []:
        args = normalize_command_tokens(segment)
        if not args:
            continue
        program = Path(args[0]).name
        operation = subcommand(args)
        if operation in DIRECT_MUTATIONS:
            deny('Use the approved Git wrapper after checking the user request.')
        if operation == 'submodule' and 'update' in args:
            deny('Use the approved Git wrapper for a requested submodule update.')
        if program == 'orca':
            pairs = {tuple(args[index:index + 2]) for index in range(1, len(args) - 1)}
            if pairs & ORCA_CHILD_COMMANDS:
                deny('Use the harness Orca worker launcher for scoped edits, or harness-reader for read-only work.')
            if ('agent', 'send') in pairs:
                deny('Orca chat sends cannot establish the original user of a new turn.')
    if shell.stdout:
        sys.stdout.write(shell.stdout)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        deny('The Claude harness tool policy failed. Recheck the installed harness.')
