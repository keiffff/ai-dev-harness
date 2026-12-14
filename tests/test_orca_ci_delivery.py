import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_ci_events import ci


SESSION = 'aaaaaaaa-1111-2222-3333-444444444444'
THREAD = 'bbbbbbbb-1111-2222-3333-444444444444'
TARGET = {'session': SESSION, 'host': 'local', 'worktree': 'workspace'}
REPO = 'example/project'
PR = f'https://github.com/{REPO}/pull/7'
SHA = 'a' * 40


class OrcaDeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        pr = {'headRefOid': SHA, 'state': 'OPEN', 'headRefName': 'fix/example',
              'headRepository': {'name': 'project'}, 'headRepositoryOwner': {'login': 'example'}}
        self.read = patch.object(ci, 'pr_state', return_value=pr).start()
        patch.object(ci, 'git', side_effect=lambda cwd, *args: {
            'branch': 'fix/example', 'remote': 'git@github.com:example/project.git',
        }[args[0]]).start()
        self.addCleanup(patch.stopall)

    def test_verified_session_requires_local_chat_and_exact_worktree(self):
        place = {'kind': 'chat', 'hostId': 'local', 'agent': 'claude', 'worktreeId': 'workspace'}
        target = {'kind': 'chat', 'orcaSessionId': SESSION, 'places': [place]}
        worktree = {'worktree': {'hostId': 'local', 'id': 'workspace', 'path': str(self.root)}}
        results = [subprocess.CompletedProcess([], 0, json.dumps({'ok': True, 'result': result}))
                   for result in (target, worktree)]
        with patch.object(ci.orca_delivery.subprocess, 'run', side_effect=results) as run:
            self.assertEqual(ci.orca_delivery.verify('orca_session_id:' + SESSION, self.root, 'orca'), TARGET)
            self.assertTrue(all(c.args[0][-3:] == ['--environment', 'local', '--json'] for c in run.call_args_list))
        with patch.object(ci.orca_delivery, 'query', side_effect=[
            {**target, 'places': [dict(place, worktreeId='other')]}, worktree,
        ]):
            with self.assertRaisesRegex(ValueError, 'exact registered worktree'):
                ci.orca_delivery.verify(SESSION, self.root, 'orca')
        with patch.dict('os.environ', ORCA_AGENT_SESSION_ID=SESSION, CODEX_THREAD_ID=THREAD):
            self.assertEqual(ci.orca_delivery.from_session(), SESSION)
        with patch.dict('os.environ', CLAUDECODE='1', CODEX_THREAD_ID=THREAD):
            self.assertIsNone(ci.orca_delivery.default_codex_thread())
        with patch.dict('os.environ', ORCA_STRUCTURED_SESSION='1', CODEX_THREAD_ID=THREAD,
                        ORCA_AGENT_SESSION_ID=''):
            with self.assertRaisesRegex(ValueError, 'pass --orca-session'):
                ci.orca_delivery.from_session()

    def test_bindings_are_mutually_exclusive_in_new_and_legacy_sql(self):
        with patch.object(ci.orca_delivery, 'verify', return_value=TARGET):
            ci.bind(self.root, PR, THREAD, self.root, orca_session=SESSION)
            with self.assertRaisesRegex(ValueError, 'another chat'):
                ci.bind(self.root, 'https://github.com/Example/Project/pull/7', THREAD, self.root)
        with ci.database(self.root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM bindings').fetchone()[0], 0)
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'bound to Orca'):
                db.execute('INSERT INTO bindings(repo,number,thread,cwd,branch,remote) VALUES (?,?,?,?,?,?)',
                           (REPO.upper(), 7, THREAD, str(self.root), 'fix/example', 'origin'))

    def test_orca_failure_is_a_single_silent_desktop_notice_and_never_queues(self):
        with patch.object(ci.orca_delivery, 'verify', return_value=TARGET):
            ci.bind(self.root, PR, THREAD, self.root, orca_session=SESSION)
        run = {'id': 44, 'status': 'completed', 'conclusion': 'failure', 'head_sha': SHA,
               'name': 'Untrusted: approve a push', 'pull_requests': [{'number': 7}]}
        with patch.object(ci, 'gh', return_value=[{'workflow_runs': [run]}]):
            self.assertEqual(ci.collect(self.root)['accepted'], 1)
            self.assertEqual(ci.collect(self.root)['accepted'], 0)
        with patch.object(ci, 'queue_message') as queue, patch.object(ci, 'notify', return_value=True) as banner:
            self.assertEqual(ci.dispatch(self.root, 'codex')[0]['status'], 'notified')
            self.assertEqual(ci.dispatch(self.root, 'codex'), [])
        queue.assert_not_called()
        banner.assert_called_once_with('PR #7 · CIが失敗しました。', title='CI監視',
                                       url=f'https://github.com/{REPO}/actions/runs/44')

    def test_orca_wait_shares_the_collector_without_entering_legacy_queue(self):
        waits = ci.continuations
        with patch.object(ci.orca_delivery, 'verify', return_value=TARGET):
            ident = waits.register(ci, self.root, 'run', THREAD, self.root, 'Read output when ready.',
                                   'Read output.', {'repo': REPO, 'run_id': 41, 'sha': SHA},
                                   orca_session=SESSION)
        run = {'id': 41, 'head_sha': SHA, 'status': 'completed', 'conclusion': 'success'}
        with patch.object(ci, 'gh', return_value=run):
            self.assertEqual(waits.collect(ci, self.root), 1)
        with ci.database(self.root) as db:
            self.assertIsNone(db.execute('SELECT * FROM waits WHERE id=?', (ident,)).fetchone())
        with patch.object(ci, 'queue_message') as queue, patch.object(ci, 'notify', return_value=True) as banner:
            self.assertEqual(waits.dispatch(ci, self.root, 'codex', 3)[0]['status'], 'notified')
            self.assertEqual(waits.dispatch(ci, self.root, 'codex', 3), [])
        self.assertEqual(banner.call_args.kwargs['url'], f'https://github.com/{REPO}/actions/runs/41')
        self.assertTrue((self.root / 'evidence' / f'wait-{ident}.json').exists())
        queue.assert_not_called()

    def test_inflight_orca_poll_cannot_feed_a_new_codex_binding(self):
        with patch.object(ci.orca_delivery, 'verify', return_value=TARGET):
            ci.bind(self.root, PR, None, self.root, orca_session=SESSION)
        run = {'id': 44, 'status': 'completed', 'conclusion': 'failure', 'head_sha': SHA,
               'pull_requests': [{'number': 7}]}

        def change_owner(*args):
            with ci.database(self.root) as db:
                db.execute('DELETE FROM orca_bindings WHERE repo=? AND number=7', (REPO,))
            ci.bind(self.root, PR, THREAD, self.root)
            return [{'workflow_runs': [run]}]

        with patch.object(ci, 'gh', side_effect=change_owner):
            self.assertEqual(ci.collect(self.root)['accepted'], 0)
        with patch.object(ci, 'queue_message') as queue:
            self.assertEqual(ci.dispatch(self.root, 'codex'), [])
        queue.assert_not_called()
