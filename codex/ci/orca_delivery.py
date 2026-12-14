"""Validate a local Orca chat and retain desktop-only CI destinations."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


UUID = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')


def from_session(explicit=None):
    """Never inherit a Codex thread when running inside an Orca structured chat."""
    if explicit is not None:
        return explicit
    if os.environ.get('ORCA_STRUCTURED_SESSION') or os.environ.get('ORCA_AGENT_SESSION_ID'):
        session = os.environ.get('ORCA_AGENT_SESSION_ID')
        if not session:
            raise ValueError('Copy the current Orca chat ID and pass --orca-session.')
        return session
    return None


def default_codex_thread():
    if os.environ.get('CLAUDECODE'):
        return None
    return os.environ.get('CODEX_THREAD_ID')


def schema(db):
    # Older monitors only read bindings; deployment events are already desktop-only
    # in those monitors when no Codex binding exists.
    db.executescript('''
        CREATE TABLE IF NOT EXISTS orca_bindings (
            repo TEXT COLLATE NOCASE, number INTEGER, session TEXT NOT NULL,
            cwd TEXT NOT NULL, branch TEXT NOT NULL, remote TEXT NOT NULL,
            host TEXT NOT NULL, worktree TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY(repo, number));
        CREATE VIEW IF NOT EXISTS delivery_bindings AS
            SELECT repo,number,thread,cwd,branch,remote,active,'codex' AS route FROM bindings
            UNION ALL
            SELECT repo,number,NULL,cwd,branch,remote,active,'orca' AS route FROM orca_bindings;
        CREATE TRIGGER IF NOT EXISTS reject_codex_binding_on_orca_pr
            BEFORE INSERT ON bindings
            WHEN EXISTS(SELECT 1 FROM orca_bindings WHERE repo=NEW.repo AND number=NEW.number)
            BEGIN SELECT RAISE(ABORT, 'PR is already bound to Orca'); END;
        CREATE TRIGGER IF NOT EXISTS reject_orca_binding_on_codex_pr
            BEFORE INSERT ON orca_bindings
            WHEN EXISTS(SELECT 1 FROM bindings WHERE repo=NEW.repo COLLATE NOCASE AND number=NEW.number)
            BEGIN SELECT RAISE(ABORT, 'PR is already bound to Codex'); END;
    ''')


def query(binary, *args):
    if not binary:
        raise ValueError('Orca CLI is required to verify the destination.')
    try:
        result = subprocess.run([binary, *args, '--environment', 'local', '--json'],
                                capture_output=True, text=True, timeout=15)
        payload = json.loads(result.stdout)
        if result.returncode or not payload['ok'] or not isinstance(payload['result'], dict):
            raise ValueError
        return payload['result']
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        raise ValueError('Cannot verify the destination on the local Orca runtime.') from error


def verify(session, cwd, binary=None):
    session = session.removeprefix('orca_session_id:')
    if not UUID.fullmatch(session):
        raise ValueError('Use the session ID copied from the original Orca chat.')
    cwd = Path(cwd).resolve(strict=True)
    binary = binary or shutil.which('orca')
    target = query(binary, 'agent', 'show', f'orca_session_id:{session}')
    worktree = query(binary, 'worktree', 'show', '--worktree', f'path:{cwd}').get('worktree', {})
    if not isinstance(worktree, dict) or not worktree.get('path') or not worktree.get('id'):
        raise ValueError('Orca did not return an identified worktree.')
    places = target.get('places', [])
    if (target.get('kind') != 'chat' or target.get('orcaSessionId') != session
            or worktree.get('hostId') != 'local' or Path(worktree['path']).resolve() != cwd
            or not isinstance(places, list) or not places
            or any(not isinstance(place, dict) or place.get('hostId') != 'local'
                   or place.get('worktreeId') != worktree['id']
                                 or place.get('kind') != 'chat' or place.get('agent') != 'claude'
                                 for place in places)):
        raise ValueError('The local Claude chat must be open in the exact registered worktree.')
    return {'session': session, 'host': 'local', 'worktree': worktree['id']}


def save_binding(db, repo, number, cwd, branch, remote, target):
    before = db.execute('SELECT session,host,worktree,cwd FROM orca_bindings WHERE repo=? AND number=?',
                        (repo, number)).fetchone()
    identity = (target['session'], target['host'], target['worktree'], str(cwd))
    if before and tuple(before) != identity:
        raise ValueError('This PR already belongs to another chat; unbind it explicitly first.')
    db.execute('INSERT INTO orca_bindings(repo,number,session,cwd,branch,remote,host,worktree) '
               'VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(repo,number) DO UPDATE SET '
               'branch=excluded.branch,remote=excluded.remote,active=1',
               (repo, number, target['session'], str(cwd), branch, remote, target['host'], target['worktree']))
