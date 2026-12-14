"""Collect notification-only PR milestones from the existing GitHub connection."""

import json
import re
from urllib.parse import quote


SHA = re.compile(r'[0-9a-f]{40}')


def schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS deployment_watches (
            repo TEXT, number INTEGER, sha TEXT NOT NULL, merged_at TEXT NOT NULL,
            PRIMARY KEY(repo,number));
        CREATE TABLE IF NOT EXISTS deployment_author_cursors (
            repo TEXT, author TEXT, updated_at TEXT NOT NULL,
            PRIMARY KEY(repo,author));
        CREATE TABLE IF NOT EXISTS deployment_jobs (
            repo TEXT, job INTEGER, sha TEXT, completed_at TEXT NOT NULL,
            PRIMARY KEY(repo,job));
    ''')


def sources(root):
    try:
        with (root/'deployment-sources.json').open() as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {}


def merge_ready(pr):
    return (pr.get('state') == 'OPEN' and pr.get('isDraft') is False
            and pr.get('mergeable') == 'MERGEABLE' and pr.get('mergeStateStatus') == 'CLEAN')


def save_notice(db, repo, number, sha, kind, **data):
    return db.execute(
        'INSERT OR IGNORE INTO deliveries(event_key,repo,number,sha,payload) VALUES (?,?,?,?,?)',
        (f'{kind}:{sha}', repo, number, sha, json.dumps(dict(kind=kind, **data))),
    ).rowcount


def watch_deployment(db, repo, number, sha, merged_at):
    delivered = db.execute('SELECT 1 FROM deliveries WHERE repo=? COLLATE NOCASE AND number=? AND event_key=?',
                           (repo, number, f'deployment_complete:{sha}')).fetchone()
    if not delivered:
        db.execute('INSERT INTO deployment_watches SELECT ?,?,?,? WHERE NOT EXISTS ('
                   'SELECT 1 FROM deployment_watches WHERE repo=? COLLATE NOCASE AND number=?)',
                   (repo, number, sha, merged_at, repo, number))


def observe_pr(db, binding, pr, config):
    repo, number = binding['repo'], binding['number']
    sha = pr.get('headRefOid', '')
    if merge_ready(pr) and SHA.fullmatch(sha):
        return save_notice(db, repo, number, sha, 'merge_ready')
    cfg = config.get(repo.lower())
    if cfg and pr['state'] == 'MERGED' and pr.get('baseRefName') == cfg['branch']:
        merged = (pr.get('mergeCommit') or {}).get('oid', '')
        if SHA.fullmatch(merged) and pr.get('mergedAt'):
            watch_deployment(db, repo, number, merged, pr['mergedAt'])
    return 0


def collect_author_prs(ci, root, repo, cfg, author):
    since = cfg['author_since']
    with ci.database(root) as db:
        cursor = db.execute('SELECT updated_at FROM deployment_author_cursors WHERE repo=? AND author=?',
                            (repo, author)).fetchone()
    cutoff = max(since, cursor['updated_at']) if cursor else since
    newest = cutoff
    matches = []
    page = 1
    branch = quote(cfg['branch'], safe='')
    while True:
        pulls = ci.gh('api', f'repos/{repo}/pulls?state=closed&base={branch}'
                      f'&sort=updated&direction=desc&per_page=100&page={page}')
        for pr in pulls:
            updated = pr['updated_at']
            if updated < cutoff:
                break
            newest = max(newest, updated)
            merged_at = pr.get('merged_at') or ''
            sha = pr.get('merge_commit_sha') or ''
            login = (pr.get('user') or {}).get('login', '').lower()
            if login == author and merged_at >= since and SHA.fullmatch(sha):
                matches.append((pr['number'], sha, merged_at))
        if len(pulls) < 100 or pulls[-1]['updated_at'] < cutoff:
            break
        page += 1
    with ci.database(root) as db:
        for number, sha, merged_at in matches:
            binding = db.execute('SELECT repo FROM delivery_bindings WHERE repo=? COLLATE NOCASE AND number=?',
                                 (repo, number)).fetchone()
            watch_deployment(db, binding['repo'] if binding else repo, number, sha, merged_at)
        db.execute('INSERT INTO deployment_author_cursors VALUES (?,?,?) ON CONFLICT(repo,author) '
                   'DO UPDATE SET updated_at=MAX(updated_at,excluded.updated_at)', (repo, author, newest))


def deployment_evidence(ci, root, repo, cfg, since, poll):
    workflow = quote(cfg['workflow'], safe='')
    runs = ci.gh('api', f'repos/{repo}/actions/workflows/{workflow}/runs?per_page=100')['workflow_runs']
    with ci.database(root) as db:
        cached = {row['job']: row['sha'] for row in db.execute(
            'SELECT job,sha FROM deployment_jobs WHERE repo=? AND completed_at>=?', (repo, since))}
    for run in runs:
        if run['updated_at'] < since:
            continue
        attempt = run.get('run_attempt', 1)
        jobs = ci.gh('api', f'repos/{repo}/actions/runs/{run["id"]}/attempts/{attempt}/jobs')['jobs']
        for job in jobs:
            if (job['name'] != cfg['job'] or job.get('conclusion') != 'success'
                    or job['completed_at'] < since):
                continue
            job_id = job['id']
            if job_id not in cached:
                # The response stays in the subprocess pipe and is only inspected for SHAs.
                log = poll(f'デプロイログ {repo} · job {job_id}', ci.gh_output,
                           'api', f'repos/{repo}/actions/jobs/{job_id}/logs', '--allow-escape-sequences')
                if log is None:
                    continue
                matches = set(re.findall(cfg['sha_pattern'], log))
                sha = next(iter(matches)) if len(matches) == 1 else None
                if not isinstance(sha, str) or not SHA.fullmatch(sha):
                    sha = None
                with ci.database(root) as db:
                    db.execute('INSERT OR IGNORE INTO deployment_jobs VALUES (?,?,?,?)',
                               (repo, job_id, sha, job['completed_at']))
                cached[job_id] = sha
            sha = cached[job_id]
            if sha:
                yield job['completed_at'], sha, f'https://github.com/{repo}/actions/runs/{run["id"]}/job/{job_id}'


def collect_deployments(ci, root, config, poll):
    for repo, cfg in config.items():
        author = cfg.get('author', '').lower()
        if author:
            poll(f'デプロイ監視のPR検索 {repo}', collect_author_prs, ci, root, repo, cfg, author)
    with ci.database(root) as db:
        repos = db.execute(
            'SELECT repo,MIN(merged_at) AS since FROM deployment_watches GROUP BY repo'
        ).fetchall()
    accepted = 0
    for group in repos:
        repo = group['repo']
        cfg = config.get(repo.lower())
        if cfg:
            accepted += poll(f'デプロイ監視 {repo}', collect_repo_deployments,
                             ci, root, repo, cfg, group['since'], poll) or 0
    return accepted


def collect_repo_deployments(ci, root, repo, cfg, since, poll):
    accepted = 0
    with ci.database(root) as db:
        watches = db.execute('SELECT * FROM deployment_watches WHERE repo=?', (repo,)).fetchall()
    results = sorted(deployment_evidence(ci, root, repo, cfg, since, poll))
    ancestry = {}
    for watch in watches:
        for completed, deployed, url in results:
            if completed < watch['merged_at']:
                continue
            merge = watch['sha']
            pair = merge, deployed
            if pair not in ancestry:
                ancestry[pair] = (merge == deployed or ci.gh_output(
                    'api', f'repos/{repo}/compare/{merge}...{deployed}', '--jq', '.status'
                ).strip() in ('ahead', 'identical'))
            if not ancestry[pair]:
                continue
            with ci.database(root) as db:
                if db.execute('DELETE FROM deployment_watches WHERE repo=? AND number=? AND sha=?',
                              (repo, watch['number'], merge)).rowcount:
                    accepted += save_notice(db, repo, watch['number'], merge, 'deployment_complete',
                                            deployed=deployed, url=url, completed_at=completed,
                                            environment=cfg.get('environment', cfg['branch']))
            break
    return accepted


def message(item):
    if item['kind'] == 'merge_ready':
        return 'PRがマージ可能になりました。'
    if item['kind'] == 'deployment_complete':
        return f'{item["environment"]}へのデプロイが完了し、このPRの変更が含まれました。'
    return 'CIが失敗しました。'


def notice(row, item):
    return ('This is a notification only for the PR bound to this chat. '
            'Relay the message and links in Japanese, then end the turn. '
            'Do not run tools, edit files, merge, deploy, or update the PR.\n'
            + json.dumps({'message': message(item), 'pr_url': f'https://github.com/{row["repo"]}/pull/{row["number"]}',
                          'sha': row['sha'], **item}, ensure_ascii=False))
