#!/usr/bin/env python3
"""Track PR-body review and readback after a verified owned-PR push."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


PR_URL = re.compile(r'https://([A-Za-z0-9.-]+)/([\w.-]+/[\w.-]+)/pull/([1-9][0-9]*)', re.ASCII)
SHA = re.compile(r'[0-9a-f]{40}')
HOME = Path.home()
CONFIG = HOME / '.codex/pr-body-followup.json'
GH = HOME / '.local/bin/gh-readonly'


class FollowupError(ValueError):
    pass


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(json.dumps(value).encode())
    os.replace(file.name, path)


def session_dir(session):
    return Path(tempfile.gettempdir()) / 'codex-pr-body-followup' / digest(session)


def entry(session, url):
    return session_dir(session) / digest(url)


def command(argv, label):
    result = subprocess.run(argv, capture_output=True, timeout=25)
    if result.returncode:
        raise FollowupError(f'{label} failed (exit {result.returncode})')
    return result.stdout.decode('utf-8')


def checkout():
    return command(['git', 'rev-parse', '--show-toplevel'], 'Git worktree check').strip()


def source_records(session):
    sys.path.insert(0, str(HOME / '.codex/hooks'))
    from source_ledger import read_records
    return read_records(session)


def source_sequence(session):
    records = source_records(session)
    return records[-1]['seq'] if records else None


def record_verified(verified, owner_id):
    session = os.environ.get('CODEX_THREAD_ID')
    if not session or not CONFIG.is_file():
        return
    host, _, _ = PR_URL.fullmatch(verified['pr']).groups()
    opt_in = read(CONFIG)
    if (host, owner_id) != (opt_in['host'], opt_in['account_id']):
        return
    save(entry(session, verified['pr']) / 'verified.json', {
        **verified, 'owner_id': owner_id, 'worktree': checkout(),
        'source': source_sequence(session),
    })


def matching_verification(session, args):
    # Recognize the normal, single-ref command used by the owned-PR flow.
    # All other approved push forms retain their existing execution path.
    if not session or not CONFIG.is_file() or len(args) != 4:
        return None
    if args[:2] != ['--no-follow-tags', '--recurse-submodules=no']:
        return None
    remote, refspec = args[2:]
    opt_in = read(CONFIG)
    worktree = checkout()
    source = source_sequence(session)
    for path in sorted(session_dir(session).glob('*/verified.json'),
                       key=lambda path: path.stat().st_mtime_ns, reverse=True):
        verified = read(path)
        if (verified['owner_id'] == opt_in['account_id']
                and PR_URL.fullmatch(verified['pr'])[1] == opt_in['host']
                and verified['source'] == source and verified['worktree'] == worktree
                and verified['remote'] == remote
                and refspec == 'HEAD:refs/heads/' + verified['branch']):
            urls = command(['git', 'remote', 'get-url', '--push', '--all', remote], 'Push URL check').rstrip('\n')
            branch = command(['git', 'symbolic-ref', '--quiet', 'HEAD'], 'Current branch check').strip()
            if urls == verified['push_url'] and branch == 'refs/heads/' + verified['branch']:
                return verified
    return None


def push_candidate(args):
    session = os.environ.get('CODEX_THREAD_ID')
    verified = matching_verification(session, args)
    if verified:
        head = command(['git', 'rev-parse', 'HEAD'], 'Outgoing head check').strip()
        if SHA.fullmatch(head) and head != verified['sha']:
            return {**verified, 'head': head}
    return None


def record_push(candidate, porcelain):
    session = os.environ.get('CODEX_THREAD_ID')
    if not session:
        return
    ref = ':refs/heads/' + candidate['branch']
    for line in porcelain.splitlines():
        row = line.split('\t')
        if len(row) != 3 or row[0] != ' ' or not row[1].endswith(ref):
            continue
        update = re.fullmatch(r'[0-9a-f]{4,40}\.\.([0-9a-f]{4,40})', row[2])
        if update and candidate['head'].startswith(update[1]):
            save(entry(session, candidate['pr']) / 'pending.json', candidate)
            print(f'PR body review pending for {candidate["pr"]} at {candidate["head"]}.', file=sys.stderr)
            return


def current_pr(pending):
    host, repo, number = PR_URL.fullmatch(pending['pr']).groups()
    opt_in = read(CONFIG)
    if (host, pending['owner_id']) != (opt_in['host'], opt_in['account_id']):
        raise FollowupError('The configured opt-in no longer covers this PR.')
    prefix = [str(GH), 'api', '--hostname', host]
    viewer = json.loads(command([*prefix, 'user'], 'GitHub account check'))
    pr = json.loads(command([*prefix, f'repos/{repo}/pulls/{number}'], 'PR readback'))
    if (viewer['id'] != pending['owner_id'] or viewer['type'] != 'User'
            or pr['user']['id'] != pending['owner_id'] or pr['state'] != 'open'
            or pr['html_url'] != pending['pr'] or pr['head']['sha'] != pending['head']
            or pr['head']['repo']['id'] != pending['head_repo_id']
            or pr['head']['ref'] != pending['branch']):
        raise FollowupError('The open owned PR or its pushed head changed. Preserve the current body.')
    return pr


def prepare(directory, pending):
    pr = current_pr(pending)
    host, repo, number = PR_URL.fullmatch(pending['pr']).groups()
    diff = command([str(GH), 'pr', 'diff', number, '--repo', f'{host}/{repo}'], 'Final PR diff')
    latest = current_pr(pending)
    if (latest['base']['sha'], latest['body']) != (pr['base']['sha'], pr['body']):
        raise FollowupError('PR base or body changed during snapshot. Preserve the current body.')
    snapshot = Path(tempfile.mkdtemp(prefix='review-', dir=directory))
    draft_path = snapshot / 'existing.md'
    diff_path = snapshot / 'final.diff'
    draft_path.write_bytes((pr['body'] or '').encode())
    diff_path.write_bytes(diff.encode())
    save(snapshot / 'snapshot.json', {
        'head': pending['head'], 'base': pr['base']['sha'],
        'draft_sha': digest(pr['body'] or ''), 'diff_sha': digest(diff),
    })
    print(json.dumps({'existing_body': str(draft_path), 'final_diff': str(diff_path),
                      'writer_work_dir': str(snapshot / 'writer')}))


def reviewed_body(directory, pending, work_dir):
    work_dir = work_dir.resolve()
    if work_dir.name != 'writer' or work_dir.parent.parent != directory.resolve():
        raise FollowupError('Use the writer work directory returned by prepare for this PR.')
    snapshot = read(work_dir.parent / 'snapshot.json')
    receipt = read(work_dir / 'manifest.json')
    inputs = read(work_dir / 'input.json')
    answer = read(work_dir / 'answer.json')
    if (snapshot['head'] != pending['head'] or receipt['operation'] != 'claude_write'
            or receipt['status'] != 'ready' or receipt['process_exit'] != 0
            or receipt['input_sha256'] != digest((work_dir / 'input.json').read_bytes().decode())
            or not inputs.get('sync_pr_body') or inputs['medium'] != 'pr_body'
            or digest(inputs['supplied_draft']) != snapshot['draft_sha']
            or not any(digest(source['text']) == snapshot['diff_sha'] for source in inputs['source_material'])
            or answer['status'] != 'ready' or receipt['output_sha256'] != digest(answer['body'])):
        raise FollowupError('Claude did not complete the PR body review for this pushed revision.')
    return snapshot, answer['body'], Path(receipt['output'])


def verify_body(directory, pending, work_dir, *, before_write=False):
    snapshot, body, output = reviewed_body(directory, pending, work_dir)
    pr = current_pr(pending)
    if pr['base']['sha'] != snapshot['base']:
        raise FollowupError('The PR base changed during review. Preserve the current body.')
    if before_write:
        if digest(pr['body'] or '') != snapshot['draft_sha'] or output.read_bytes() != body.encode():
            raise FollowupError('The body or writer output changed during review. Preserve the current body.')
        print(json.dumps({'needs_edit': (pr['body'] or '') != body, 'body_file': str(output)}))
    else:
        if (pr['body'] or '') != body:
            raise FollowupError('GitHub does not show the reviewed body for this head.')
        save(directory / 'completed.json', {'head': pending['head'], 'status': 'verified'})
        print('PR body review and GitHub readback verified.')


def stop(payload):
    session = payload.get('session_id')
    if payload.get('hook_event_name') != 'Stop' or not session or not CONFIG.is_file():
        return
    paths = list(session_dir(session).glob('*/pending.json'))
    if not paths:
        return
    pending = []
    continuing = payload.get('stop_hook_active')
    sequence = None if continuing else source_sequence(session)
    for path in paths:
        item = read(path)
        done = path.with_name('completed.json')
        if done.is_file() and read(done)['head'] == item['head']:
            continue
        if continuing:
            if item.get('continued'):
                pending.append(item['pr'])
                save(path, {**item, 'continued': False})
            continue
        if item['source'] != sequence or item.get('continued'):
            continue
        save(path, {**item, 'continued': True})
        pending.append(item['pr'])
    if not pending:
        return
    if continuing:
        print(json.dumps({'systemMessage': 'PR body review is still incomplete: ' + ', '.join(pending)}))
    else:
        print(json.dumps({'decision': 'block', 'reason': (
            'The original PR push succeeded. Complete the pending PR body review before ending: '
            + ', '.join(pending) + '. Follow codex-git-publish and use its PR body follow-up helper. '
            'This continuation adds no writing authority. Honor an explicit body-edit exclusion. '
            'If a conflict or tool failure blocks the body update, report it separately from the push.'
        )}))


def main():
    if sys.argv[1:2] == ['push-candidate']:
        candidate = push_candidate(sys.argv[2:])
        if not candidate:
            return 1
        print(json.dumps(candidate))
        return 0
    if sys.argv[1:2] == ['record-push']:
        record_push(json.loads(sys.argv[2]), sys.stdin.read())
        return 0
    if sys.argv[1:] == ['hook']:
        stop(json.load(sys.stdin))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'check', 'finish', 'skip'))
    parser.add_argument('pr_url')
    parser.add_argument('argument', nargs='?', help='Writer work directory, or exact original exclusion for skip')
    args = parser.parse_args()
    session = os.environ.get('CODEX_THREAD_ID')
    if not session or not PR_URL.fullmatch(args.pr_url):
        raise FollowupError('Run this command from the Codex session that pushed the verified PR.')
    directory = entry(session, args.pr_url)
    pending = read(directory / 'pending.json')
    if args.action == 'prepare':
        prepare(directory, pending)
    elif args.action == 'skip':
        original = next((item['text'] for item in source_records(session) if item['seq'] == pending['source']), '')
        if not args.argument or not args.argument.strip() or args.argument not in original:
            raise FollowupError('Supply the verbatim PR body exclusion from the user request that authorized the push.')
        save(directory / 'completed.json', {'head': pending['head'], 'status': 'excluded'})
    else:
        if not args.argument:
            parser.error('check and finish require the writer work directory printed by prepare')
        verify_body(directory, pending, Path(args.argument), before_write=args.action == 'check')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, ImportError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if isinstance(exc, FollowupError) else type(exc).__name__
        print(f'PR body follow-up: {message}', file=sys.stderr)
        sys.exit(1)
