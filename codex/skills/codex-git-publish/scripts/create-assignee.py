#!/usr/bin/env python3
"""Select and verify the opted-in assignee for approved GitHub creation."""

import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit


HOME = Path.home()
CONFIG = HOME / '.codex/github-create-assignee.json'
READONLY = HOME / '.local/bin/gh-readonly'
VALUE_FLAGS = set('assignee attach base blocked-by blocking body body-file head label milestone '
                  'parent project recover repo reviewer template title type'.split())
SHORT_VALUES = dict(zip('aBbFHlmpRrTt', ('assignee', 'base', 'body', 'body-file', 'head',
                                      'label', 'milestone', 'project', 'repo', 'reviewer', 'template', 'title')))


def options(args):
    values = {}
    remaining = iter(args)
    for token in remaining:
        if token == '--':
            break
        if token.startswith('--'):
            name, delimiter, value = token[2:].partition('=')
            if name in ('help', 'version', 'dry-run', 'web') and value != 'false':
                return None
            if name in VALUE_FLAGS:
                item = value if delimiter else next(remaining, '')
                values.setdefault(name, []).append(item)
        elif token.startswith('-'):
            for index, short in enumerate(token[1:], 1):
                if short in ('h', 'w'):
                    return None
                if short in SHORT_VALUES:
                    value = token[index + 1:]
                    item = value.removeprefix('=') if value else next(remaining, '')
                    values.setdefault(SHORT_VALUES[short], []).append(item)
                    break
    return values


def readonly(*args):
    return subprocess.run([str(READONLY), *args], capture_output=True, text=True, check=True, timeout=30).stdout


def plan(args):
    if not CONFIG.is_file():
        return
    parsed = options(args)
    if parsed is None:
        return
    explicit = parsed.get('assignee')
    if explicit is not None and not any('@me' in value.split(',') for value in explicit):
        return

    config = json.loads(CONFIG.read_text())
    host = config['host']
    repo = parsed.get('repo', [''])[-1]
    if repo.count('/') == 2 and repo.split('/')[0].casefold() != host.casefold():
        return
    repo_url = readonly('repo', 'view', *([repo] if repo else []), '--json', 'url', '--jq', '.url').strip()
    if urlsplit(repo_url).hostname != host.casefold():
        return
    viewer = json.loads(readonly('api', '--hostname', host, 'user'))
    if viewer['id'] == config['account_id'] and viewer['type'] == 'User':
        login = viewer['login']
        if not re.fullmatch(r'[a-zA-Z0-9-]+', login):
            raise ValueError('Invalid authenticated login')
        print(('explicit' if explicit else 'default') + ' ' + login)


def verify(kind, login, output):
    host = json.loads(CONFIG.read_text())['host']
    resource = 'issues' if kind == 'issue' else 'pull'
    pattern = re.compile(rf'https://{re.escape(host)}/[\w.-]+/[\w.-]+/{resource}/[1-9][0-9]*', re.ASCII)
    urls = {line.strip() for line in output.splitlines() if pattern.fullmatch(line.strip())}
    if len(urls) != 1:
        raise ValueError('Expected one created GitHub URL')
    url = urls.pop()
    item = json.loads(readonly(kind, 'view', url, '--json', 'author,assignees'))
    if (item['author']['login'].casefold() != login.casefold() or
            not any(assignee['login'].casefold() == login.casefold() for assignee in item['assignees'])):
        raise ValueError('Expected author and assignee were not recorded')


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'plan':
            plan(sys.argv[2:])
        else:
            verify(sys.argv[2], sys.argv[3], sys.stdin.read())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print('Could not verify the GitHub account, target, or assignee for this creation.', file=sys.stderr)
        sys.exit(1)
