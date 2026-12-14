#!/usr/bin/env python3
"""Plan, apply, or restore the Claude settings and links owned by this harness."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CONTEXT = 'hooks/claude/harness-context.py'
POLICY = 'hooks/claude/tool-policy.py'
OLD_SHELL = 'hooks/codex/shell-policy.py'
MISSING = {'present': False}


def atomic_json(path, value, mode=0o600):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}-')
    staging = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        staging.chmod(mode)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def read_settings(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('Claude settings must be a regular file.')
    value = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(value, dict):
        raise ValueError('Claude settings must be a JSON object.')
    return value


def field(settings, keys):
    node = settings
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return MISSING
        node = node[key]
    return {'present': True, 'value': node}


def set_field(settings, keys, entry):
    node = settings
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    if entry['present']:
        node[keys[-1]] = entry['value']
    else:
        node.pop(keys[-1], None)


def hook_command(relative, *args):
    return ' '.join(('/usr/bin/python3 -B "${AI_DEV_HARNESS_ROOT}/' + relative + '"', *args))


def with_hooks(groups, commands, *, old_commands=()):
    # Leave unrelated hooks, matchers, and handler attributes untouched.
    answer = []
    existing = set()
    for group in groups:
        handlers = [hook for hook in group['hooks'] if hook.get('command') not in old_commands]
        if handlers:
            answer.append({**group, 'hooks': handlers})
            if group.get('matcher', '') in ('', '*', '.*'):
                existing.update(hook.get('command') for hook in handlers)
    for command in commands:
        if command not in existing:
            answer.append({'hooks': [{'type': 'command', 'command': command}]})
    return answer


def settings_plan(settings, profile, ask_tools):
    changes = []

    def ensure(keys, value):
        for n in range(1, len(keys)):
            parent = field(settings, keys[:n])
            if parent['present'] and not isinstance(parent['value'], dict):
                raise ValueError(f'Expected a settings object: {".".join(keys[:n])}')
        before = field(settings, keys)
        after = {'present': True, 'value': value}
        if before != after:
            missing_parents = [list(keys[:n]) for n in range(1, len(keys))
                               if not field(settings, keys[:n])['present']]
            changes.append({'keys': list(keys), 'before': before, 'after': after,
                            'missing_parents': missing_parents})

    def list_at(*keys):
        return field(settings, keys).get('value', [])

    if settings.get('disableAllHooks') or settings.get('allowManagedHooksOnly'):
        raise ValueError('Claude settings disable user hooks. Check the active profile before applying.')
    configured_root = field(settings, ('env', 'AI_DEV_HARNESS_ROOT')).get('value')
    if configured_root and Path(configured_root).resolve() != ROOT:
        raise ValueError('AI_DEV_HARNESS_ROOT already points to a different checkout.')
    ensure(('env', 'AI_DEV_HARNESS_ROOT'), str(ROOT))
    ensure(('permissions', 'disableBypassPermissionsMode'), 'disable')
    ensure(('sandbox', 'enabled'), True)
    ensure(('sandbox', 'failIfUnavailable'), True)
    ensure(('pluginConfigs', 'cc-plugin-agents-md@builtin', 'options', 'instructionFiles'),
           'claude-md-and-agents-md')

    protected = [profile / name for name in ('settings.json', 'harness', 'agents', 'projects')]
    launcher = ROOT / 'claude/orca_worker.py'
    login = ROOT / 'claude/orca_login.py'
    handoff = ROOT / 'claude/orca_handoff.py'
    history = ROOT / 'claude/session_history.py'
    protected += [ROOT / 'hooks', ROOT / 'claude/agents', launcher, login, handoff, history]
    guarded_files = {profile / 'settings.json', launcher, login, handoff, history}
    denied = list_at('permissions', 'deny')
    default_denies = ['Read(**/.env)', 'Read(**/.env.*)', 'Read(~/.aws/credentials)',
                      'Read(~/.aws/sso/cache/**)', 'Read(~/.ssh/id_*)',
                      f'Read(/{profile / ".credentials.json"})', 'Read(~/.codex/auth.json)']
    for path in protected:
        default_denies.append(f'Edit(/{path})')
        if path not in guarded_files:
            default_denies.append(f'Edit(/{path}/**)')
    ensure(('permissions', 'deny'), list(dict.fromkeys(denied + default_denies)))
    ask = list_at('permissions', 'ask')
    wrapper_asks = [f'Bash({Path.home() / ".local/bin" / name} *)'
                    for name in ('git-user-approved', 'gh-user-approved')]
    ensure(('permissions', 'ask'), list(dict.fromkeys(ask + wrapper_asks + ask_tools)))
    deny_writes = list_at('sandbox', 'filesystem', 'denyWrite')
    ensure(('sandbox', 'filesystem', 'denyWrite'), list(dict.fromkeys(deny_writes + [str(p) for p in protected])))

    orca = shutil.which('orca')
    claude = shutil.which('claude')
    codex = shutil.which('codex')
    local_commands = []
    if orca and (claude or codex):
        ensure(('env', 'AI_DEV_HARNESS_WORKER_ORCA'), str(Path(orca).absolute()))
    if orca and claude:
        ensure(('env', 'AI_DEV_HARNESS_WORKER_CLAUDE'), str(Path(claude).absolute()))
        local_commands.append(f'/usr/bin/python3 -I -B {shlex.quote(str(launcher))} start *')
    if orca and codex:
        ensure(('env', 'AI_DEV_HARNESS_WORKER_CODEX'), str(Path(codex).absolute()))
        local_commands.append(f'/usr/bin/python3 -I -B {shlex.quote(str(launcher))} review *')
    if (profile / 'harness/orca-browser-login.json').is_file():
        local_commands.append(f'/usr/bin/python3 -I -B {shlex.quote(str(login))} login *')
    if local_commands:
        allow = list_at('permissions', 'allow')
        ensure(('permissions', 'allow'), list(dict.fromkeys(
            allow + [f'Bash({command})' for command in local_commands])))
    if orca and claude:
        local_commands.append(f'/usr/bin/python3 -I -B {shlex.quote(str(handoff))} launch *')
    if local_commands:
        excluded = list_at('sandbox', 'excludedCommands')
        ensure(('sandbox', 'excludedCommands'), list(dict.fromkeys(excluded + local_commands)))

    for event in ('SessionStart', 'SubagentStart'):
        ensure(('hooks', event), with_hooks(list_at('hooks', event), [
            hook_command(CONTEXT, 'authority'), hook_command(CONTEXT, 'project'),
        ]))
    old_shell = hook_command(OLD_SHELL).replace('/usr/bin/python3 -B ', '/usr/bin/python3 ')
    before = list_at('hooks', 'PreToolUse')
    ensure(('hooks', 'PreToolUse'), with_hooks(before, [hook_command(POLICY)], old_commands=(old_shell,)))
    return changes


def link_plan(profile, replace_from):
    changes = []
    for area, sources in (('skills', sorted((ROOT / 'claude/skills').glob('*/SKILL.md'))),
                          ('agents', sorted((ROOT / 'claude/agents').glob('*.md')))):
        for source in sources:
            target = source.parent if area == 'skills' else source
            link = profile / area / target.name
            if link.is_symlink():
                if link.resolve() == target:
                    continue
                if not replace_from or link.resolve() != (replace_from / area / target.name).resolve():
                    raise ValueError(f'Existing {area} entry requires an exact prior source: {target.name}')
            elif link.exists():
                raise ValueError(f'Existing {area} entry is not a link: {target.name}')
            changes.append({'path': str(link.relative_to(profile)), 'before': link_value(link),
                            'after': {'present': True, 'value': str(target)}})
    return changes


def link_value(path):
    if path.is_symlink():
        return {'present': True, 'value': os.readlink(path)}
    if path.exists():
        raise ValueError(f'Expected a symbolic link: {path.name}')
    return MISSING


def set_link(path, entry):
    if not entry['present']:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.harness-') as temporary:
        staging = Path(temporary) / 'link'
        staging.symlink_to(entry['value'])
        os.replace(staging, path)


def plan(profile, replace_from, ask_tools):
    path = profile / 'settings.json'
    settings = read_settings(path)
    return {'profile': str(profile), 'settings_existed': path.exists(),
            'settings': settings_plan(settings, profile, ask_tools),
            'links': link_plan(profile, replace_from)}


def update(profile, changes, *, restoring=False, recover=False):
    path = profile / 'settings.json'
    settings = read_settings(path)
    original = path.exists()
    mode = path.stat().st_mode & 0o777 if original else 0o600
    old, new = ('after', 'before') if restoring else ('before', 'after')
    fields, links = changes['settings'], changes['links']
    for item in fields:
        current = field(settings, item['keys'])
        if current != item[old] and not (recover and current == item[new]):
            raise ValueError(f'Changed since the saved state: {".".join(item["keys"])}')
    for item in links:
        current = link_value(profile / item['path'])
        if current != item[old] and not (recover and current == item[new]):
            raise ValueError(f'Changed since the saved state: {item["path"]}')
    checked = read_settings(path)
    for item in fields:
        set_field(settings, item['keys'], item[new])
    if restoring:
        parents = {tuple(keys) for item in fields for keys in item['missing_parents']}
        for keys in sorted(parents, key=len, reverse=True):
            if field(settings, keys).get('value') == {}:
                set_field(settings, keys, MISSING)
    if settings != checked:
        if restoring and not changes['settings_existed'] and not settings:
            path.unlink(missing_ok=True)
        else:
            atomic_json(path, settings, mode)
    for item in links:
        link = profile / item['path']
        if link_value(link) != item[new]:
            set_link(link, item[new])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan', 'apply', 'restore'))
    parser.add_argument('--profile', type=Path, default=Path.home() / '.claude')
    parser.add_argument('--replace-from', type=Path, help='Exact Claude root owning earlier skill links.')
    parser.add_argument('--ask-tool', action='append', default=[], help='Exact MCP or other tool to prompt for.')
    parser.add_argument('--backup', type=Path, help='Manifest emitted by apply, used with restore.')
    args = parser.parse_args()
    profile = args.profile.expanduser().resolve()
    replace_from = args.replace_from.expanduser().resolve() if args.replace_from else None
    try:
        if (ROOT / '.git').is_file() and args.action in ('plan', 'apply'):
            raise ValueError('Use the persistent main checkout for Claude profile links and hooks.')
        if args.action == 'plan':
            changes = plan(profile, replace_from, args.ask_tool)
            print(json.dumps({'source': str(ROOT), 'settings': ['.'.join(it['keys']) for it in changes['settings']],
                              'links': [it['path'] for it in changes['links']]}))
            return
        if args.action == 'restore' and args.backup is None:
            parser.error('restore requires --backup')
        backups = profile / 'harness' / 'setup-backups'
        backups.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (backups / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.action == 'restore':
                changes = json.loads(args.backup.read_text(encoding='utf-8'))
                if changes['profile'] != str(profile):
                    raise ValueError('Backup belongs to a different Claude profile.')
                update(profile, changes, restoring=True)
                print('Claude harness settings restored.')
                return
            changes = plan(profile, replace_from, args.ask_tool)
            if not (changes['settings'] or changes['links']):
                print('Claude harness settings already applied.')
                return
            location = Path(tempfile.mkdtemp(dir=backups)) / 'changes.json'
            atomic_json(location, changes)
            try:
                update(profile, changes)
            except Exception:
                try:
                    update(profile, changes, restoring=True, recover=True)
                except Exception as error:
                    print(f'Restore failed ({type(error).__name__}). Saved manifest: {location}')
                raise
            print(f'Claude harness settings applied. Restore manifest: {location}')
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'Setup failed: {error}\n')


if __name__ == '__main__':
    main()
