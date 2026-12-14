#!/usr/bin/env python3
"""Use the registered project login on an isolated local Orca browser page."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit
from uuid import UUID


PROFILE_CONFIG = Path.home() / '.claude/harness/orca-browser-login.json'
LOCAL_ENV = {'HOME': str(Path.home()), 'PATH': '/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin'}


class LoginError(ValueError):
    pass


def run(command, *, cwd, value=None):
    return subprocess.run(
        command, cwd=cwd, env=LOCAL_ENV, input=value, capture_output=True, text=True, timeout=30,
    )


def orca(config, cwd, page, *operation, value=None):
    result = run(
        [config['orca'], *operation, '--environment', 'local', '--worktree', f'path:{cwd}',
         '--page', page, '--json'],
        cwd=cwd, value=value,
    )
    if result.returncode:
        raise LoginError(f'Orca {operation[0]} failed. Inspect the same page before retrying.')
    payload = json.loads(result.stdout)
    if payload.get('ok') is not True:
        raise LoginError(f'Orca {operation[0]} did not complete.')
    return payload['result']


def project_config(cwd):
    status = PROFILE_CONFIG.stat()
    if PROFILE_CONFIG.is_symlink() or status.st_uid != os.getuid() or status.st_mode & 0o077:
        raise LoginError('The local Orca login configuration must be private to this user.')
    git = run(['/usr/bin/git', 'rev-parse', '--show-toplevel', '--path-format=absolute',
               '--git-common-dir'], cwd=cwd)
    if git.returncode:
        raise LoginError('Start from the registered Orca project worktree.')
    top, common = (Path(line).resolve() for line in git.stdout.splitlines())
    config = json.loads(PROFILE_CONFIG.read_text(encoding='utf-8')).get(str(common))
    if config is None:
        raise LoginError('No Orca browser login is configured for this Git project.')
    UUID(config['profile'])
    if not all(Path(config[key]).is_absolute() for key in ('orca', 'node', 'credential_module')):
        raise LoginError('The local configuration must use absolute executable and module paths.')
    return top, config


def page_controls(config, cwd, page, url):
    tab = orca(config, cwd, page, 'tab', 'show')['tab']
    if (tab['browserPageId'] != page or tab['profileId'] != config['profile']
            or not tab['worktreeId'].endswith('::' + str(cwd))
            or tab['url'] != url or tab.get('loadError') or tab.get('certificateFailure')):
        raise LoginError('The page must be at the expected URL in the configured isolated profile.')
    snapshot = orca(config, cwd, page, 'snapshot', '--interactive')
    if snapshot['url'] != url:
        raise LoginError('The page left the expected login URL.')
    controls = []
    for key, role in (('login_id', 'textbox'), ('password', 'textbox'), ('submit', 'button')):
        refs = [ref for ref, item in snapshot['refs'].items()
                if item.get('role') == role and item.get('name') == config['controls'][key]]
        if len(refs) != 1:
            raise LoginError('The expected login form was not found. Check the current page.')
        controls.append(refs[0])
    return controls


def credential(config, cwd, environment, url):
    module = Path(config['credential_module']).as_uri()
    js = ('import {loadCredential} from ' + json.dumps(module)
          + '; process.stdout.write(JSON.stringify(loadCredential(JSON.parse(process.argv[1]))));')
    arguments = json.dumps({'environment': environment, 'checkout': str(cwd), 'url': url})
    result = run([config['node'], '--input-type=module', '-e', js, arguments], cwd=cwd)
    if result.returncode:
        raise LoginError('The registered project login could not be obtained from Keychain.')
    return json.loads(result.stdout)


def login(cwd, config, page, environment, url):
    target = urlsplit(url)
    if (target.scheme != 'https' or not target.hostname or target.username or target.password
            or target.port or target.path != config['login_path']):
        raise LoginError('Use the configured HTTPS login URL.')
    login_ref, password_ref, submit_ref = page_controls(config, cwd, page, url)
    data = credential(config, cwd, environment, url)
    for ref, field in ((login_ref, 'loginId'), (password_ref, 'password')):
        orca(config, cwd, page, 'fill', '--element', ref, '--value-stdin', '--expect-url', url,
             value=data[field])
    orca(config, cwd, page, 'click', '--element', submit_ref, '--expect-url', url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('login',))
    parser.add_argument('--page', required=True, type=UUID)
    parser.add_argument('--environment', required=True)
    parser.add_argument('--url', required=True)
    args = parser.parse_args()
    try:
        cwd, config = project_config(Path.cwd())
        login(cwd, config, str(args.page), args.environment, args.url)
    except LoginError as error:
        parser.exit(1, f'{error}\n')
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        parser.exit(1, 'Orca login could not complete. Check the local configuration and page.\n')
    print('Login submitted. Verify the destination on the same Orca page.')


if __name__ == '__main__':
    main()
